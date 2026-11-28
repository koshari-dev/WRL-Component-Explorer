"""Isolated tests for job lifecycle and recovery."""

import tempfile
import unittest
from pathlib import Path

from backend.processing.job_manager import (
    JobAlreadyRunning,
    JobManager,
    worker_lease,
)


class JobManagerTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.source = self.root / "source.wrl"
        self.source.write_text("# test WRL\n", encoding="utf-8")
        self.job_dir = self.root / "job"

        self.job = JobManager.create(
            self.job_dir,
            self.source,
            {"test": True},
        )

    def tearDown(self):
        self.temporary.cleanup()

    def test_initialize_existing_workspace_and_reopen(self):
        workspace = self.root / "existing-workspace"
        geometry_dir = workspace / "exports" / "geometries"
        geometry_dir.mkdir(parents=True)

        existing_obj = geometry_dir / "existing.obj"
        existing_obj.write_text(
            "v 0 0 0\\nv 1 0 0\\nv 0 1 0\\nf 1 2 3\\n",
            encoding="utf-8",
        )
        original_obj = existing_obj.read_bytes()

        metadata = workspace / "workspace.json"
        metadata.write_text('{"cacheVersion": 2}\\n', encoding="utf-8")
        original_metadata = metadata.read_bytes()

        manager = JobManager.initialize_existing(
            workspace,
            self.source,
            {"test": "existing-workspace"},
        )

        self.assertEqual(manager.status()["status"], "created")
        self.assertTrue((workspace / "job.json").is_file())
        self.assertEqual(existing_obj.read_bytes(), original_obj)
        self.assertEqual(metadata.read_bytes(), original_metadata)

        reopened = JobManager(workspace)
        self.assertEqual(reopened.status(), manager.status())

        with self.assertRaises(FileExistsError):
            JobManager.initialize_existing(workspace, self.source)

        self.assertEqual(existing_obj.read_bytes(), original_obj)

    def test_resource_planning_and_recovery(self):
        self.job.plan_resources(["mesh-a", "mesh-b"])
        self.assertEqual(
            self.job.pending_resources(),
            ["mesh-a", "mesh-b"],
        )

        self.assertTrue(self.job.claim_resource("mesh-a"))

        # Simulate a worker being interrupted.
        self.job.store.set_status("running")
        recovered = self.job.recover()

        self.assertEqual(recovered["status"], "interrupted")
        self.assertEqual(
            recovered["resources"]["mesh-a"]["status"],
            "pending",
        )

    def test_completed_resource_is_skipped(self):
        self.job.plan_resources(["mesh-a"])

        with self.job.store.atomic_output(
            "resources/mesh-a.obj"
        ) as output:
            output.write_text(
                "v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n",
                encoding="utf-8",
            )

        self.job.store.commit_resource(
            "mesh-a",
            "resources/mesh-a.obj",
        )

        self.assertFalse(self.job.claim_resource("mesh-a"))
        self.assertEqual(self.job.pending_resources(), [])

    def test_worker_lease_is_exclusive(self):
        with worker_lease(self.job_dir):
            with self.assertRaises(JobAlreadyRunning):
                with worker_lease(self.job_dir):
                    pass

        # Lock becomes available after the first worker exits.
        with worker_lease(self.job_dir):
            pass

    def test_cannot_complete_with_pending_resources(self):
        self.job.plan_resources(["mesh-a"])

        with self.assertRaises(RuntimeError):
            self.job.complete()


if __name__ == "__main__":
    unittest.main()
