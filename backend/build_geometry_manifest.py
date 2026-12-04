from pathlib import Path
import json
import sys
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
EXPORTS = ROOT / "exports"

INVENTORY_FILE = (
    Path(sys.argv[1]) if len(sys.argv) > 1
    else EXPORTS / "component_inventory.json"
)
CATALOGUE_FILE = (
    Path(sys.argv[2]) if len(sys.argv) > 2
    else EXPORTS / "geometry_catalogue.json"
)
GEOMETRY_DIR = (
    Path(sys.argv[3]) if len(sys.argv) > 3
    else EXPORTS / "geometries"
)
OUTPUT_FILE = (
    Path(sys.argv[4]) if len(sys.argv) > 4
    else EXPORTS / "geometry_manifest.json"
)
HOSE_DIR = (
    Path(sys.argv[5]) if len(sys.argv) > 5
    else EXPORTS / "hose_resources"
)

components = json.loads(
    INVENTORY_FILE.read_text(encoding="utf-8")
)

catalogue = json.loads(
    CATALOGUE_FILE.read_text(encoding="utf-8")
)

manifest = {
    "source_inventory": INVENTORY_FILE.name,
    "source_catalogue": CATALOGUE_FILE.name,
    "component_count": len(components),
    "geometry_resource_count": 0,
    "components_with_geometry": 0,
    "components_without_geometry": 0,
    "hose_resource_count": 0,
    "components_with_hose_data": 0,
    "unsupported_components": [],
    "resources": {},
    "hose_resources": {},
    "components": {}
}

# Register shared geometry resources.
for geometry_id, geometry in catalogue["geometries"].items():
    filename = f"{geometry_id}.obj"

    manifest["resources"][geometry_id] = {
        "geometry_id": geometry_id,
        "node_type": geometry.get("node_type"),
        "filename": f"geometries/{filename}",
        "shared": True,
        "instance_count": geometry.get("instance_count", 0)
    }

# Register each component and its geometry resource.
for component in components:
    component_id = component["def"]
    geometry_type = component.get("geometry_type")
    geometry_id = None
    filename = None
    shared = False
    hose_resource = None
    hose_filename = None

    if component.get("geometry_node_type") == "HoseSplineFlow2":
        hose_resource = component.get("def")

        if not hose_resource:
            raise ValueError(
                f"HoseSplineFlow2 component has no ObjectVM DEF: {component_id}"
            )

        hose_filename = (
            f"hose_resources/hose_{quote(hose_resource, safe='._-')}.json"
        )

        if hose_resource in manifest["hose_resources"]:
            existing = manifest["hose_resources"][hose_resource]["filename"]
            if existing != hose_filename:
                raise ValueError(
                    f"Conflicting hose resource filename: {hose_resource}"
                )
        else:
            manifest["hose_resources"][hose_resource] = {
                "component_id": hose_resource,
                "node_type": "HoseSplineFlow2",
                "filename": hose_filename
            }

        manifest["components_with_hose_data"] += 1

    elif geometry_type == "INLINE":
        node_type = component.get("geometry_node_type")
        supported_inline = (
            node_type == "IndexedFaceSet"
            or (
                node_type == "CableFlat"
                and isinstance(component.get("procedural_geometry"), dict)
            )
        )

        if supported_inline:
            geometry_id = component_id
            safe_id = quote(component_id, safe="._-")
            filename = f"geometries/inline_{safe_id}.obj"

            manifest["resources"][geometry_id] = {
                "geometry_id": geometry_id,
                "node_type": component.get("geometry_node_type"),
                "filename": filename,
                "shared": False,
                "instance_count": 1
            }
        else:
            manifest["unsupported_components"].append({
                "component_def": component_id,
                "node_type": component.get("geometry_node_type")
            })

    elif geometry_type == "DEF":
        geometry_id = component.get("geometry_def")
        shared = True

        if geometry_id in manifest["resources"]:
            filename = manifest["resources"][geometry_id]["filename"]

    elif geometry_type == "USE":
        geometry_id = component.get("geometry_reference")
        shared = True

        if geometry_id in manifest["resources"]:
            filename = manifest["resources"][geometry_id]["filename"]

    if filename:
        manifest["components_with_geometry"] += 1
    else:
        manifest["components_without_geometry"] += 1

    manifest["components"][component_id] = {
        "component_def": component_id,
        "name": component.get("name"),
        "geometry_type": geometry_type,
        "geometry_id": geometry_id,
        "filename": filename,
        "shared": shared,
        "hose_resource": hose_resource,
        "hose_filename": hose_filename
    }

manifest["geometry_resource_count"] = len(manifest["resources"])
manifest["hose_resource_count"] = len(manifest["hose_resources"])

# Verify every referenced OBJ exists.
missing_files = []

for resource in manifest["resources"].values():
    filename = Path(resource["filename"])

    if filename.is_absolute() or ".." in filename.parts:
        raise ValueError(f"Unsafe geometry filename: {filename}")

    path = GEOMETRY_DIR / filename.name

    if not path.is_file():
        missing_files.append(str(path))

if missing_files:
    raise FileNotFoundError(
        "Missing geometry files:\n" +
        "\n".join(missing_files)
    )

missing_hose_files = []

for resource in manifest["hose_resources"].values():
    filename = Path(resource["filename"])

    if (
        filename.is_absolute()
        or ".." in filename.parts
        or len(filename.parts) != 2
        or filename.parts[0] != "hose_resources"
    ):
        raise ValueError(f"Unsafe hose filename: {filename}")

    path = HOSE_DIR / filename.name

    if not path.is_file():
        missing_hose_files.append(str(path))
        continue

    data = json.loads(path.read_text(encoding="utf-8"))

    is_placeholder = (
        data.get("status") == "placeholder"
        and data.get("reason") == "hose geometry export deferred"
    )
    has_geometry = (
        isinstance(data.get("sampled_spine"), list)
        and bool(data["sampled_spine"])
    )

    if (
        data.get("format") != "hose-spline-flow2-v1"
        or data.get("component_id") != resource["component_id"]
        or not (is_placeholder or has_geometry)
    ):
        raise ValueError(f"Invalid hose resource: {path}")

if missing_hose_files:
    raise FileNotFoundError(
        "Missing hose resource files:\n" +
        "\n".join(missing_hose_files)
    )

OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
OUTPUT_FILE.write_text(
    json.dumps(manifest, indent=2),
    encoding="utf-8"
)

print("Geometry manifest complete")
print("Components:", manifest["component_count"])
print("Components with geometry:",
      manifest["components_with_geometry"])
print("Components without geometry:",
      manifest["components_without_geometry"])
print("Unique geometry resources:",
      manifest["geometry_resource_count"])
print("Components with hose data:",
      manifest["components_with_hose_data"])
print("Unique hose resources:",
      manifest["hose_resource_count"])
print("Missing OBJ files:", len(missing_files))
print("Missing hose files:", len(missing_hose_files))
print("Output:", OUTPUT_FILE)
