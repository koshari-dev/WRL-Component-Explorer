from pathlib import Path
import re
import json
import sys

source = Path(sys.argv[1])
output = Path(sys.argv[2])

component_pattern = re.compile(
    r"^[ \t]*DEF[ \t]+(\S+)[ \t]+ObjectVM\b"
)
field_pattern = re.compile(r"(\w+)(?:\s+(.*))?")
number_pattern = re.compile(
    r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"
)

components = []
component_stack = []

depth = 0
quote = False
escape = False
comment = False
pending_def = None

def new_component(def_name, opening_depth):
    return {
        "def": def_name,
        "open_depth": opening_depth,
        "fields": {},
        "transparency": 0.0,
        "transparency_found": False,
        "appearance_pending": False,
        "appearance_depth": None,
        "material_pending": False,
        "material_depth": None,
    }

def parse_numbers(fields, key, count):
    value = fields.get(key, "")
    found = number_pattern.findall(value)
    return (
        [float(x) for x in found[:count]]
        if len(found) >= count else None
    )

def finish_component(state):
    fields = state["fields"]

    which_choice = int(fields.get("whichChoice", "0").strip())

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
        "def": state["def"],
        "name": name_match.group(1) if name_match else None,
        "parent": parent.group(1) if parent else None,
        "translation": parse_numbers(fields, "translation", 3),
        "rotation": parse_numbers(fields, "rotation", 4),
        "center": parse_numbers(fields, "center", 3),
        "scale": parse_numbers(fields, "scale", 3),
        "scale_orientation": parse_numbers(fields, "scaleOrientation", 4),
        "which_choice": which_choice,
        "transparency": state["transparency"],
        "geometry_type": geometry_type,
        "geometry_reference": geometry_reference,
        "geometry_def": geometry_def,
        "geometry_node_type": geometry_node_type,
        "has_children": "children" in fields
    })

def capture_field(state, line):
    match = field_pattern.match(line.strip())
    if not match:
        return

    key = match.group(1)
    value = (match.group(2) or "").strip()

    state["fields"][key] = value

    if key == "appearance" and re.match(r"Appearance\b", value):
        state["appearance_pending"] = True

    if (
        key == "material"
        and state["appearance_depth"] is not None
        and re.match(r"Material\b", value)
    ):
        state["material_pending"] = True

def process_line(line):
    global depth, quote, escape, comment, pending_def

    # Remove comments without treating # inside quoted strings as comments.
    in_quote = False
    in_escape = False
    clean_line = []

    for char in line:
        if in_quote:
            clean_line.append(char)
            if in_escape:
                in_escape = False
            elif char == "\\":
                in_escape = True
            elif char == '"':
                in_quote = False
        elif char == '"':
            in_quote = True
            clean_line.append(char)
        elif char == "#":
            break
        else:
            clean_line.append(char)

    clean_line = "".join(clean_line)

    declaration = component_pattern.match(clean_line)
    if declaration:
        pending_def = declaration.group(1)

    current = component_stack[-1] if component_stack else None

    # Capture fields before processing braces on this line.
    if current is not None:
        if depth == current["open_depth"]:
            capture_field(current, clean_line)

        elif (
            current["appearance_depth"] is not None
            and depth == current["appearance_depth"]
        ):
            nested_field = field_pattern.match(clean_line.strip())
            if (
                nested_field
                and nested_field.group(1) == "material"
                and (
                    not nested_field.group(2)
                    or re.match(
                        r"Material\b",
                        nested_field.group(2).strip()
                    )
                )
            ):
                current["material_pending"] = True

        if (
            current["material_depth"] is not None
            and depth >= current["material_depth"]
            and not current["transparency_found"]
        ):
            transparency_match = re.search(
                r"\btransparency\s+([-+0-9.eE]+)",
                clean_line
            )
            if transparency_match:
                current["transparency"] = float(
                    transparency_match.group(1)
                )
                current["transparency_found"] = True

    for char in line:
        if char == "\n":
            if comment:
                comment = False
            continue

        if comment:
            continue

        if quote:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == '"':
                quote = False
            continue

        if char == "#":
            comment = True
            continue

        if char == '"':
            quote = True
            continue

        if char == "{":
            depth += 1

            if pending_def is not None:
                component_stack.append(
                    new_component(pending_def, depth)
                )
                pending_def = None
                current = component_stack[-1]

            elif current is not None:
                if (
                    current["appearance_pending"]
                    and depth == current["open_depth"] + 1
                ):
                    current["appearance_depth"] = depth
                    current["appearance_pending"] = False

                elif (
                    current["material_pending"]
                    and current["appearance_depth"] is not None
                    and depth == current["appearance_depth"] + 1
                ):
                    current["material_depth"] = depth
                    current["material_pending"] = False

        elif char == "}":
            if (
                current is not None
                and current["material_depth"] is not None
                and depth == current["material_depth"]
            ):
                current["material_depth"] = None

            if (
                current is not None
                and current["appearance_depth"] is not None
                and depth == current["appearance_depth"]
            ):
                current["appearance_depth"] = None

            depth -= 1

            if (
                component_stack
                and depth == component_stack[-1]["open_depth"] - 1
            ):
                completed = component_stack.pop()
                finish_component(completed)
                current = component_stack[-1] if component_stack else None

def parse():
    global depth, quote, escape, comment, pending_def

    # Reset scanner state.
    depth = 0
    quote = False
    escape = False
    comment = False
    pending_def = None

    # Process one line at a time; no full-file read.
    with source.open("r", encoding="utf-8", errors="replace") as stream:
        for line in stream:
            process_line(line)

    if component_stack:
        raise ValueError(
            f"Unclosed ObjectVM components: {len(component_stack)}"
        )

parse()

output.parent.mkdir(parents=True, exist_ok=True)
output.write_text(
    json.dumps(components, indent=2),
    encoding="utf-8"
)

print("Streaming component inventory complete")
print("Components found:", len(components))
print("Named components:", sum(bool(c["name"]) for c in components))
print("Components with parents:", sum(bool(c["parent"]) for c in components))
print("Components with geometry:", sum(bool(c["geometry_type"]) for c in components))
print("Inventory:", output.resolve())
