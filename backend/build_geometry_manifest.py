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
    "unsupported_components": [],
    "resources": {},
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

    if geometry_type == "INLINE":
        if component.get("geometry_node_type") == "IndexedFaceSet":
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
        "shared": shared
    }

manifest["geometry_resource_count"] = len(manifest["resources"])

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
print("Missing OBJ files:", len(missing_files))
print("Output:", OUTPUT_FILE)
