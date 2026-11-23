
from pathlib import Path
import json
import re
import sys

ROOT = Path(__file__).resolve().parent.parent
SOURCE = (
    Path(sys.argv[1]) if len(sys.argv) > 1
    else Path("/tmp/TOPIC_0000000009.static.wrl")
)
CATALOGUE = (
    Path(sys.argv[2]) if len(sys.argv) > 2
    else ROOT / "exports" / "geometry_catalogue.json"
)
OUTPUT_DIR = (
    Path(sys.argv[3]) if len(sys.argv) > 3
    else ROOT / "exports" / "geometries"
)

NUMBER = re.compile(
    r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"
)


def find_matching_brace(text, opening):
    depth = 0
    in_string = False
    escaped = False
    in_comment = False

    for pos in range(opening, len(text)):
        char = text[pos]
        next_char = text[pos + 1] if pos + 1 < len(text) else ""

        if in_comment:
            if char == "\n":
                in_comment = False
            continue

        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue

        if char == "#":
            in_comment = True
        elif char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return pos

    raise ValueError("Unmatched opening brace")


def extract_array(block, field):
    match = re.search(
        rf"\b{field}\s*\[([\s\S]*?)\]",
        block
    )
    if not match:
        raise ValueError(f"Missing {field} array")

    return match.group(1)


def export_geometry(source, geometry_id, output):
    marker = re.compile(
        rf"\bgeometry\s+DEF\s+{re.escape(geometry_id)}\s+IndexedFaceSet\b"
    )
    match = marker.search(source)

    if not match:
        raise ValueError(f"Geometry definition not found: {geometry_id}")

    opening = source.find("{", match.end())
    if opening < 0:
        raise ValueError(f"Missing geometry block: {geometry_id}")

    closing = find_matching_brace(source, opening)
    block = source[opening + 1:closing]

    point_text = extract_array(block, "point")
    index_text = extract_array(block, "coordIndex")

    values = [float(n) for n in NUMBER.findall(point_text)]

    if len(values) % 3:
        raise ValueError(
            f"{geometry_id}: coordinate count is not divisible by 3"
        )

    vertices = [
        values[i:i + 3]
        for i in range(0, len(values), 3)
    ]

    raw_indices = [int(n) for n in re.findall(r"-?\d+", index_text)]

    faces = []
    face = []

    for index in raw_indices:
        if index == -1:
            if len(face) >= 3:
                faces.append(face)
            elif face:
                raise ValueError(f"{geometry_id}: invalid face")
            face = []
        else:
            if index < 0 or index >= len(vertices):
                raise ValueError(
                    f"{geometry_id}: vertex index out of range: {index}"
                )
            face.append(index + 1)

    if face:
        if len(face) < 3:
            raise ValueError(f"{geometry_id}: incomplete final face")
        faces.append(face)

    output.parent.mkdir(parents=True, exist_ok=True)

    with output.open("w", encoding="utf-8") as obj:
        obj.write(f"# Geometry {geometry_id}\n")
        obj.write("# Original local coordinates; no component transform applied\n")

        for x, y, z in vertices:
            obj.write(f"v {x:.9g} {y:.9g} {z:.9g}\n")

        for face in faces:
            obj.write("f " + " ".join(map(str, face)) + "\n")

    mins = [min(v[i] for v in vertices) for i in range(3)]
    maxs = [max(v[i] for v in vertices) for i in range(3)]

    return len(vertices), len(faces), mins, maxs


def main():
    if not SOURCE.is_file():
        raise FileNotFoundError(f"Source WRL not found: {SOURCE}")

    catalogue = json.loads(CATALOGUE.read_text(encoding="utf-8"))
    source = SOURCE.read_text(encoding="utf-8", errors="replace")

    print("Shared geometry export")
    print("======================")

    total_vertices = 0
    total_faces = 0

    geometries = catalogue["geometries"]
    total_geometries = len(geometries)

    for completed, (geometry_id, details) in enumerate(
        geometries.items(), start=1
    ):
        output = OUTPUT_DIR / f"{geometry_id}.obj"

        vertices, faces, mins, maxs = export_geometry(
            source, geometry_id, output
        )

        total_vertices += vertices
        total_faces += faces

        print(f"\n{geometry_id}")
        print(f"  Node type: {details['node_type']}")
        print(f"  Vertices: {vertices:,}")
        print(f"  Faces: {faces:,}")
        print(f"  Instances: {details['instance_count']}")
        print(f"  Bounds min: {mins}")
        print(f"  Bounds max: {maxs}")
        print(f"  OBJ: {output}")
        print(
            "PROGRESS:" + json.dumps({
                "kind": "shared",
                "completed": completed,
                "total": total_geometries,
                "label": geometry_id
            }),
            flush=True
        )

    print("\n======================")
    print("Export complete")
    print(f"Unique meshes: {len(catalogue['geometries'])}")
    print(f"Total vertices: {total_vertices:,}")
    print(f"Total faces: {total_faces:,}")
    print(f"Output directory: {OUTPUT_DIR}")


if __name__ == "__main__":
    main()

