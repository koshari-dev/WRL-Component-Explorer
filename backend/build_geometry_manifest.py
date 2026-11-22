from pathlib import Path
import json

ROOT = Path(__file__).resolve().parent.parent
EXPORTS = ROOT / "exports"

INVENTORY_FILE = EXPORTS / "component_inventory.json"
CATALOGUE_FILE = EXPORTS / "geometry_catalogue.json"
OUTPUT_FILE = EXPORTS / "geometry_manifest.json"

components = json.loads(
    INVENTORY_FILE.read_text(encoding="utf-8")
)

catalogue = json.loads(
    CATALOGUE_FILE.read_text(encoding="utf-8")
)

manifest = {
    "source_inventory": "component_inventory.json",
    "source_catalogue": "geometry_catalogue.json",
    "component_count": len(components),
    "geometry_resource_count": 0,
    "components_with_geometry": 0,
    "components_without_geometry": 0,
    "resources": {},
    "components": {}
}

# Register the four shared geometry resources.
for geometry_id, geometry in catalogue["geometries"].items():
    filename = f"{geometry_id}.obj"

    manifest["resources"][geometry_id] = {
        "geometry_id": geometry_id,
        "node_type": geometry.get("node_type"),
        "filename": f"geometries/{filename}",
        "shared": True,
        "instance_count": geometry.get("instance_count", 0)
    }

# Register every component and its geometry resource.
for component in components:
    component_id = component["def"]
    geometry_type = component.get("geometry_type")
    geometry_id = None
    filename = None
    shared = False

    if geometry_type == "INLINE":
        geometry_id = component_id
        filename = f"geometries/inline_{component_id}.obj"

        manifest["resources"][geometry_id] = {
            "geometry_id": geometry_id,
            "node_type": component.get("geometry_node_type"),
            "filename": filename,
            "shared": False,
            "instance_count": 1
        }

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

manifest["geometry_resource_count"] = len(
    manifest["resources"]
)

# Verify every referenced OBJ exists.
missing_files = []

for resource in manifest["resources"].values():
    path = EXPORTS / resource["filename"]

    if not path.is_file():
        missing_files.append(str(path))

if missing_files:
    raise FileNotFoundError(
        "Missing geometry files:\n" +
        "\n".join(missing_files)
    )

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
