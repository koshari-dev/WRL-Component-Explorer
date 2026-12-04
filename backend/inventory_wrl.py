from pathlib import Path
import re
import json
import sys
import math

source = Path(sys.argv[1])
output = Path(sys.argv[2])

component_pattern = re.compile(
    r"^[ \t]*DEF[ \t]+(\S+)[ \t]+ObjectVM\b"
)
field_pattern = re.compile(r"(\w+)(?:\s+(.*))?")
number_pattern = re.compile(
    r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"
)

def cable_flat_numbers(block, field_name):
    # Reject non-finite tokens rather than silently skipping them.
    if re.search(r"(?i)\b(?:nan|inf|infinity)\b", block):
        raise ValueError(
            f"CableFlat {field_name} contains a non-finite number"
        )

    values = [float(x) for x in number_pattern.findall(block)]
    if not all(math.isfinite(value) for value in values):
        raise ValueError(
            f"CableFlat {field_name} contains a non-finite number"
        )
    return values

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
        "shape_pending": False,
        "shape_depth": None,
        "transparency": 0.0,
        "transparency_found": False,
        "appearance_pending": False,
        "appearance_depth": None,
        "material_pending": False,
        "material_depth": None,
        "hose_pending": False,
        "hose_depth": None,
        "hose_lines": [],
        "cable_flat_pending": False,
        "cable_flat_depth": None,
        "cable_flat_lines": [],
    }

def parse_numbers(fields, key, count):
    value = fields.get(key, "")
    found = number_pattern.findall(value)
    return (
        [float(x) for x in found[:count]]
        if len(found) >= count else None
    )

def parse_hose_geometry(lines):
    raw = "\n".join(lines)

    def array_block(name):
        match = re.search(r"\b" + re.escape(name) + r"\s*\[(.*?)\]", raw, re.S)
        return match.group(1) if match else None

    def vectors(name):
        block = array_block(name)
        if block is None:
            return None
        values = [float(x) for x in number_pattern.findall(block)]
        if len(values) % 3:
            raise ValueError(f"{name} contains an incomplete 3D vector")
        return [values[i:i + 3] for i in range(0, len(values), 3)]

    objects_block = array_block("Objects")
    objects = None
    if objects_block is not None:
        objects = []
        for match in re.finditer(r"\bUSE\s+([^\s\]]+)|\bTransform\s*\{[^{}]*\}", objects_block):
            token = match.group(0)
            if token.startswith("USE"):
                objects.append({"type": "USE", "def": match.group(1)})
            else:
                objects.append({"type": "Transform"})

    settings = {}
    setting_names = (
        "SpineCurvature", "PointsPerSegment", "WireDiameter",
        "cross_quality", "UseIntermediateTangents", "HasFlow",
        "IsBubble", "FlowDiameter", "NumOfItems", "FlowCycleTime",
        "InvertFlow", "FlowColor", "FlowTransparency"
    )
    for line in lines:
        for name in setting_names:
            match = re.match(r"^\s*" + re.escape(name) + r"\s+(.+?)\s*$", line)
            if not match:
                continue
            value = match.group(1)
            nums = number_pattern.findall(value)
            if name == "FlowColor":
                settings[name] = [float(x) for x in nums[:3]]
            elif name in ("HasFlow", "IsBubble", "UseIntermediateTangents", "InvertFlow"):
                settings[name] = value.strip().upper() == "TRUE"
            elif nums:
                settings[name] = float(nums[0])
            else:
                settings[name] = value.strip()
            break

    points = vectors("Points")
    tangents = vectors("Tangents")
    if objects is None or points is None or tangents is None:
        raise ValueError("HoseSplineFlow2 is missing Objects, Points or Tangents")
    if not (len(objects) == len(points) == len(tangents)):
        raise ValueError(f"HoseSplineFlow2 array lengths differ: Objects={len(objects)}, Points={len(points)}, Tangents={len(tangents)}")

    return {"objects": objects, "points": points, "tangents": tangents, "settings": settings}



def parse_cable_flat_geometry(lines):
    raw = "\n".join(lines)

    def array_block(name):
        match = re.search(
            r"\b" + re.escape(name) + r"\s*\[(.*?)\]",
            raw,
            re.S,
        )
        return match.group(1) if match else None

    def vectors(name):
        block = array_block(name)
        if block is None:
            return None
        values = cable_flat_numbers(block, name)
        if len(values) % 3:
            raise ValueError(
                f"CableFlat {name} contains an incomplete 3D vector"
            )
        return [values[i:i + 3] for i in range(0, len(values), 3)]

    def scalar(name):
        match = re.search(
            r"^\s*" + re.escape(name) + r"\s+(.+?)\s*$",
            raw,
            re.M,
        )
        if not match:
            return None
        values = cable_flat_numbers(match.group(1), name)
        if len(values) != 1:
            raise ValueError(f"CableFlat {name} must contain one number")
        return values[0]

    points = vectors("Points")
    tangents = vectors("Tangents")
    orientations = vectors("CrossOrientations")
    per_segment = scalar("PointsPerSegment")
    width = scalar("CrossWidth")
    height = scalar("CrossHeight")

    if any(value is None for value in (
        points, tangents, orientations, per_segment, width, height
    )):
        raise ValueError(
            "CableFlat is missing a required array or dimension field"
        )

    counts = (len(points), len(tangents), len(orientations))
    if len(set(counts)) != 1:
        raise ValueError(
            "CableFlat array lengths differ: "
            f"Points={counts[0]}, Tangents={counts[1]}, "
            f"CrossOrientations={counts[2]}"
        )
    if len(points) < 2:
        raise ValueError("CableFlat requires at least two points")
    if per_segment < 1 or not per_segment.is_integer():
        raise ValueError("CableFlat PointsPerSegment must be a positive integer")
    if width <= 0 or height <= 0:
        raise ValueError("CableFlat dimensions must be positive")

    return {
        "points": points,
        "tangents": tangents,
        "cross_orientations": orientations,
        "points_per_segment": int(per_segment),
        "cross_width": width,
        "cross_height": height,
    }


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
        "has_children": "children" in fields,
        "procedural_geometry": (
            parse_hose_geometry(state["hose_lines"])
            if geometry_node_type == "HoseSplineFlow2"
            else parse_cable_flat_geometry(state["cable_flat_lines"])
            if geometry_node_type == "CableFlat"
            else None
        )
    })

def capture_field(state, line):
    match = field_pattern.match(line.strip())
    if not match:
        return

    key = match.group(1)
    value = (match.group(2) or "").strip()

    state["fields"][key] = value

    if key == "geometry" and re.match(r"HoseSplineFlow2\b", value):
        state["hose_pending"] = True

    if key == "geometry" and re.match(r"CableFlat\b", value):
        state["cable_flat_pending"] = True

    if key == "appearance" and re.match(r"Appearance\b", value):
        state["appearance_pending"] = True

    if (
        key == "material"
        and state["appearance_depth"] is not None
        and re.match(r"(?:DEF\s+\S+\s+)?Material\b", value)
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

    if current is not None and re.match(r"^\s*Shape\b", clean_line):
        current["shape_pending"] = True

    # Capture fields before processing braces on this line.
    if current is not None:
        if depth == current["open_depth"]:
            capture_field(current, clean_line)

        elif current["shape_depth"] is not None and depth == current["shape_depth"]:
            nested_field = field_pattern.match(clean_line.strip())
            if nested_field and nested_field.group(1) == "geometry":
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
                        r"(?:DEF\s+\S+\s+)?Material\b",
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

    if current is not None and current["hose_depth"] is not None and depth >= current["hose_depth"]:
        current["hose_lines"].append(clean_line)

    if current is not None and current["cable_flat_depth"] is not None and depth >= current["cable_flat_depth"]:
        current["cable_flat_lines"].append(clean_line)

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

            if current is not None and current["hose_pending"]:
                current["hose_depth"] = depth
                current["hose_pending"] = False

            if current is not None and current["cable_flat_pending"]:
                current["cable_flat_depth"] = depth
                current["cable_flat_pending"] = False

            if pending_def is not None:
                component_stack.append(
                    new_component(pending_def, depth)
                )
                pending_def = None
                current = component_stack[-1]

            elif current is not None:
                if current["shape_pending"]:
                    current["shape_depth"] = depth
                    current["shape_pending"] = False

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
                and current["shape_depth"] is not None
                and depth == current["shape_depth"]
            ):
                current["shape_depth"] = None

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

            if current is not None and current["hose_depth"] is not None and depth < current["hose_depth"]:
                current["hose_depth"] = None

            if current is not None and current["cable_flat_depth"] is not None and depth < current["cable_flat_depth"]:
                current["cable_flat_depth"] = None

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
