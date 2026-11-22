from pathlib import Path
import json
from collections import Counter

root = Path(__file__).resolve().parent.parent
inventory = json.loads(
    (root / "exports/component_inventory.json").read_text()
)

definitions = {}
for item in inventory:
    if item.get("geometry_def"):
        definitions[item["geometry_def"]] = item

uses = [
    item for item in inventory
    if item.get("geometry_reference")
]

unresolved = [
    item for item in uses
    if item["geometry_reference"] not in definitions
]

counts = Counter(
    item["geometry_reference"] for item in uses
)

print("Geometry validation")
print("===================")
print("Components:", len(inventory))
print("Geometry definitions:", len(definitions))
print("Geometry USE instances:", len(uses))
print("Unresolved references:", len(unresolved))

print("\nGeometry resources:")
for name, definition in definitions.items():
    print(
        name,
        "|", definition["geometry_node_type"],
        "| defined by:", definition["name"],
        "| USE count:", counts[name]
    )

if unresolved:
    print("\nUnresolved components:")
    for item in unresolved:
        print(item["name"], "->", item["geometry_reference"])
else:
    print("\nAll component geometry references resolve.")
