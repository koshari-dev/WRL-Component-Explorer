"""Validation tests for procedural CableFlat mesh generation."""

import copy
import unittest

from backend.processing.cable_flat_exporter import build_cable_flat_mesh


class CableFlatExporterTests(unittest.TestCase):
    def setUp(self):
        self.valid_data = {
            "points": [[0, 0, 0], [2, 0, 0]],
            "tangents": [[1, 0, 0], [1, 0, 0]],
            "cross_orientations": [[0, 1, 0], [0, 1, 0]],
            "points_per_segment": 2,
            "cross_width": 0.5,
            "cross_height": 0.1,
        }

    def test_valid_data_generates_triangular_mesh(self):
        vertices, faces = build_cable_flat_mesh(self.valid_data)

        self.assertGreater(len(vertices), 8)
        self.assertGreater(len(faces), 0)
        self.assertTrue(all(len(face) == 3 for face in faces))

    def test_rejects_non_finite_vector_coordinates(self):
        cases = (
            ("points", 0, 0, float("nan")),
            ("tangents", 1, 2, float("inf")),
            ("cross_orientations", 0, 1, float("-inf")),
        )

        for field, vector_index, coordinate_index, value in cases:
            with self.subTest(field=field):
                data = copy.deepcopy(self.valid_data)
                data[field][vector_index][coordinate_index] = value

                with self.assertRaisesRegex(ValueError, "non-finite"):
                    build_cable_flat_mesh(data)

    def test_rejects_non_finite_or_non_positive_dimensions(self):
        for field, value in (
            ("cross_width", float("nan")),
            ("cross_width", float("inf")),
            ("cross_height", float("-inf")),
            ("cross_width", 0),
            ("cross_height", -0.1),
        ):
            with self.subTest(field=field, value=value):
                data = copy.deepcopy(self.valid_data)
                data[field] = value

                with self.assertRaises(ValueError):
                    build_cable_flat_mesh(data)

    def test_rejects_malformed_vectors(self):
        data = copy.deepcopy(self.valid_data)
        data["points"][0] = [0, 0]

        with self.assertRaisesRegex(ValueError, "three coordinates"):
            build_cable_flat_mesh(data)

    def test_rejects_boolean_subdivision_count(self):
        data = copy.deepcopy(self.valid_data)
        data["points_per_segment"] = True

        with self.assertRaisesRegex(ValueError, "positive integer"):
            build_cable_flat_mesh(data)


if __name__ == "__main__":
    unittest.main()
