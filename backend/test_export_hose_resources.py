"""Tests for safe HoseSplineFlow2 exporter checkpoint reuse."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import backend.export_hose_resources as exporter
from backend.processing.checkpoint_manager import fingerprint_file
from backend.processing.job_manager import JobManager


class HoseExporterCheckpointTests(unittest.TestCase):

    def test_unique_hose_ids_deduplicates_in_inventory_order(self):
        inventory = [
            {"def": "partA", "geometry_type": "INLINE",
             "geometry_node_type": "HoseSplineFlow2"},
            {"def": "ordinary", "geometry_node_type": "IndexedFaceSet"},
            {"def": "partB", "geometry_type": "INLINE",
             "geometry_node_type": "HoseSplineFlow2"},
            {"def": "partA", "geometry_type": "INLINE",
             "geometry_node_type": "HoseSplineFlow2"},
        ]

        self.assertEqual(
            exporter.unique_hose_ids(inventory),
            ["partA", "partB"],
        )

    def test_unique_hose_ids_rejects_missing_objectvm_def(self):
        inventory = [
            {"def": "", "geometry_node_type": "HoseSplineFlow2"}
        ]

        with self.assertRaisesRegex(ValueError, "no enclosing ObjectVM DEF"):
            exporter.unique_hose_ids(inventory)

    def test_refuses_resume_when_inventory_or_catalogue_changes(self):
        for changed_input in ("inventory", "catalogue"):
            with self.subTest(changed_input=changed_input):
                with tempfile.TemporaryDirectory() as temporary:
                    root = Path(temporary)

                    source = root / "source.wrl"
                    source.write_text("# synthetic source\n")

                    inventory = root / "inventory.json"
                    inventory.write_text(json.dumps([
                        {
                            "def": "hosePart",
                            "geometry_type": "INLINE",
                            "geometry_node_type": "HoseSplineFlow2",
                        }
                    ]))

                    catalogue = root / "catalogue.json"
                    catalogue.write_text('{"geometries": {}}')

                    config = {
                        **exporter.CONFIG,
                        "inventory": fingerprint_file(inventory),
                        "catalogue": fingerprint_file(catalogue),
                    }

                    job_dir = root / "hose-job"
                    job_dir.mkdir(parents=True)
                    JobManager.initialize_existing(
                        job_dir, source, config
                    )

                    changed_path = (
                        inventory if changed_input == "inventory"
                        else catalogue
                    )
                    changed_data = json.loads(changed_path.read_text())
                    if isinstance(changed_data, list):
                        changed_data.append({"test_change": True})
                    else:
                        changed_data["test_change"] = True
                    changed_path.write_text(json.dumps(changed_data))

                    output_dir = root / "hose-output"

                    with patch("sys.argv", [
                        "export_hose_resources.py",
                        str(source),
                        str(inventory),
                        str(catalogue),
                        str(job_dir),
                        str(output_dir),
                    ]):
                        with patch.object(
                            exporter,
                            "run_geometry_job",
                            side_effect=AssertionError(
                                "Worker must not run with changed inputs"
                            ),
                        ):
                            with self.assertRaisesRegex(
                                ValueError,
                                "different inventory, catalogue",
                            ):
                                exporter.main()


if __name__ == "__main__":
    unittest.main()
