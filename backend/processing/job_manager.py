"""Job lifecycle, exclusive worker ownership, and recovery."""

from __future__ import annotations

from contextlib import ExitStack, contextmanager
from pathlib import Path

from .checkpoint_manager import JobStore, utc_now
from .file_lock import exclusive_file_lock


class JobAlreadyRunning(RuntimeError):
    """Raised when another worker owns the job."""


@contextmanager
def worker_lease(job_dir: Path):
    """Hold an exclusive lock for the entire worker lifetime."""
    job_dir = Path(job_dir).resolve()
    job_dir.mkdir(parents=True, exist_ok=True)

    lock_path = job_dir / ".worker.lock"

    with lock_path.open("a+") as lock:
        with ExitStack() as stack:
            try:
                stack.enter_context(
                    exclusive_file_lock(lock, blocking=False)
                )
            except BlockingIOError as error:
                raise JobAlreadyRunning(
                    f"Another worker already owns job: {job_dir}"
                ) from error

            yield


class JobManager:
    """Manage the durable lifecycle of one processing job."""

    def __init__(self, job_dir: Path):
        self.job_dir = Path(job_dir).resolve()
        self.store = JobStore(self.job_dir)

    @classmethod
    def create(
        cls,
        job_dir: Path,
        source: Path,
        config: dict | None = None,
    ) -> "JobManager":
        JobStore.create(job_dir, source, config)
        return cls(job_dir)

    @classmethod
    def initialize_existing(
        cls,
        job_dir: Path,
        source: Path,
        config: dict | None = None,
    ) -> "JobManager":
        """Attach checkpoint management to an existing workspace."""
        JobStore.initialize_existing(job_dir, source, config)
        return cls(job_dir)

    def status(self) -> dict:
        return self.store.read()

    def recover(self) -> dict:
        """Return interrupted resource claims to pending."""
        def repair(data):
            for resource in data.get("resources", {}).values():
                if resource.get("status") == "processing":
                    resource["status"] = "pending"
                    resource["recovered_at"] = utc_now()

            if data.get("status") == "running":
                data["status"] = "interrupted"

        return self.store.update(repair)

    def plan_resources(self, resource_ids: list[str]) -> dict:
        """Register planned resources without resetting valid work."""
        if len(resource_ids) != len(set(resource_ids)):
            raise ValueError("Resource IDs must be unique")

        def register(data):
            for resource_id in resource_ids:
                data["resources"].setdefault(
                    resource_id,
                    {
                        "status": "pending",
                        "created_at": utc_now(),
                    },
                )

        return self.store.update(register)

    def pending_resources(self) -> list[str]:
        data = self.store.read()
        pending = []

        for resource_id, resource in data.get("resources", {}).items():
            if self.store.resource_is_complete(resource_id):
                continue

            pending.append(resource_id)

        return pending

    def claim_resource(self, resource_id: str) -> bool:
        """Claim one resource unless it is already verified complete."""
        if self.store.resource_is_complete(resource_id):
            return False

        claimed = False

        def claim(data):
            nonlocal claimed

            resource = data["resources"].get(resource_id)
            if resource is None:
                raise KeyError(f"Unknown resource: {resource_id}")

            if resource.get("status") == "processing":
                return

            resource["status"] = "processing"
            resource["started_at"] = utc_now()
            claimed = True

        self.store.update(claim)
        return claimed

    def start(self) -> dict:
        self.recover()
        return self.store.set_status("running")

    def complete(self) -> dict:
        pending = self.pending_resources()
        if pending:
            raise RuntimeError(
                f"Cannot complete job; {len(pending)} resources remain"
            )

        return self.store.set_status("completed")

    def interrupt(self) -> dict:
        return self.store.set_status("interrupted")

    def fail(self, message: str) -> dict:
        def record(data):
            data["status"] = "failed"
            data["errors"].append({
                "time": utc_now(),
                "message": str(message),
            })

        return self.store.update(record)
