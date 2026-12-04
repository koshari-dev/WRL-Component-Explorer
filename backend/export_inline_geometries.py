from pathlib import Path
import json
import re
import sys
if __package__:
    from .resumable_obj import write_obj_if_changed
    from .processing.cable_flat_exporter import export_cable_flat
else:
    from resumable_obj import write_obj_if_changed
    from processing.cable_flat_exporter import export_cable_flat
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent

SOURCE = (
    Path(sys.argv[1]) if len(sys.argv) > 1
    else Path("/tmp/TOPIC_0000000009.static.wrl")
)
INVENTORY = (
    Path(sys.argv[2]) if len(sys.argv) > 2
    else ROOT / "exports" / "component_inventory.json"
)
OUTPUT_DIR = (
    Path(sys.argv[3]) if len(sys.argv) > 3
    else ROOT / "exports" / "geometries"
)


def matching_brace(text, opening):
    depth = 0
    quote = escape = comment = False

    for i in range(opening, len(text)):
        c = text[i]

        if comment:
            if c == "\n":
                comment = False
        elif quote:
            if escape:
                escape = False
            elif c == "\\":
                escape = True
            elif c == '"':
                quote = False
        elif c == "#":
            comment = True
        elif c == '"':
            quote = True
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return i + 1

    raise ValueError("Unmatched brace")


def extract_array(geometry, field):
    match = re.search(
        rf"\b{field}\s*\[([\s\S]*?)\]",
        geometry
    )
    if not match:
        raise ValueError(f"{field} array not found")
    return match.group(1)


def extract_mesh(component_block):
    geometry_match = re.search(
        r"\bgeometry\s+IndexedFaceSet\s*\{",
        component_block
    )
    if not geometry_match:
        raise ValueError("Direct IndexedFaceSet not found")

    opening = component_block.find(
        "{", geometry_match.start()
    )
    end = matching_brace(component_block, opening)
    geometry = component_block[opening:end]

    coord_match = re.search(
        r"\bcoord\s+Coordinate\s*\{",
        geometry
    )
    if not coord_match:
        raise ValueError("Coordinate block not found")

    coord_open = geometry.find("{", coord_match.start())
    coord_end = matching_brace(geometry, coord_open)
    coordinate = geometry[coord_open:coord_end]

    point_text = extract_array(coordinate, "point")
    index_text = extract_array(geometry, "coordIndex")

    numbers = re.findall(
        r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?",
        point_text
    )
    values = [float(v) for v in numbers]

    if not values or len(values) % 3:
        raise ValueError("Invalid coordinate count")

    vertices = [
        values[i:i + 3]
        for i in range(0, len(values), 3)
    ]

    indices = [
        int(v) for v in re.findall(r"-?\d+", index_text)
    ]

    faces = []
    face = []

    for index in indices:
        if index == -1:
            if len(face) >= 3:
                faces.append(face)
            face = []
        else:
            if index < 0 or index >= len(vertices):
                raise ValueError(
                    f"Invalid coordinate index: {index}"
                )
            face.append(index + 1)

    if len(face) >= 3:
        faces.append(face)

    if not faces:
        raise ValueError("No valid faces found")

    return vertices, faces


def main():
    text = SOURCE.read_text(encoding="utf-8")
    components = json.loads(
        INVENTORY.read_text(encoding="utf-8")
    )

    inline_components = [
        c for c in components
        if c.get("geometry_type") == "INLINE"
        and (
            c.get("geometry_node_type") == "IndexedFaceSet"
            or (
                c.get("geometry_node_type") == "CableFlat"
                and isinstance(c.get("procedural_geometry"), dict)
            )
        )
    ]

    supported_ids = {c.get("def") for c in inline_components}
    unsupported_components = [
        c for c in components
        if c.get("geometry_type") == "INLINE"
        and c.get("def") not in supported_ids
    ]

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    total_vertices = 0
    total_faces = 0

    total_inline = len(inline_components)

    for completed, component in enumerate(inline_components, start=1):
        component_id = component["def"]
        marker = re.compile(
            r"\bDEF\s+" + re.escape(component_id) +
            r"\s+ObjectVM\b"
        )

        match = marker.search(text)
        if not match:
            raise ValueError(f"ObjectVM not found: {component_id}")

        opening = text.find("{", match.end())
        if opening < 0:
            raise ValueError(
                f"ObjectVM opening brace missing: {component_id}"
            )

        end_block = matching_brace(text, opening)
        component_block = text[opening:end_block]

        safe_id = quote(component_id, safe="._-")
        output = OUTPUT_DIR / f"inline_{safe_id}.obj"

        if component.get("geometry_node_type") == "CableFlat":
            export_cable_flat(
                component["procedural_geometry"],
                output,
                component_id,
            )
        else:
            vertices, faces = extract_mesh(component_block)
            write_obj_if_changed(
                output,
                [f"# Inline geometry: {component_id}\n"],
                vertices,
                faces
            )

        vertex_count = 0
        face_count = 0
        with output.open("r", encoding="utf-8") as obj_file:
            for line in obj_file:
                if line.startswith("v "):
                    vertex_count += 1
                elif line.startswith("f "):
                    face_count += 1

        total_vertices += vertex_count
        total_faces += face_count

        print(
            f"{component_id}: "
            f"{vertex_count} vertices, "
            f"{face_count} faces"
        )
        print(f"  {output.name}")
        print(
            "PROGRESS:" + json.dumps({
                "kind": "inline",
                "completed": completed,
                "total": total_inline,
                "label": component_id
            }),
            flush=True
        )

    print("\nInline geometry export complete")
    print("Components exported:", len(inline_components))
    print("Unsupported INLINE components:", len(unsupported_components))
    for component in unsupported_components:
        print(
            "  UNSUPPORTED:",
            component.get("def"),
            "node type:",
            component.get("geometry_node_type")
        )
    print("Total vertices:", total_vertices)
    print("Total faces:", total_faces)


if __name__ == "__main__":
    main()
