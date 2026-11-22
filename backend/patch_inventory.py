from pathlib import Path
import shutil

target = Path(__file__).with_name("inventory_wrl.py")
backup = target.with_suffix(".py.bak")

text = target.read_text(encoding="utf-8")

old = '''    geometry = fields.get("geometry", "")
    geometry_match = re.match(r"([A-Za-z]+)(?:\\s+(\\S+))?", geometry)
'''

new = '''    geometry = fields.get("geometry", "")

    geometry_type = None
    geometry_reference = None
    geometry_def = None
    geometry_node_type = None

    geometry_match = re.match(
        r"(?:DEF\\s+(\\S+)\\s+)?(USE\\s+(\\S+)|([A-Za-z]\\w*))",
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
'''

old_dict = '''        "geometry_type": geometry_match.group(1) if geometry_match else None,
        "geometry_reference": (
            geometry_match.group(2)
            if geometry_match and geometry_match.group(1) == "USE"
            else None
        ),
'''

new_dict = '''        "geometry_type": geometry_type,
        "geometry_reference": geometry_reference,
        "geometry_def": geometry_def,
        "geometry_node_type": geometry_node_type,
'''

if old not in text or old_dict not in text:
    raise SystemExit("PATCH ABORTED: expected original code not found. No changes made.")

shutil.copy2(target, backup)
text = text.replace(old, new, 1)
text = text.replace(old_dict, new_dict, 1)
target.write_text(text, encoding="utf-8")

print("Inventory parser patch applied.")
print("Backup:", backup)
