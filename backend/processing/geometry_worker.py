"""Checkpointed geometry export adapter.

Uses the existing geometry extraction functions without modifying
the legacy exporters.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import quote

from backend.export_inline_geometries import (
    matching_brace,
    extract_mesh,
)
from backend.export_shared_geometries import export_geometry
from backend.processing.job_manager import JobManager, worker_lease
from backend.processing.source_indexer import (
    build_index,
    load_index,
    write_index,
)
from backend.processing.source_reader import IndexedSourceReader


def _write_obj(output: Path, label: str, vertices: list, faces: list):
    with output.open("w", encoding="utf-8") as stream:
        stream.write(f"# Geometry: {label}\n")

        for vertex in vertices:
            stream.write(
                "v {:.9g} {:.9g} {:.9g}\n".format(*vertex)
            )

        for face in faces:
            stream.write("f " + " ".join(map(str, face)) + "\n")


def _extract_inline(source_text: str, component_id: str):
    marker = re.compile(
        r"\bDEF\s+" + re.escape(component_id) + r"\s+ObjectVM\b"
    )
    match = marker.search(source_text)

    if not match:
        raise ValueError(f"ObjectVM not found: {component_id}")

    opening = source_text.find("{", match.end())
    if opening < 0:
        raise ValueError(f"Missing ObjectVM block: {component_id}")

    end = matching_brace(source_text, opening)
    return extract_mesh(source_text[opening:end])


def _safe_shared_filename(geometry_id: str) -> str:
    if (
        not geometry_id
        or geometry_id in {".", ".."}
        or "/" in geometry_id
        or "\\" in geometry_id
    ):
        raise ValueError(f"Unsafe geometry ID: {geometry_id!r}")

    return f"{geometry_id}.obj"


def _safe_inline_filename(component_id: str) -> str:
    if not component_id or "/" in component_id or "\\" in component_id:
        raise ValueError(f"Unsafe component ID: {component_id!r}")

    return f"inline_{quote(component_id, safe='._-')}.obj"


def run_geometry_job(
    manager: JobManager,
    source: Path,
    inventory_path: Path,
    catalogue_path: Path,
    progress_callback=None,
) -> dict:
    """Export indexed geometry blocks with resumable checkpoints."""

    source = Path(source).resolve()
    inventory_path = Path(inventory_path).resolve()
    catalogue_path = Path(catalogue_path).resolve()

    if not source.is_file():
        raise FileNotFoundError(source)

    completed = 0
    skipped = 0
    failed = 0

    # The lease covers source validation, resource planning and all exports.
    with worker_lease(manager.job_dir):
        manager.start()

        try:
            job_state = manager.status()
            expected_hash = job_state["source"]["sha256"]

            # Reuse a verified byte index, rebuilding it when stale or invalid.
            index_cache = manager.job_dir / "source-index.json"

            try:
                source_index = load_index(source, index_cache)
            except (OSError, ValueError):
                source_index = build_index(source)

                if source_index["source"]["sha256"] != expected_hash:
                    raise ValueError(
                        "Source WRL does not match the fingerprint "
                        "recorded for this job"
                    )

                write_index(source_index, index_cache)

            if source_index["source"]["sha256"] != expected_hash:
                raise ValueError(
                    "Source WRL does not match the fingerprint "
                    "recorded for this job"
                )

            inventory = json.loads(
                inventory_path.read_text(encoding="utf-8")
            )
            catalogue = json.loads(
                catalogue_path.read_text(encoding="utf-8")
            )

            inline_components = [
                component for component in inventory
                if component.get("geometry_type") == "INLINE"
            ]

            shared_geometries = catalogue["geometries"]

            resource_plan = {}

            for component in inline_components:
                component_id = component["def"]
                resource_id = f"inline:{component_id}"
                resource_plan[resource_id] = (
                    _safe_inline_filename(component_id),
                    "inline",
                    component_id,
                )

            for geometry_id in shared_geometries:
                resource_id = f"shared:{geometry_id}"
                resource_plan[resource_id] = (
                    _safe_shared_filename(geometry_id),
                    "shared",
                    geometry_id,
                )

            # Build a direct lookup for indexed source blocks.
            indexed_entries = {
                (entry["kind"], entry["id"]): entry
                for entry in source_index["entries"]
            }

            for resource_id, (_, kind, label) in resource_plan.items():
                if (kind, label) not in indexed_entries:
                    raise ValueError(
                        f"Indexed source block missing for {resource_id}"
                    )

            # Resource planning is protected by the worker lease.
            manager.plan_resources(list(resource_plan))

            total = len(resource_plan)

            # The reader independently verifies the complete source hash.
            with IndexedSourceReader(source, source_index) as reader:
                for resource_id, (filename, kind, label) in resource_plan.items():
                    if manager.store.resource_is_complete(resource_id):
                        skipped += 1
                        completed += 1
                        continue

                    relative_path = f"resources/{filename}"

                    # Check replacement authority before claim_resource changes
                    # a previously complete resource to processing.
                    allow_replace = (
                        manager.store.resource_output_replacement_allowed(
                            resource_id,
                            relative_path,
                        )
                    )

                    if not manager.claim_resource(resource_id):
                        skipped += 1
                        completed += 1
                        continue

                    entry = indexed_entries[(kind, label)]

                    try:
                        # Read only this component's indexed byte range.
                        source_text = reader.read_text(entry)

                        with manager.store.atomic_output(
                            relative_path,
                            allow_identical=True,
                            allow_replace=allow_replace,
                        ) as temporary_output:

                            if kind == "inline":
                                vertices, faces = _extract_inline(
                                    source_text,
                                    label,
                                )
                                _write_obj(
                                    temporary_output,
                                    label,
                                    vertices,
                                    faces,
                                )

                            else:
                                export_geometry(
                                    source_text,
                                    label,
                                    temporary_output,
                                )

                        details = manager.store.commit_resource(
                            resource_id,
                            relative_path,
                        )

                        completed += 1

                        if progress_callback:
                            progress_callback({
                                "resource_id": resource_id,
                                "status": "complete",
                                "completed": completed,
                                "total": total,
                                "size": details["size"],
                            })

                    except Exception as error:
                        failed += 1
                        manager.store.set_resource_status(
                            resource_id,
                            "failed",
                            error=str(error),
                        )
                        raise

            manager.complete()

        except KeyboardInterrupt:
            manager.interrupt()
            raise

        except Exception as error:
            manager.fail(str(error))
            raise

    return {
        "status": "completed",
        "total": len(resource_plan),
        "completed": completed,
        "skipped": skipped,
        "failed": failed,
    }
