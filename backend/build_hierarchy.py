from pathlib import Path
import json

root = Path(__file__).resolve().parent.parent
inventory_file = root / "exports" / "component_inventory.json"
output_file = root / "exports" / "component_hierarchy.json"

components = json.loads(inventory_file.read_text(encoding="utf-8"))

by_def = {c["def"]: c for c in components}
children = {key: [] for key in by_def}

for component in components:
    parent = component["parent"]
    if parent in children:
        children[parent].append(component)


def build_node(component):
    node = dict(component)

    node["children"] = [
        build_node(child)
        for child in children[component["def"]]
    ]

    # Derive this flag from the actual assembled hierarchy.
    node["has_children"] = bool(node["children"])

    return node


roots = [
    build_node(component)
    for component in components
    if not component["parent"]
]

hierarchy = {
    "source_inventory": "component_inventory.json",
    "component_count": len(components),
    "root_count": len(roots),
    "roots": roots
}

output_file.write_text(
    json.dumps(hierarchy, indent=2),
    encoding="utf-8"
)

print("Hierarchy export complete")
print("Components:", len(components))
print("Root components:", len(roots))
print("Output:", output_file)
