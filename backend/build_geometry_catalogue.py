from pathlib import Path
import json
from collections import defaultdict

root = Path(__file__).resolve().parent.parent

inventory_file = root / "exports" / "component_inventory.json"
output_file = root / "exports" / "geometry_catalogue.json"

components = json.loads(
    inventory_file.read_text(encoding="utf-8")
)

catalogue = {}

# Register each geometry definition.
for component in components:
    geometry_def = component.get("geometry_def")

    if geometry_def:
        catalogue[geometry_def] = {
            "geometry_id": geometry_def,
            "node_type": component.get("geometry_node_type"),
            "defined_by": component["def"],
            "defined_by_name": component["name"],
            "instances": []
        }

# Register every component using a shared geometry.
for component in components:
    geometry_ref = component.get("geometry_reference")

    if geometry_ref in catalogue:
        catalogue[geometry_ref]["instances"].append({
            "component_def": component["def"],
            "component_name": component["name"],
            "parent": component.get("parent"),
            "translation": component.get("translation"),
            "rotation": component.get("rotation"),
            "scale": component.get("scale")
        })

# Include the defining component as an instance too.
for geometry in catalogue.values():
    definition = next(
        c for c in components
        if c["def"] == geometry["defined_by"]
    )

    geometry["instances"].insert(0, {
        "component_def": definition["def"],
        "component_name": definition["name"],
        "parent": definition.get("parent"),
        "translation": definition.get("translation"),
        "rotation": definition.get("rotation"),
        "scale": definition.get("scale")
    })

    geometry["instance_count"] = len(geometry["instances"])

result = {
    "source_inventory": "component_inventory.json",
    "geometry_count": len(catalogue),
    "total_instances": sum(
        item["instance_count"] for item in catalogue.values()
    ),
    "geometries": catalogue
}

output_file.write_text(
    json.dumps(result, indent=2),
    encoding="utf-8"
)

print("Geometry catalogue complete")
print("Unique geometries:", result["geometry_count"])
print("Total component instances:", result["total_instances"])
print("Output:", output_file)
