from pathlib import Path
import re
import math
import sys

source = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/tmp/TOPIC_0000000009.static.wrl")
output = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("exports/oil_sump_pan.obj")
text = source.read_text(encoding="utf-8")

def matching_brace(s, start):
    depth = 0
    in_string = False
    escaped = False
    in_comment = False

    for i in range(start, len(s)):
        c = s[i]

        if in_comment:
            if c == "\n":
                in_comment = False
            continue

        if in_string:
            if escaped:
                escaped = False
            elif c == "\\":
                escaped = True
            elif c == '"':
                in_string = False
            continue

        if c == "#":
            in_comment = True
        elif c == '"':
            in_string = True
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return i + 1

    raise ValueError("Unmatched brace")

marker = "DEF EI-0000012549_(OIL_PAN_B58TUE_RWD)_4 ObjectVM"
pos = text.find(marker)
if pos < 0:
    raise ValueError("Oil Pan ObjectVM not found")

obj_open = text.find("{", pos)
obj_end = matching_brace(text, obj_open)
component = text[obj_open:obj_end]

geom_pos = component.find("geometry IndexedFaceSet")
if geom_pos < 0:
    raise ValueError("Inline IndexedFaceSet not found")

geom_open = component.find("{", geom_pos)
geom_end = matching_brace(component, geom_open)
geometry = component[geom_open:geom_end]

def array_values(pattern, label):
    match = re.search(pattern, geometry, re.S)
    if not match:
        raise ValueError(f"{label} array not found")
    return match.group(1)

point_text = array_values(r"\bpoint\s*\[([\s\S]*?)\]", "point")
index_text = array_values(r"\bcoordIndex\s*\[([\s\S]*?)\]", "coordIndex")

numbers = re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", point_text)
coords = [float(v) for v in numbers]
if len(coords) % 3:
    raise ValueError("Coordinate count is not divisible by 3")

vertices = [coords[i:i+3] for i in range(0, len(coords), 3)]
indices = [int(v) for v in re.findall(r"-?\d+", index_text)]

faces = []
face = []
for index in indices:
    if index == -1:
        if len(face) >= 3:
            faces.append(face)
        face = []
    else:
        if index < 0 or index >= len(vertices):
            raise ValueError(f"Invalid coordinate index: {index}")
        face.append(index + 1)
if len(face) >= 3:
    faces.append(face)

def field_values(name, count):
    match = re.search(rf"\b{name}\s+((?:[-+0-9.eE]+\s*){{{count}}})", component)
    if not match:
        raise ValueError(f"{name} field not found")
    return [float(v) for v in match.group(1).split()]

translation = field_values("translation", 3)
rotation = field_values("rotation", 4)
scale = field_values("scale", 3)

axis = rotation[:3]
angle = rotation[3]
length = math.sqrt(sum(v*v for v in axis))
if length:
    axis = [v / length for v in axis]

x, y, z = axis
c = math.cos(angle)
s = math.sin(angle)
t = 1 - c

matrix = [
    [t*x*x+c, t*x*y-s*z, t*x*z+s*y],
    [t*x*y+s*z, t*y*y+c, t*y*z-s*x],
    [t*x*z-s*y, t*y*z+s*x, t*z*z+c]
]

transformed = []
for vertex in vertices:
    scaled = [vertex[i] * scale[i] for i in range(3)]
    rotated = [
        sum(matrix[row][col] * scaled[col] for col in range(3))
        for row in range(3)
    ]
    transformed.append([
        rotated[i] + translation[i] for i in range(3)
    ])

output.parent.mkdir(parents=True, exist_ok=True)
with output.open("w") as f:
    f.write("# Oil Sump Pan extracted from RapidManual VRML\n")
    for v in transformed:
        f.write("v {:.9g} {:.9g} {:.9g}\n".format(*v))
    for face in faces:
        f.write("f " + " ".join(map(str, face)) + "\n")

mins = [min(v[i] for v in transformed) for i in range(3)]
maxs = [max(v[i] for v in transformed) for i in range(3)]

print("Oil Sump Pan export complete")
print("Vertices:", len(vertices))
print("Faces:", len(faces))
print("Translation:", translation)
print("Rotation:", rotation)
print("Scale:", scale)
print("Bounding dimensions:", [round(maxs[i]-mins[i], 6) for i in range(3)], "m")
print("OBJ:", output.resolve())
