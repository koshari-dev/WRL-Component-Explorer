"""Isolated tests for abrupt process termination and recovery."""

import select
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from backend.processing.job_manager import (
    JobManager,
    worker_lease,
)


CHILD_CODE = r"""
import sys
import time
from pathlib import Path

from backend.processing.job_manager import JobManager, worker_lease

job_dir = Path(sys.argv[1])
phase = sys.argv[2]
manager = JobManager(job_dir)
resource_id = "shared:testMesh"
relative_path = "resources/testMesh.obj"

with worker_lease(job_dir):
    manager.start()
    manager.plan_resources([resource_id])

    if not manager.claim_resource(resource_id):
        raise RuntimeError("Could not claim test resource")

    with manager.store.atomic_output(relative_path) as output:
        output.write_text(
            "v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n",
            encoding="utf-8",
        )

    if phase == "after_rename":
        # atomic_output has renamed and synced the final OBJ.
        # The manifest still says processing.
        print("OUTPUT_RENAMED", flush=True)

    elif phase == "after_manifest":
        manager.store.commit_resource(resource_id, relative_path)
        # The manifest now records a verified completed resource.
        print("MANIFEST_COMMITTED", flush=True)

    else:
        raise ValueError("Unknown crash phase")

    time.sleep(60)
"""


class ProcessCrashTests(unittest.TestCase):

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.source = self.root / "source.wrl"
        self.source.write_text("# test source\n", encoding="utf-8")
        self.job_dir = self.root / "job"
        self.manager = JobManager.create(self.job_dir, self.source)

    def tearDown(self):
        self.temporary.cleanup()

    def _kill_child_at_phase(self, phase, expected_signal):
        child = subprocess.Popen(
            [
                sys.executable,
                "-c",
                CHILD_CODE,
                str(self.job_dir),
                phase,
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=Path.cwd(),
        )

        try:
            ready, _, _ = select.select([child.stdout], [], [], 15)

            self.assertTrue(
                ready,
                f"Child did not reach crash point: {phase}",
            )

            signal = child.stdout.readline().strip()
            self.assertEqual(signal, expected_signal)

            child.kill()
            child.wait(timeout=10)

        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=10)

            if child.stdout:
                child.stdout.close()
            if child.stderr:
                child.stderr.close()

    def test_abrupt_worker_termination_and_recovery(self):
        child = subprocess.Popen(
            [
                sys.executable,
                "-c",
                r"""
import sys
import time
from pathlib import Path
from backend.processing.job_manager import JobManager, worker_lease

job_dir = Path(sys.argv[1])
manager = JobManager(job_dir)

with worker_lease(job_dir):
    manager.start()
    manager.plan_resources(["shared:testMesh"])
    manager.claim_resource("shared:testMesh")
    print("CLAIMED", flush=True)
    time.sleep(60)
""",
                str(self.job_dir),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=Path.cwd(),
        )

        try:
            ready, _, _ = select.select([child.stdout], [], [], 15)
            self.assertTrue(ready, "Child did not claim resource")
            self.assertEqual(child.stdout.readline().strip(), "CLAIMED")

            child.kill()
            child.wait(timeout=10)

            recovered = JobManager(self.job_dir)
            state = recovered.recover()

            self.assertEqual(state["status"], "interrupted")
            self.assertEqual(
                state["resources"]["shared:testMesh"]["status"],
                "pending",
            )

            with worker_lease(self.job_dir):
                recovered.start()

                self.assertTrue(
                    recovered.claim_resource("shared:testMesh")
                )

                with recovered.store.atomic_output(
                    "resources/testMesh.obj"
                ) as output:
                    output.write_text(
                        "valid test OBJ\n",
                        encoding="utf-8",
                    )

                recovered.store.commit_resource(
                    "shared:testMesh",
                    "resources/testMesh.obj",
                )
                recovered.complete()

            self.assertEqual(
                recovered.status()["status"],
                "completed",
            )
            self.assertTrue(
                recovered.store.resource_is_complete("shared:testMesh")
            )

        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=10)

            if child.stdout:
                child.stdout.close()
            if child.stderr:
                child.stderr.close()

    def test_crash_after_output_rename_before_manifest_commit(self):
        self._kill_child_at_phase(
            "after_rename",
            "OUTPUT_RENAMED",
        )

        resource_id = "shared:testMesh"
        output_path = self.job_dir / "resources/testMesh.obj"

        # The final file exists, but the manifest has not committed it.
        self.assertTrue(output_path.is_file())
        self.assertIn("v 0 0 0", output_path.read_text(encoding="utf-8"))

        state = self.manager.status()
        self.assertEqual(state["status"], "running")
        self.assertEqual(
            state["resources"][resource_id]["status"],
            "processing",
        )
        self.assertFalse(
            self.manager.store.resource_is_complete(resource_id)
        )

        # Recovery must not mistake the uncommitted output for completed work.
        recovered = self.manager.recover()

        self.assertEqual(recovered["status"], "interrupted")
        self.assertEqual(
            recovered["resources"][resource_id]["status"],
            "pending",
        )
        self.assertFalse(
            self.manager.store.resource_is_complete(resource_id)
        )

        # A new worker regenerates and commits the resource.
        with worker_lease(self.job_dir):
            self.manager.start()

            self.assertTrue(
                self.manager.claim_resource(resource_id)
            )

            with self.manager.store.atomic_output(
                "resources/testMesh.obj",
                allow_identical=True,
            ) as output:
                output.write_text(
                    'v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n',
                    encoding="utf-8",
                )

            self.manager.store.commit_resource(
                resource_id,
                "resources/testMesh.obj",
            )
            self.manager.complete()

        self.assertEqual(
            output_path.read_text(encoding="utf-8"),
            'v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n',
        )
        self.assertTrue(
            self.manager.store.resource_is_complete(resource_id)
        )
        self.assertEqual(
            self.manager.status()["status"],
            "completed",
        )

    def test_crash_after_manifest_commit_before_progress_notification(self):
        self._kill_child_at_phase(
            "after_manifest",
            "MANIFEST_COMMITTED",
        )

        resource_id = "shared:testMesh"

        # The manifest and output were committed before the process died.
        state = self.manager.status()
        self.assertEqual(state["status"], "running")
        self.assertEqual(
            state["resources"][resource_id]["status"],
            "complete",
        )
        self.assertTrue(
            self.manager.store.resource_is_complete(resource_id)
        )

        output_path = self.job_dir / "resources/testMesh.obj"
        original_content = output_path.read_text(encoding="utf-8")

        # Recovery must retain the verified completion.
        recovered = self.manager.recover()

        self.assertEqual(recovered["status"], "interrupted")
        self.assertEqual(
            recovered["resources"][resource_id]["status"],
            "complete",
        )
        self.assertTrue(
            self.manager.store.resource_is_complete(resource_id)
        )

        # A new worker must skip this resource rather than regenerate it.
        with worker_lease(self.job_dir):
            self.manager.start()

            self.assertFalse(
                self.manager.claim_resource(resource_id)
            )

            self.manager.complete()

        self.assertEqual(
            output_path.read_text(encoding="utf-8"),
            original_content,
        )
        self.assertEqual(
            self.manager.status()["status"],
            "completed",
        )


if __name__ == "__main__":
    unittest.main()
