from pathlib import Path
import re
import json

source = Path("/tmp/TOPIC_0000000009.static.wrl")
output = Path("exports/geometry_inventory.json")

text = source.read_text(encoding="utf-8")

pattern = re.compile(
    r"(?m)^[ \t]*geometry[ \t]+DEF[ \t]+(\S+)[ \t]+(\S+)"
)

items = []

for match in pattern.finditer(text):
    items.append({
        "def": match.group(1),
        "geometry_type": match.group(2),
        "line": text.count("\n", 0, match.start()) + 1,
        "offset": match.start()
    })

output.parent.mkdir(parents=True, exist_ok=True)
output.write_text(json.dumps(items, indent=2), encoding="utf-8")

print("Geometry inventory complete")
print("Declarations:", len(items))
for item in items:
    print(
        item["def"],
        "|", item["geometry_type"],
        "| line", item["line"]
    )
print("Output:", output.resolve())
