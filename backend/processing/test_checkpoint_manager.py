"""Small isolated tests; no workshop files are read or modified."""

import tempfile
import unittest
from pathlib import Path

from backend.processing.checkpoint_manager import JobStore


class CheckpointManagerTests(unittest.TestCase):
    def test_create_commit_and_resume(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source.wrl"
            source.write_text("# test source\n", encoding="utf-8")

            job = JobStore.create(
                root / "test-job",
                source,
                {"test": True},
            )

            job.set_status("running")
            job.set_resource_status("mesh-1", "processing")

            with job.atomic_output("resources/mesh-1.obj") as output:
                output.write_text(
                    "v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n",
                    encoding="utf-8",
                )

            job.commit_resource("mesh-1", "resources/mesh-1.obj")
            self.assertTrue(job.resource_is_complete("mesh-1"))

            # A newly opened store sees the same durable checkpoint.
            resumed = JobStore(root / "test-job")
            self.assertTrue(resumed.resource_is_complete("mesh-1"))

            # Corruption must invalidate a previously completed resource.
            (root / "test-job/resources/mesh-1.obj").write_text(
                "corrupt\n", encoding="utf-8"
            )
            self.assertFalse(resumed.resource_is_complete("mesh-1"))

    def test_refuses_existing_job_directory(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source.wrl"
            source.write_text("# test\n", encoding="utf-8")
            job_dir = root / "job"
            job_dir.mkdir()

            with self.assertRaises(FileExistsError):
                JobStore.create(job_dir, source)


    def test_initialize_existing_workspace_preserves_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source.wrl"
            source.write_text("# source\n", encoding="utf-8")

            workspace = root / "existing-workspace"
            geometry_dir = workspace / "exports" / "geometries"
            geometry_dir.mkdir(parents=True)

            existing_obj = geometry_dir / "existing.obj"
            existing_obj.write_text(
                "v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n",
                encoding="utf-8",
            )

            workspace_metadata = workspace / "workspace.json"
            workspace_metadata.write_text(
                '{"cacheVersion": 2}\n',
                encoding="utf-8",
            )

            original_obj = existing_obj.read_bytes()
            original_metadata = workspace_metadata.read_bytes()

            job = JobStore.initialize_existing(
                workspace,
                source,
                {"mode": "existing-workspace"},
            )

            state = job.read()

            self.assertEqual(state["status"], "created")
            self.assertEqual(state["resources"], {})
            self.assertEqual(state["source"]["path"], str(source.resolve()))
            self.assertEqual(existing_obj.read_bytes(), original_obj)
            self.assertEqual(
                workspace_metadata.read_bytes(),
                original_metadata,
            )
            self.assertTrue((workspace / "job.json").is_file())

            original_manifest = (workspace / "job.json").read_bytes()

            with self.assertRaises(FileExistsError):
                JobStore.initialize_existing(workspace, source)

            self.assertEqual(
                (workspace / "job.json").read_bytes(),
                original_manifest,
            )



    def test_atomic_output_refuses_to_overwrite_existing_file(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source.wrl"
            source.write_text("# source\\n", encoding="utf-8")
            job = JobStore.create(root / "job", source)

            destination = root / "job/resources/mesh.obj"
            destination.write_text("original file\\n", encoding="utf-8")

            with self.assertRaises(FileExistsError):
                with job.atomic_output("resources/mesh.obj") as output:
                    output.write_text("replacement file\\n", encoding="utf-8")

            self.assertEqual(
                destination.read_text(encoding="utf-8"),
                "original file\\n",
            )

    def test_atomic_output_accepts_identical_orphan(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source.wrl"
            source.write_text("# source\\n", encoding="utf-8")
            job = JobStore.create(root / "job", source)

            content = "v 0 0 0\\nv 1 0 0\\nv 0 1 0\\nf 1 2 3\\n"
            destination = root / "job/resources/mesh.obj"
            destination.write_text(content, encoding="utf-8")

            with job.atomic_output(
                "resources/mesh.obj",
                allow_identical=True,
            ) as output:
                output.write_text(content, encoding="utf-8")

            self.assertEqual(
                destination.read_text(encoding="utf-8"),
                content,
            )

    def test_corrupt_completed_output_can_be_authorised_and_repaired(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source.wrl"
            source.write_text("# source\\n", encoding="utf-8")
            job = JobStore.create(root / "job", source)

            relative_path = "resources/mesh.obj"
            original = "original valid OBJ\\n"
            repaired = "repaired valid OBJ\\n"

            job.set_resource_status("mesh-1", "processing")
            with job.atomic_output(relative_path) as output:
                output.write_text(original, encoding="utf-8")
            job.commit_resource("mesh-1", relative_path)

            destination = root / "job" / relative_path
            destination.write_text("corrupted OBJ\\n", encoding="utf-8")

            self.assertFalse(job.resource_is_complete("mesh-1"))
            self.assertTrue(
                job.resource_output_replacement_allowed(
                    "mesh-1",
                    relative_path,
                )
            )

            with job.atomic_output(
                relative_path,
                allow_replace=True,
            ) as output:
                output.write_text(repaired, encoding="utf-8")

            job.commit_resource("mesh-1", relative_path)

            self.assertEqual(
                destination.read_text(encoding="utf-8"),
                repaired,
            )
            self.assertTrue(job.resource_is_complete("mesh-1"))

    def test_replacement_authorisation_rejects_invalid_cases(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source.wrl"
            source.write_text("# source\\n", encoding="utf-8")
            job = JobStore.create(root / "job", source)

            relative_path = "resources/mesh.obj"
            job.set_resource_status("mesh-1", "processing")

            with job.atomic_output(relative_path) as output:
                output.write_text("valid OBJ\\n", encoding="utf-8")

            job.commit_resource("mesh-1", relative_path)

            destination = root / "job" / relative_path
            destination.write_text("corrupted OBJ\\n", encoding="utf-8")

            # A different destination is never authorised.
            self.assertFalse(
                job.resource_output_replacement_allowed(
                    "mesh-1",
                    "resources/other.obj",
                )
            )

            # A resource not recorded as complete is never authorised.
            job.set_resource_status("mesh-1", "processing")
            self.assertFalse(
                job.resource_output_replacement_allowed(
                    "mesh-1",
                    relative_path,
                )
            )

            # Restore completed status, then verify a missing file is not
            # treated as a replacement case.
            job.set_resource_status(
                "mesh-1",
                "complete",
                path=relative_path,
                size=len(b"valid OBJ\\n"),
                sha256=__import__("hashlib").sha256(
                    b"valid OBJ\\n"
                ).hexdigest(),
            )
            destination.unlink()

            self.assertFalse(
                job.resource_output_replacement_allowed(
                    "mesh-1",
                    relative_path,
                )
            )


if __name__ == "__main__":
    unittest.main()
