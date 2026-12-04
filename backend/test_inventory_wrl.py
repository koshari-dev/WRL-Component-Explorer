import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


PARSER = Path(__file__).with_name("inventory_wrl.py")


class InventoryNestedShapeGeometryTests(unittest.TestCase):
    def test_inline_def_and_use_geometry_inside_shape(self):
        source_text = r'''
# Synthetic WRL regression fixture
DEF inlinePart ObjectVM
{
    name "Inline part"
    representations
    [
        Shape
        {
            geometry IndexedFaceSet
            {
                coord Coordinate
                {
                    point [ 0 0 0, 1 0 0, 0 1 0 ]
                }
                coordIndex [ 0, 1, 2, -1 ]
            }
        }
    ]
}

DEF sharedPart ObjectVM
{
    name "Shared definition"
    representations
    [
        Shape
        {
            geometry DEF sharedMesh IndexedFaceSet
            {
                coord Coordinate
                {
                    point [ 0 0 0, 1 0 0, 0 1 0 ]
                }
                coordIndex [ 0, 1, 2, -1 ]
            }
        }
    ]
}

DEF firstUse ObjectVM
{
    name "First shared instance"
    representations
    [
        Shape
        {
            geometry USE sharedMesh
        }
    ]
}

DEF secondUse ObjectVM
{
    name "Second shared instance"
    representations
    [
        Shape
        {
            geometry USE sharedMesh
        }
    ]
}
'''

        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            source = temp / "fixture.wrl"
            output = temp / "inventory.json"
            source.write_text(source_text, encoding="utf-8")

            result = subprocess.run(
                [sys.executable, str(PARSER), str(source), str(output)],
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(
                result.returncode, 0,
                msg=f"Parser failed:\n{result.stdout}\n{result.stderr}",
            )

            components = json.loads(output.read_text(encoding="utf-8"))
            by_def = {component["def"]: component for component in components}

        self.assertEqual(set(by_def), {
            "inlinePart", "sharedPart", "firstUse", "secondUse"
        })

        inline = by_def["inlinePart"]
        self.assertEqual(inline["geometry_type"], "INLINE")
        self.assertEqual(inline["geometry_node_type"], "IndexedFaceSet")

        shared = by_def["sharedPart"]
        self.assertEqual(shared["geometry_type"], "DEF")
        self.assertEqual(shared["geometry_def"], "sharedMesh")
        self.assertEqual(shared["geometry_node_type"], "IndexedFaceSet")

        for component_id in ("firstUse", "secondUse"):
            with self.subTest(component=component_id):
                component = by_def[component_id]
                self.assertEqual(component["geometry_type"], "USE")
                self.assertEqual(
                    component["geometry_reference"], "sharedMesh"
                )


    def test_cable_flat_geometry_inside_shape(self):
        source_text = r"""
DEF cablePart ObjectVM
{
    name "Cable part"
    representations
    [
        Shape
        {
            geometry CableFlat
            {
                Points [
                    0 0 0,
                    1 0 0
                ]
                Tangents [
                    1 0 0,
                    1 0 0
                ]
                CrossOrientations [
                    0 1 0,
                    0 1 0
                ]
                PointsPerSegment 20
                CrossWidth 0.68
                CrossHeight 0.0005
            }
        }
    ]
}
"""

        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            source = temp / "cable.wrl"
            output = temp / "inventory.json"
            source.write_text(source_text, encoding="utf-8")

            result = subprocess.run(
                [sys.executable, str(PARSER), str(source), str(output)],
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(
                result.returncode, 0,
                msg=f"Parser failed:\n{result.stdout}\n{result.stderr}",
            )

            components = json.loads(output.read_text(encoding="utf-8"))

        self.assertEqual(len(components), 1)
        component = components[0]
        self.assertEqual(component["geometry_type"], "INLINE")
        self.assertEqual(component["geometry_node_type"], "CableFlat")
        self.assertEqual(
            component["procedural_geometry"],
            {
                "points": [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0]],
                "tangents": [[1.0, 0.0, 0.0], [1.0, 0.0, 0.0]],
                "cross_orientations": [
                    [0.0, 1.0, 0.0], [0.0, 1.0, 0.0]
                ],
                "points_per_segment": 20,
                "cross_width": 0.68,
                "cross_height": 0.0005,
            },
        )


    def test_cable_flat_rejects_non_finite_values(self):
        valid_source = """\\
DEF cablePart ObjectVM
{
    representations
    [
        Shape
        {
            geometry CableFlat
            {
                Points [ 0 0 0, 1 0 0 ]
                Tangents [ 1 0 0, 1 0 0 ]
                CrossOrientations [ 0 1 0, 0 1 0 ]
                PointsPerSegment 20
                CrossWidth 0.68
                CrossHeight 0.0005
            }
        }
    ]
}
"""

        malformed_cases = (
            ("array NaN", "Points [ 0 0 0, 1 0 0 ]",
             "Points [ 0 0 0, NaN 0 0 ]"),
            ("array Inf", "Tangents [ 1 0 0, 1 0 0 ]",
             "Tangents [ 1 0 0, Inf 0 0 ]"),
            ("array Infinity", "CrossOrientations [ 0 1 0, 0 1 0 ]",
             "CrossOrientations [ 0 1 0, 0 Infinity 0 ]"),
            ("scalar NaN", "CrossWidth 0.68", "CrossWidth NaN"),
            ("scalar Inf", "CrossHeight 0.0005", "CrossHeight Inf"),
            ("scalar Infinity", "CrossWidth 0.68", "CrossWidth Infinity"),
        )

        for label, original, malformed in malformed_cases:
            with self.subTest(case=label), tempfile.TemporaryDirectory() as temp_dir:
                temp = Path(temp_dir)
                source = temp / "invalid.wrl"
                output = temp / "inventory.json"
                source.write_text(
                    valid_source.replace(original, malformed, 1),
                    encoding="utf-8",
                )

                result = subprocess.run(
                    [sys.executable, str(PARSER), str(source), str(output)],
                    capture_output=True,
                    text=True,
                    check=False,
                )

                self.assertNotEqual(result.returncode, 0)
                self.assertIn(
                    "contains a non-finite number",
                    result.stderr,
                    msg=f"{label} was not rejected explicitly: {result.stderr}",
                )


if __name__ == "__main__":
    unittest.main()
