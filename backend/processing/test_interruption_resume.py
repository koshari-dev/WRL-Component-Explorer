import json
import tempfile
import unittest
from pathlib import Path

from backend.processing.geometry_worker import run_geometry_job
from backend.processing.job_manager import JobManager


class InterruptionResumeTests(unittest.TestCase):
    def test_interruption_and_crash_recovery(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)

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
                    {"def": "inlinePart", "geometry_type": "INLINE"}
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

            manager = JobManager.create(root / "job", source)

            def interrupt_after_first_resource(event):
                raise KeyboardInterrupt("Simulated interruption")

            with self.assertRaises(KeyboardInterrupt):
                run_geometry_job(
                    manager,
                    source,
                    inventory,
                    catalogue,
                    progress_callback=interrupt_after_first_resource,
                )

            state = manager.status()
            self.assertEqual(state["status"], "interrupted")
            self.assertEqual(
                state["resources"]["inline:inlinePart"]["status"],
                "complete",
            )

            # Simulate abrupt power loss while the second resource is active.
            manager.store.set_resource_status(
                "shared:sharedMesh",
                "processing",
            )
            manager.store.set_status("running")

            resumed_events = []
            result = run_geometry_job(
                manager,
                source,
                inventory,
                catalogue,
                progress_callback=resumed_events.append,
            )

            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["skipped"], 1)
            self.assertEqual(result["completed"], 2)
            self.assertEqual(result["failed"], 0)

            self.assertEqual(len(resumed_events), 1)
            self.assertEqual(
                resumed_events[0]["resource_id"],
                "shared:sharedMesh",
            )

            final_state = manager.status()
            self.assertEqual(final_state["status"], "completed")
            self.assertEqual(
                final_state["resources"]["inline:inlinePart"]["status"],
                "complete",
            )
            self.assertEqual(
                final_state["resources"]["shared:sharedMesh"]["status"],
                "complete",
            )


if __name__ == "__main__":
    unittest.main()
