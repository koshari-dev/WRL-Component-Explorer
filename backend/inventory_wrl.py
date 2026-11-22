from pathlib import Path
import re
import json
import sys

source = Path(sys.argv[1])
output = Path(sys.argv[2])
text = source.read_text(encoding="utf-8")

def block_end(s, opening):
    depth = 0
    quote = escape = comment = False
    for i in range(opening, len(s)):
        c = s[i]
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

def direct_fields(block):
    fields = {}
    depth = 0
    quote = escape = comment = False
    line_start = 0

    for i, c in enumerate(block):
        if c == "\n":
            if depth == 1:
                line = block[line_start:i].strip()
                m = re.match(r"(\w+)\s+(.*)", line)
                if m:
                    fields[m.group(1)] = m.group(2).strip()
            line_start = i + 1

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

    return fields

pattern = re.compile(
    r"(?m)^[ \t]*DEF[ \t]+(\S+)[ \t]+ObjectVM\b"
)
components = []

for match in pattern.finditer(text):
    opening = text.find("{", match.end())
    if opening < 0:
        continue

    end = block_end(text, opening)
    block = text[opening:end]
    fields = direct_fields(block)
    which_choice = int(fields.get("whichChoice", "0").strip())

    transparency_match = re.search(
        r"\btransparency\s+([-+0-9.eE]+)", block
    )
    transparency = (
        float(transparency_match.group(1))
        if transparency_match else 0.0
    )
    def numbers(key, count):
        value = fields.get(key, "")
        found = re.findall(
            r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?",
            value
        )
        return [float(x) for x in found[:count]] if len(found) >= count else None

    name = fields.get("name", "")
    name_match = re.match(r'"(.*)"', name)

    parent = re.match(r"USE\s+(\S+)", fields.get("parent", ""))
    geometry = fields.get("geometry", "")

    geometry_type = None
    geometry_reference = None
    geometry_def = None
    geometry_node_type = None

    geometry_match = re.match(
        r"(?:DEF\s+(\S+)\s+)?(USE\s+(\S+)|([A-Za-z]\w*))",
        geometry
    )

    if geometry_match:
        geometry_def = geometry_match.group(1)
        if geometry_match.group(3):
            geometry_type = "USE"
            geometry_reference = geometry_match.group(3)
        else:
            geometry_type = "DEF" if geometry_def else "INLINE"
            geometry_node_type = geometry_match.group(4)

    components.append({
        "def": match.group(1),
        "name": name_match.group(1) if name_match else None,
        "parent": parent.group(1) if parent else None,
        "translation": numbers("translation", 3),
        "rotation": numbers("rotation", 4),
        "center": numbers("center", 3),
        "scale": numbers("scale", 3),
        "scale_orientation": numbers("scaleOrientation", 4),
        "which_choice": which_choice,
        "transparency": transparency,
        "geometry_type": geometry_type,
        "geometry_reference": geometry_reference,
        "geometry_def": geometry_def,
        "geometry_node_type": geometry_node_type,
        "has_children": "children" in fields
    })

output.parent.mkdir(parents=True, exist_ok=True)
output.write_text(json.dumps(components, indent=2), encoding="utf-8")

print("Component inventory complete")
print("Components found:", len(components))
print("Named components:", sum(bool(c["name"]) for c in components))
print("Components with parents:", sum(bool(c["parent"]) for c in components))
print("Components with geometry:", sum(bool(c["geometry_type"]) for c in components))
print("Inventory:", output.resolve())
