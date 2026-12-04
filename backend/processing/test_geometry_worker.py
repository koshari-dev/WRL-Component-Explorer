"""Synthetic tests for checkpointed INLINE and shared geometry export."""

import json
import tempfile
import unittest
from pathlib import Path

from backend.processing.geometry_worker import run_geometry_job
from backend.processing.job_manager import JobManager


class GeometryWorkerTests(unittest.TestCase):
    def test_inline_and_shared_export_and_resume(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)

            source = root / "source.wrl"
            source.write_text(
                """
                DEF inlinePart ObjectVM {
                    geometry IndexedFaceSet {
                        coord Coordinate {
                            point [
                                0 0 0,
                                1 0 0,
                                0 1 0
                            ]
                        }
                        coordIndex [0 1 2 -1]
                    }
                }

                Shape {
                    geometry DEF sharedMesh IndexedFaceSet {
                        coord Coordinate {
                            point [
                                0 0 0,
                                2 0 0,
                                0 2 0
                            ]
                        }
                        coordIndex [0 1 2 -1]
                    }
                }
                """,
                encoding="utf-8",
            )

            inventory = root / "inventory.json"
            inventory.write_text(
                json.dumps([
                    {
                        "def": "inlinePart",
                        "geometry_type": "INLINE",
                    }
                ]),
                encoding="utf-8",
            )

            catalogue = root / "catalogue.json"
            catalogue.write_text(
                json.dumps({
                    "geometries": {
                        "sharedMesh": {
                            "node_type": "IndexedFaceSet",
                            "instance_count": 2,
                        }
                    }
                }),
                encoding="utf-8",
            )

            job = JobManager.create(
                root / "job",
                source,
                {"test": "synthetic"},
            )

            events = []

            result = run_geometry_job(
                job,
                source,
                inventory,
                catalogue,
                progress_callback=events.append,
            )

            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["total"], 2)
            self.assertEqual(result["completed"], 2)
            self.assertEqual(result["failed"], 0)

            inline_obj = root / "job/resources/inline_inlinePart.obj"
            shared_obj = root / "job/resources/sharedMesh.obj"

            self.assertTrue(inline_obj.is_file())
            self.assertTrue(shared_obj.is_file())
            self.assertIn("f 1 2 3", inline_obj.read_text())
            self.assertIn("f 1 2 3", shared_obj.read_text())
            self.assertEqual(len(events), 2)

            # A closed progress pipe must not fail committed exports.
            broken_pipe_job = JobManager.create(
                root / "broken-pipe-job",
                source,
                {"test": "broken-progress-pipe"},
            )

            def broken_progress_pipe(_event):
                raise BrokenPipeError("progress consumer closed")

            pipe_result = run_geometry_job(
                broken_pipe_job,
                source,
                inventory,
                catalogue,
                progress_callback=broken_progress_pipe,
            )
            self.assertEqual(pipe_result["status"], "completed")
            self.assertEqual(pipe_result["completed"], 2)
            self.assertEqual(pipe_result["failed"], 0)

            # The first run must persist its source byte index.
            cache_path = root / "job/source-index.json"
            self.assertTrue(cache_path.is_file())

            # A valid cache must be reused without rescanning the WRL.
            from unittest.mock import patch

            with patch(
                "backend.processing.geometry_worker.build_index",
                side_effect=AssertionError("Valid cache was not reused"),
            ):
                resumed = run_geometry_job(
                    JobManager(root / "job"),
                    source,
                    inventory,
                    catalogue,
                )

            self.assertEqual(resumed["status"], "completed")
            self.assertEqual(resumed["skipped"], 2)
            self.assertEqual(resumed["completed"], 2)

            # A corrupt cache must be rebuilt automatically.
            cache_path.write_text("{invalid JSON", encoding="utf-8")

            rebuilt = run_geometry_job(
                JobManager(root / "job"),
                source,
                inventory,
                catalogue,
            )

            self.assertEqual(rebuilt["status"], "completed")
            self.assertEqual(rebuilt["skipped"], 2)

            from backend.processing.source_indexer import load_index

            loaded = load_index(source, cache_path)
            self.assertEqual(
                loaded["source"]["sha256"],
                JobManager(root / "job").status()["source"]["sha256"],
            )

    def test_rejects_changed_source(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source.wrl"
            source.write_text("# original\n", encoding="utf-8")

            job = JobManager.create(
                root / "job",
                source,
            )

            source.write_text("# changed\n", encoding="utf-8")

            inventory = root / "inventory.json"
            inventory.write_text("[]", encoding="utf-8")

            catalogue = root / "catalogue.json"
            catalogue.write_text(
                '{"geometries": {}}',
                encoding="utf-8",
            )

            with self.assertRaises(ValueError):
                run_geometry_job(
                    job,
                    source,
                    inventory,
                    catalogue,
                )


    def _make_two_resource_fixture(self, root):
        source = root / "source.wrl"
        source.write_text(
            """
            DEF inlinePart ObjectVM {
                geometry IndexedFaceSet {
                    coord Coordinate {
                        point [0 0 0, 1 0 0, 0 1 0]
                    }
                    coordIndex [0 1 2 -1]
                }
            }

            Shape {
                geometry DEF sharedMesh IndexedFaceSet {
                    coord Coordinate {
                        point [0 0 0, 2 0 0, 0 2 0]
                    }
                    coordIndex [0 1 2 -1]
                }
            }
            """,
            encoding="utf-8",
        )

        inventory = root / "inventory.json"
        inventory.write_text(
            json.dumps([
                {
                    "def": "inlinePart",
                    "geometry_type": "INLINE",
                }
            ]),
            encoding="utf-8",
        )

        catalogue = root / "catalogue.json"
        catalogue.write_text(
            json.dumps({
                "geometries": {
                    "sharedMesh": {
                        "node_type": "IndexedFaceSet",
                        "instance_count": 1,
                    }
                }
            }),
            encoding="utf-8",
        )

        manager = JobManager.create(
            root / "job",
            source,
            {"test": "indexed-reader-safety"},
        )

        return source, inventory, catalogue, manager

    def test_worker_does_not_read_entire_source_as_text(self):
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source, inventory, catalogue, manager = (
                self._make_two_resource_fixture(root)
            )

            original_read_text = Path.read_text

            def guarded_read_text(path, *args, **kwargs):
                if path.resolve() == source.resolve():
                    raise AssertionError(
                        "Worker attempted to read the entire WRL as text"
                    )
                return original_read_text(path, *args, **kwargs)

            with patch.object(Path, "read_text", guarded_read_text):
                result = run_geometry_job(
                    manager,
                    source,
                    inventory,
                    catalogue,
                )

            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["completed"], 2)
            self.assertTrue(
                (root / "job/resources/inline_inlinePart.obj").is_file()
            )
            self.assertTrue(
                (root / "job/resources/sharedMesh.obj").is_file()
            )

    def test_rejects_inventory_component_missing_from_index(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)

            source = root / "source.wrl"
            source.write_text(
                """
                DEF actualPart ObjectVM {
                    geometry IndexedFaceSet {
                        coord Coordinate {
                            point [0 0 0, 1 0 0, 0 1 0]
                        }
                        coordIndex [0 1 2 -1]
                    }
                }
                """,
                encoding="utf-8",
            )

            inventory = root / "inventory.json"
            inventory.write_text(
                json.dumps([
                    {
                        "def": "missingPart",
                        "geometry_type": "INLINE",
                    }
                ]),
                encoding="utf-8",
            )

            catalogue = root / "catalogue.json"
            catalogue.write_text(
                '{"geometries": {}}',
                encoding="utf-8",
            )

            manager = JobManager.create(
                root / "job",
                source,
                {"test": "missing-index-entry"},
            )

            with self.assertRaisesRegex(
                ValueError,
                "Indexed source block missing for inline:missingPart",
            ):
                run_geometry_job(
                    manager,
                    source,
                    inventory,
                    catalogue,
                )

            self.assertEqual(manager.status()["status"], "failed")
            self.assertEqual(manager.status()["resources"], {})
            resources_dir = root / "job/resources"
            exported_files = [
                item for item in resources_dir.rglob("*")
                if item.is_file()
            ]
            self.assertEqual(exported_files, [])

    def test_hose_only_export_writes_placeholder_and_resumes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source.wrl"
            source.write_text(
                """
                DEF hosePart ObjectVM {
                    appearance Appearance {
                        material Material {
                            transparency 0.25
                        }
                    }
                    geometry HoseSplineFlow2 {
                        Objects [
                            Transform { translation 1 0 0 }
                            Transform {}
                        ]
                        Points [
                            0 0 0,
                            0 1 0
                        ]
                        Tangents [
                            0 1 0,
                            0 1 0
                        ]
                        PointsPerSegment 4
                        SpineCurvature 1
                        HasFlow TRUE
                        FlowDiameter 0.2
                    }
                }
                """,
                encoding="utf-8",
            )

            inventory = root / "inventory.json"
            inventory.write_text(
                json.dumps([
                    {
                        "def": "hosePart",
                        "geometry_type": "INLINE",
                        "geometry_node_type": "HoseSplineFlow2",
                    },
                    {
                        "def": "bad/id",
                        "geometry_type": "INLINE",
                    },
                ]),
                encoding="utf-8",
            )

            catalogue = root / "catalogue.json"
            catalogue.write_text(
                json.dumps({"geometries": {}}),
                encoding="utf-8",
            )

            manager = JobManager.create(
                root / "job",
                source,
                {"test": "hose-only-export"},
            )

            result = run_geometry_job(
                manager,
                source,
                inventory,
                catalogue,
                resource_kinds=("hose",),
            )

            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["total"], 1)
            self.assertEqual(result["completed"], 1)
            self.assertEqual(result["failed"], 0)

            hose_path = root / "job/resources/hose_hosePart.json"
            self.assertTrue(hose_path.is_file())
            data = json.loads(hose_path.read_text(encoding="utf-8"))

            self.assertEqual(data["format"], "hose-spline-flow2-v1")
            self.assertEqual(data["component_id"], "hosePart")
            self.assertEqual(data["status"], "placeholder")
            self.assertEqual(data["reason"], "hose geometry export deferred")
            self.assertNotIn("sampled_spine", data)

            resumed = run_geometry_job(
                JobManager(root / "job"),
                source,
                inventory,
                catalogue,
                resource_kinds=("hose",),
            )
            self.assertEqual(resumed["status"], "completed")
            self.assertEqual(resumed["total"], 1)
            self.assertEqual(resumed["skipped"], 1)
            self.assertEqual(resumed["completed"], 1)

    def test_detects_source_change_between_indexed_reads(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source, inventory, catalogue, manager = (
                self._make_two_resource_fixture(root)
            )

            def modify_source_after_first_export(event):
                if event["completed"] == 1:
                    original = source.read_bytes()
                    changed = original.replace(
                        b"inlinePart",
                        b"inlineXart",
                        1,
                    )
                    self.assertNotEqual(original, changed)
                    self.assertEqual(len(original), len(changed))
                    source.write_bytes(changed)

            with self.assertRaisesRegex(
                ValueError,
                "Source file changed after reader verification",
            ):
                run_geometry_job(
                    manager,
                    source,
                    inventory,
                    catalogue,
                    progress_callback=modify_source_after_first_export,
                )

            state = manager.status()
            self.assertEqual(state["status"], "failed")

            # The first completed export remains safely committed.
            self.assertTrue(
                (root / "job/resources/inline_inlinePart.obj").is_file()
            )

            # The second export must not be committed.
            self.assertFalse(
                (root / "job/resources/sharedMesh.obj").exists()
            )


    def test_cable_flat_export_and_resume(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)

            source = root / "source.wrl"
            source.write_text(
                "DEF cablePart ObjectVM { geometry CableFlat { } }\\n",
                encoding="utf-8",
            )

            procedural = {
                "points": [[0, 0, 0], [2, 0, 0]],
                "tangents": [[1, 0, 0], [1, 0, 0]],
                "cross_orientations": [[0, 1, 0], [0, 1, 0]],
                "points_per_segment": 2,
                "cross_width": 0.5,
                "cross_height": 0.1,
            }

            inventory = root / "inventory.json"
            inventory.write_text(
                json.dumps([{
                    "def": "cablePart",
                    "geometry_type": "INLINE",
                    "geometry_node_type": "CableFlat",
                    "procedural_geometry": procedural,
                }]),
                encoding="utf-8",
            )

            catalogue = root / "catalogue.json"
            catalogue.write_text(
                json.dumps({"geometries": {}}),
                encoding="utf-8",
            )

            manager = JobManager.create(
                root / "job",
                source,
                {"test": "cable-flat-export"},
            )

            result = run_geometry_job(
                manager,
                source,
                inventory,
                catalogue,
            )

            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["total"], 1)
            self.assertEqual(result["completed"], 1)
            self.assertEqual(result["failed"], 0)

            obj_path = root / "job/resources/inline_cablePart.obj"
            self.assertTrue(obj_path.is_file())

            obj_text = obj_path.read_text(encoding="utf-8")
            vertices = [
                line for line in obj_text.splitlines()
                if line.startswith("v ")
            ]
            faces = [
                line for line in obj_text.splitlines()
                if line.startswith("f ")
            ]

            self.assertGreater(len(vertices), 8)
            self.assertGreater(len(faces), 0)
            self.assertTrue(all(
                len(line.split()) == 4 for line in faces
            ))

            resumed = run_geometry_job(
                JobManager(root / "job"),
                source,
                inventory,
                catalogue,
            )

            self.assertEqual(resumed["status"], "completed")
            self.assertEqual(resumed["total"], 1)
            self.assertEqual(resumed["skipped"], 1)
            self.assertEqual(resumed["completed"], 1)


if __name__ == "__main__":
    unittest.main()
