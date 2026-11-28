"""Durable, crash-safe job and geometry checkpoint storage."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator


SCHEMA_VERSION = 1


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: Path, chunk_size: int = 8 * 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def fingerprint_file(path: Path) -> dict:
    path = path.resolve()
    stat = path.stat()
    return {
        "path": str(path),
        "size": stat.st_size,
        "sha256": sha256_file(path),
    }


def atomic_write_json(path: Path, data: dict) -> None:
    """Write JSON through a temporary file, fsync, then atomic replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=path.parent,
    )
    temporary = Path(temporary_name)

    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(data, stream, indent=2, ensure_ascii=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())

        os.replace(temporary, path)

        directory_fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


class JobStore:
    """Thread/process-safe persistent state for one processing job."""

    def __init__(self, job_dir: Path):
        self.job_dir = Path(job_dir).resolve()
        self.manifest_path = self.job_dir / "job.json"
        self.lock_path = self.job_dir / ".job.lock"

    @classmethod
    def create(
        cls,
        job_dir: Path,
        source: Path,
        config: dict | None = None,
    ) -> "JobStore":
        job_dir = Path(job_dir).resolve()
        source = Path(source).resolve()

        if not source.is_file():
            raise FileNotFoundError(source)
        if job_dir.exists():
            raise FileExistsError(
                f"Refusing to reuse existing job directory: {job_dir}"
            )

        job_dir.mkdir(parents=True)
        (job_dir / "resources").mkdir()
        (job_dir / "temporary").mkdir()

        source_info = fingerprint_file(source)
        config = config or {}
        config_bytes = json.dumps(
            config, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")

        manifest = {
            "schema_version": SCHEMA_VERSION,
            "job_id": job_dir.name,
            "created_at": utc_now(),
            "updated_at": utc_now(),
            "status": "created",
            "source": source_info,
            "config": config,
            "config_sha256": hashlib.sha256(config_bytes).hexdigest(),
            "stages": {},
            "resources": {},
            "errors": [],
        }

        store = cls(job_dir)
        atomic_write_json(store.manifest_path, manifest)
        return store

    @classmethod
    def initialize_existing(
        cls,
        job_dir: Path,
        source: Path,
        config: dict | None = None,
    ) -> "JobStore":
        """Initialise checkpoint metadata without replacing an existing workspace."""
        job_dir = Path(job_dir).resolve()
        source = Path(source).resolve()

        if not job_dir.is_dir():
            raise FileNotFoundError(
                f"Existing workspace directory not found: {job_dir}"
            )

        if not source.is_file():
            raise FileNotFoundError(source)

        store = cls(job_dir)

        # Serialise initialisation and never replace an existing checkpoint.
        with store._locked():
            if store.manifest_path.exists():
                raise FileExistsError(
                    f"Refusing to replace existing job manifest: "
                    f"{store.manifest_path}"
                )

            source_info = fingerprint_file(source)
            config = config or {}
            config_bytes = json.dumps(
                config, sort_keys=True, separators=(",", ":")
            ).encode("utf-8")

            manifest = {
                "schema_version": SCHEMA_VERSION,
                "job_id": job_dir.name,
                "created_at": utc_now(),
                "updated_at": utc_now(),
                "status": "created",
                "source": source_info,
                "config": config,
                "config_sha256": hashlib.sha256(config_bytes).hexdigest(),
                "stages": {},
                "resources": {},
                "errors": [],
            }

            atomic_write_json(store.manifest_path, manifest)

        return store

    def _read_unlocked(self) -> dict:
        with self.manifest_path.open("r", encoding="utf-8") as stream:
            data = json.load(stream)

        if data.get("schema_version") != SCHEMA_VERSION:
            raise ValueError("Unsupported job manifest schema version")
        return data

    @contextmanager
    def _locked(self) -> Iterator[None]:
        self.job_dir.mkdir(parents=True, exist_ok=True)
        with self.lock_path.open("a+") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)

    def read(self) -> dict:
        with self._locked():
            return self._read_unlocked()

    def update(self, callback) -> dict:
        with self._locked():
            data = self._read_unlocked()
            callback(data)
            data["updated_at"] = utc_now()
            atomic_write_json(self.manifest_path, data)
            return data

    def set_status(self, status: str) -> dict:
        allowed = {
            "created", "running", "interrupted",
            "completed", "failed",
        }
        if status not in allowed:
            raise ValueError(f"Invalid job status: {status}")

        return self.update(lambda data: data.update({"status": status}))

    def set_stage(self, stage: str, status: str, **details) -> dict:
        if status not in {"pending", "running", "completed", "failed"}:
            raise ValueError(f"Invalid stage status: {status}")

        def change(data):
            data["stages"][stage] = {
                "status": status,
                "updated_at": utc_now(),
                **details,
            }

        return self.update(change)

    def set_resource_status(
        self,
        resource_id: str,
        status: str,
        **details,
    ) -> dict:
        if status not in {
            "pending", "processing", "complete", "failed"
        }:
            raise ValueError(f"Invalid resource status: {status}")

        def change(data):
            previous = data["resources"].get(resource_id, {})
            data["resources"][resource_id] = {
                **previous,
                "status": status,
                "updated_at": utc_now(),
                **details,
            }

        return self.update(change)

    def resource_is_complete(self, resource_id: str) -> bool:
        data = self.read()
        resource = data["resources"].get(resource_id)

        if not resource or resource.get("status") != "complete":
            return False

        relative_path = resource.get("path")
        expected_hash = resource.get("sha256")
        expected_size = resource.get("size")

        if not relative_path or not expected_hash or not expected_size:
            return False

        path = (self.job_dir / relative_path).resolve()
        if not path.is_relative_to(self.job_dir):
            return False
        if not path.is_file() or path.stat().st_size != expected_size:
            return False

        return sha256_file(path) == expected_hash

    def resource_output_replacement_allowed(
        self,
        resource_id: str,
        relative_path: str,
    ) -> bool:
        """Authorise replacement only for this resource's corrupt completed output."""
        data = self.read()
        record = data["resources"].get(resource_id) or {}

        if record.get("status") != "complete":
            return False

        expected_hash = record.get("sha256")
        expected_size = record.get("size")
        recorded_name = record.get("path")

        if not isinstance(expected_hash, str) or not expected_hash:
            return False
        if not isinstance(expected_size, int) or isinstance(expected_size, bool):
            return False
        if not isinstance(recorded_name, str) or not recorded_name:
            return False

        destination = (self.job_dir / relative_path).resolve()
        recorded_path = (self.job_dir / recorded_name).resolve()

        if not destination.is_relative_to(self.job_dir):
            return False
        if not recorded_path.is_relative_to(self.job_dir):
            return False
        if recorded_path != destination:
            return False
        if not destination.is_file():
            return False

        return not self.resource_is_complete(resource_id)

    @contextmanager
    def atomic_output(
        self,
        relative_path: str,
        *,
        allow_identical: bool = False,
        allow_replace: bool = False,
    ) -> Iterator[Path]:
        """Publish atomically without overwriting unverified existing files."""
        destination = (self.job_dir / relative_path).resolve()

        if not destination.is_relative_to(self.job_dir):
            raise ValueError("Output path escapes the job directory")

        destination.parent.mkdir(parents=True, exist_ok=True)

        fd, temporary_name = tempfile.mkstemp(
            prefix=f".{destination.name}.",
            suffix=".partial",
            dir=destination.parent,
        )
        os.close(fd)
        temporary = Path(temporary_name)

        try:
            yield temporary

            if not temporary.is_file() or temporary.stat().st_size == 0:
                raise ValueError("Refusing to commit an empty output")

            with temporary.open("rb") as stream:
                os.fsync(stream.fileno())

            temporary_size = temporary.stat().st_size
            temporary_hash = sha256_file(temporary)
            published = False

            if destination.exists() or destination.is_symlink():
                identical = (
                    allow_identical
                    and destination.is_file()
                    and destination.stat().st_size == temporary_size
                    and sha256_file(destination) == temporary_hash
                )

                if identical:
                    temporary.unlink()
                elif allow_replace:
                    os.replace(temporary, destination)
                    published = True
                else:
                    raise FileExistsError(
                        f"Refusing to overwrite existing output: {destination}"
                    )
            else:
                try:
                    # Atomic no-clobber publication: a racing file is not replaced.
                    os.link(temporary, destination)
                    temporary.unlink()
                    published = True
                except FileExistsError:
                    identical = (
                        allow_identical
                        and destination.is_file()
                        and destination.stat().st_size == temporary_size
                        and sha256_file(destination) == temporary_hash
                    )
                    if not identical:
                        raise
                    temporary.unlink()

            if published:
                directory_fd = os.open(destination.parent, os.O_RDONLY)
                try:
                    os.fsync(directory_fd)
                finally:
                    os.close(directory_fd)

        except BaseException:
            temporary.unlink(missing_ok=True)
            raise

    def commit_resource(
        self,
        resource_id: str,
        relative_path: str,
    ) -> dict:
        """Record completion only after the final output is verified."""
        path = (self.job_dir / relative_path).resolve()

        if not path.is_relative_to(self.job_dir):
            raise ValueError("Resource path escapes the job directory")
        if not path.is_file() or path.stat().st_size == 0:
            raise ValueError("Resource output is missing or empty")

        details = {
            "path": str(path.relative_to(self.job_dir)),
            "size": path.stat().st_size,
            "sha256": sha256_file(path),
        }

        self.set_resource_status(resource_id, "complete", **details)

        if not self.resource_is_complete(resource_id):
            raise IOError(f"Resource verification failed: {resource_id}")

        return details
