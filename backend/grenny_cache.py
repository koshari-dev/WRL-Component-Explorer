#!/usr/bin/env python3
"""Read-only browser and safe staging access for the Grenny Workbench cache."""

import argparse
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path
from urllib.parse import quote

MANIFEST = None
STORE = None


def configure_library(manifest_path, store_path):
    global MANIFEST, STORE

    manifest = Path(manifest_path).expanduser().resolve()
    store = Path(store_path).expanduser().resolve()

    if not manifest.is_file():
        raise RuntimeError(f"Grenny manifest database not found: {manifest}")
    if not store.is_dir():
        raise RuntimeError(f"Grenny blob store directory not found: {store}")

    MANIFEST = manifest
    STORE = store

    return {
        "manifest": str(MANIFEST),
        "store": str(STORE),
    }


def configure_library_root(library_root):
    root = Path(library_root).expanduser().resolve()
    if not root.is_dir():
        raise RuntimeError(f"Grenny library directory not found: {root}")

    wbfiles = root / "wbfiles"
    wbcache = root / "wbcache"
    if not wbfiles.is_dir() or not wbcache.is_dir():
        raise RuntimeError(
            f"Invalid Grenny library root: {root}. "
            "Expected both wbfiles and wbcache directories."
        )

    manifest = wbfiles / "state" / "manifest.db"
    store = wbcache / "data" / "store"
    return configure_library(manifest, store)


def output(data):
    print(json.dumps(data, ensure_ascii=False))


def connect():
    if not MANIFEST.is_file():
        raise RuntimeError(f"Grenny manifest not found: {MANIFEST}")
    uri = f"file:{quote(str(MANIFEST), safe='/')}?mode=ro"
    db = sqlite3.connect(uri, uri=True)
    db.row_factory = sqlite3.Row
    return db


def base_query():
    return """
        SELECT f.folder, n.name, n.last_modified, n.sha256, n.bytes
        FROM files AS f
        JOIN names AS n
          ON n.folder = f.folder
         AND n.name = f.name
         AND n.last_modified = f.last_modified
        WHERE lower(n.name) GLOB '*.wr[lz]'
          AND f.status = 'done'
          AND f.present = 1
          AND f.refetch = 0
          AND n.batched = 1
    """


def valid_blob(row):
    digest = row["sha256"]
    if not digest or not re.fullmatch(r"[0-9a-f]{64}", digest):
        return False
    blob = STORE / digest[:2] / digest
    try:
        return blob.is_file() and blob.stat().st_size == row["bytes"]
    except OSError:
        return False


def publications():
    with connect() as db:
        rows = db.execute(
            "SELECT DISTINCT folder FROM (" + base_query() + ") ORDER BY folder"
        ).fetchall()
    return [row["folder"] for row in rows]


def list_files(folder=None, search=None, limit=100, offset=0):
    sql = base_query()
    params = []

    if folder:
        sql += " AND f.folder = ?"
        params.append(folder)

    if search:
        sql += " AND (lower(f.folder) LIKE ? OR lower(n.name) LIKE ?)"
        term = "%" + search.lower() + "%"
        params.extend([term, term])

    sql += " ORDER BY f.folder, n.name, n.last_modified DESC LIMIT ? OFFSET ?"
    params.extend([limit, offset])

    with connect() as db:
        rows = db.execute(sql, params).fetchall()

    return [
        {
            "folder": row["folder"],
            "name": row["name"],
            "last_modified": row["last_modified"],
            "bytes": row["bytes"],
        }
        for row in rows
        if valid_blob(row)
    ]


def safe_component(value):
    value = re.sub(r"[^A-Za-z0-9._-]+", "_", value).strip("._")
    if not value or value in {".", ".."}:
        raise RuntimeError("Unsafe destination path component")
    return value


def stage_file(folder, name, last_modified, destination_root):
    if Path(name).name != name or name in {"", ".", ".."}:
        raise RuntimeError("Invalid source filename")

    with connect() as db:
        row = db.execute(
            base_query()
            + """
              AND f.folder = ?
              AND n.name = ?
              AND n.last_modified = ?
            """,
            (folder, name, last_modified),
        ).fetchone()

    if row is None or not valid_blob(row):
        raise RuntimeError("The selected cache file is unavailable or incomplete")

    digest = row["sha256"]
    source = STORE / digest[:2] / digest

    root = Path(destination_root).expanduser().resolve()
    import_root = root / "Grenny Imports"
    publication_dir = import_root / safe_component(folder)
    stem_dir = publication_dir / (
        safe_component(Path(name).stem) + "__" + digest[:8]
    )
    stem_dir.mkdir(parents=True, exist_ok=True)

    target = stem_dir / name
    if not target.resolve().is_relative_to(import_root.resolve()):
        raise RuntimeError("Destination path escapes the Grenny Imports folder")

    if target.is_file() and target.stat().st_size == row["bytes"]:
        return {
            "path": str(target),
            "folder": folder,
            "name": name,
            "bytes": row["bytes"],
            "already_staged": True,
        }

    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb", dir=stem_dir, prefix=".staging-", delete=False
        ) as temp:
            temporary = Path(temp.name)
            with source.open("rb") as src:
                shutil.copyfileobj(src, temp)

        if temporary.stat().st_size != row["bytes"]:
            raise RuntimeError("Staged file size does not match the manifest")

        os.replace(temporary, target)
    finally:
        if temporary and temporary.exists():
            temporary.unlink()

    return {
        "path": str(target),
        "folder": folder,
        "name": name,
        "bytes": row["bytes"],
        "already_staged": False,
    }


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="action", required=True)

    publications_parser = sub.add_parser("publications")
    publications_parser.add_argument("--library-root", required=True)

    files = sub.add_parser("files")
    files.add_argument("--library-root", required=True)
    files.add_argument("--folder")
    files.add_argument("--search")
    files.add_argument("--limit", type=int, default=100)
    files.add_argument("--offset", type=int, default=0)

    stage = sub.add_parser("stage")
    stage.add_argument("--library-root", required=True)
    stage.add_argument("--folder", required=True)
    stage.add_argument("--name", required=True)
    stage.add_argument("--last-modified", required=True)
    stage.add_argument("--destination-root", required=True)

    args = parser.parse_args()
    configure_library_root(args.library_root)

    if args.action == "publications":
        output({"ok": True, "publications": publications()})
    elif args.action == "files":
        if not 1 <= args.limit <= 200 or args.offset < 0:
            raise RuntimeError("Limit must be 1–200 and offset cannot be negative")
        results = list_files(args.folder, args.search, args.limit, args.offset)
        output({"ok": True, "files": results, "count": len(results)})
    elif args.action == "stage":
        output({
            "ok": True,
            "staged": stage_file(
                args.folder, args.name, args.last_modified,
                args.destination_root
            ),
        })


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        output({"ok": False, "error": str(exc)})
        sys.exit(1)
