"""Resumable HoseSplineFlow2 resource exporter."""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.processing.checkpoint_manager import fingerprint_file, sha256_file
from backend.processing.geometry_worker import run_geometry_job
from backend.processing.job_manager import JobManager


CONFIG = {
    "resource_kinds": ["hose"],
    "export_format": "hose-spline-flow2-v1",
    "exporter_version": 1,
}


def safe_hose_filename(hose_id: str) -> str:
    if not hose_id or "/" in hose_id or "\\" in hose_id:
        raise ValueError(f"Unsafe hose ID: {hose_id!r}")
    return f"hose_{quote(hose_id, safe='._-')}.json"


def unique_hose_ids(inventory: list[dict]) -> list[str]:
    """Return unique inline HoseSplineFlow2 ObjectVM IDs in inventory order."""
    hose_ids = []
    seen = set()

    for component in inventory:
        if component.get("geometry_node_type") != "HoseSplineFlow2":
            continue

        hose_id = component.get("def")
        if not hose_id:
            raise ValueError(
                "HoseSplineFlow2 component has no enclosing ObjectVM DEF"
            )

        if hose_id not in seen:
            seen.add(hose_id)
            hose_ids.append(hose_id)

    return hose_ids


def publish_verified(source: Path, destination: Path) -> None:
    """Publish a verified file without replacing different existing content."""
    destination.parent.mkdir(parents=True, exist_ok=True)

    fd, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.",
        suffix=".partial",
        dir=destination.parent,
    )
    temporary = Path(temporary_name)

    try:
        with os.fdopen(fd, "wb") as target, source.open("rb") as original:
            shutil.copyfileobj(original, target)
            target.flush()
            os.fsync(target.fileno())

        source_hash = sha256_file(temporary)
        source_size = temporary.stat().st_size

        if source_size == 0:
            raise ValueError(f"Refusing to publish empty hose resource: {source}")

        if destination.exists() or destination.is_symlink():
            if (
                destination.is_file()
                and not destination.is_symlink()
                and destination.stat().st_size == source_size
                and sha256_file(destination) == source_hash
            ):
                temporary.unlink()
                return

            raise FileExistsError(
                f"Refusing to overwrite different hose resource: {destination}"
            )

        try:
            os.link(temporary, destination)
            temporary.unlink()
        except FileExistsError:
            if (
                destination.is_file()
                and not destination.is_symlink()
                and destination.stat().st_size == source_size
                and sha256_file(destination) == source_hash
            ):
                temporary.unlink()
                return
            raise

        directory_fd = os.open(destination.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)

    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def main() -> int:
    if len(sys.argv) != 6:
        print(
            "Usage: export_hose_resources.py "
            "<static-wrl> <inventory.json> <catalogue.json> "
            "<job-dir> <output-dir>",
            file=sys.stderr,
        )
        return 2

    source = Path(sys.argv[1]).resolve()
    inventory_path = Path(sys.argv[2]).resolve()
    catalogue_path = Path(sys.argv[3]).resolve()
    job_dir = Path(sys.argv[4]).resolve()
    output_dir = Path(sys.argv[5]).resolve()

    for path in (source, inventory_path, catalogue_path):
        if not path.is_file():
            raise FileNotFoundError(path)

    inventory = json.loads(inventory_path.read_text(encoding="utf-8"))

    hose_ids = unique_hose_ids(inventory)

    config = {
        **CONFIG,
        "inventory": fingerprint_file(inventory_path),
        "catalogue": fingerprint_file(catalogue_path),
    }

    job_dir.mkdir(parents=True, exist_ok=True)

    manifest_path = job_dir / "job.json"

    if manifest_path.exists():
        manager = JobManager(job_dir)
        state = manager.status()

        if state.get("source") != fingerprint_file(source):
            raise ValueError(
                "Existing hose checkpoint belongs to a different source WRL"
            )

        if state.get("config") != config:
            raise ValueError(
                "Existing hose checkpoint has different inventory, catalogue "
                "or exporter configuration; refusing unsafe resume"
            )
    else:
        manager = JobManager.initialize_existing(
            job_dir,
            source,
            config,
        )

    def report_progress(item: dict) -> None:
        try:
            print(
                "PROGRESS:" + json.dumps({
                    "kind": "hose",
                    "label": item["resource_id"],
                    "completed": item["completed"],
                    "total": item["total"],
                }),
                flush=True,
            )
        except BrokenPipeError:
            # Avoid another broken stdout flush during interpreter shutdown.
            sys.stdout = open(os.devnull, "w")

    result = run_geometry_job(
        manager,
        source,
        inventory_path,
        catalogue_path,
        progress_callback=report_progress,
        resource_kinds=("hose",),
    )

    if result["status"] != "completed":
        raise RuntimeError(f"Hose export did not complete: {result}")

    output_dir.mkdir(parents=True, exist_ok=True)

    published = 0

    for hose_id in hose_ids:
        resource_id = f"hose:{hose_id}"
        filename = safe_hose_filename(hose_id)
        relative_path = f"resources/{filename}"
        checkpoint_file = job_dir / relative_path

        if not manager.store.resource_is_complete(resource_id):
            raise RuntimeError(
                f"Hose checkpoint resource is not verified: {resource_id}"
            )

        data = json.loads(checkpoint_file.read_text(encoding="utf-8"))

        is_placeholder = (
            data.get("status") == "placeholder"
            and data.get("reason") == "hose geometry export deferred"
        )
        has_geometry = (
            isinstance(data.get("sampled_spine"), list)
            and bool(data["sampled_spine"])
        )

        if (
            data.get("format") != "hose-spline-flow2-v1"
            or data.get("component_id") != hose_id
            or not (is_placeholder or has_geometry)
        ):
            raise ValueError(f"Invalid hose JSON resource: {checkpoint_file}")

        publish_verified(
            checkpoint_file,
            output_dir / filename,
        )
        published += 1

    print("Hose export complete")
    print("Hose resources:", len(hose_ids))
    print("Completed:", result["completed"])
    print("Skipped:", result["skipped"])
    print("Published:", published)
    print("Output:", output_dir)

    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(1)
