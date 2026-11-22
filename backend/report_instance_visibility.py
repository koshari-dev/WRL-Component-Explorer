from pathlib import Path
import re
import json

SOURCE = Path("/tmp/TOPIC_0000000009.static.wrl")
CATALOGUE = Path("exports/geometry_catalogue.json")

text = SOURCE.read_text(encoding="utf-8")
catalogue = json.loads(CATALOGUE.read_text(encoding="utf-8"))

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
    start = 0

    for i, c in enumerate(block):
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
            if depth == 1:
                line = block[start:i].strip()
                m = re.match(r"(\w+)\s+(.*)", line, re.S)
                if m:
                    fields[m.group(1)] = m.group(2).strip()
            depth -= 1
        elif c == "\n":
            if depth == 1:
                line = block[start:i].strip()
                m = re.match(r"(\w+)\s+(.*)", line, re.S)
                if m:
                    fields[m.group(1)] = m.group(2).strip()
            start = i + 1

    return fields

pattern = re.compile(
    r"(?m)^[ \t]*DEF[ \t]+(\S+)[ \t]+ObjectVM\b"
)

blocks = {}
for match in pattern.finditer(text):
    opening = text.find("{", match.end())
    if opening < 0:
        continue
    end = block_end(text, opening)
    blocks[match.group(1)] = direct_fields(text[opening:end])

print("WRL COMPONENT VISIBILITY REPORT")
print("=" * 75)

total = 0
for geometry_id, geometry in catalogue["geometries"].items():
    print(f"\nGEOMETRY: {geometry_id} ({geometry['node_type']})")
    print("-" * 75)

    for instance in geometry["instances"]:
        definition = instance["component_def"]
        fields = blocks.get(definition, {})

        choice = fields.get("whichChoice", "default (0)")
        start = text.find("DEF " + definition + " ObjectVM")
        opening = text.find("{", start)
        end = block_end(text, opening)
        component_block = text[opening:end]

        transparency = re.search(
            r"\btransparency\s+([-+0-9.eE]+)", component_block
        )

        transparency = (
            transparency.group(1) if transparency else "default (0)"
        )

        print(f"\n{instance['component_name']}")
        print(f"  DEF:          {definition}")
        print(f"  Parent:       {instance.get('parent')}")
        print(f"  whichChoice:  {choice}")
        print(f"  Transparency: {transparency}")
        print(f"  Translation:  {fields.get('translation', 'default (0 0 0)')}")
        print(f"  Rotation:     {fields.get('rotation', 'default (0 0 1 0)')}")
        print(f"  Scale:        {fields.get('scale', 'default (1 1 1)')}")

        total += 1

print("\n" + "=" * 75)
print("Instances reported:", total)
print("Expected instances:", catalogue["total_instances"])
print("Report complete. No project data was modified.")
