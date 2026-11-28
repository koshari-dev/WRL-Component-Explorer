"""Verified random-access reader for indexed WRL source blocks."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path


class IndexedSourceReader:
    """Read indexed byte ranges from a fingerprint-verified source file."""

    def __init__(self, source: Path, index: dict):
        self.source = Path(source).resolve()
        self.index = index
        self.stream = None
        self._stat_signature = None

        source_info = index.get("source", {})
        indexed_path = source_info.get("path")

        if indexed_path and Path(indexed_path).resolve() != self.source:
            raise ValueError("Index refers to a different source path")

        self.stream = self.source.open("rb")

        try:
            stat = os.fstat(self.stream.fileno())
            self._stat_signature = (
                stat.st_dev,
                stat.st_ino,
                stat.st_size,
                stat.st_mtime_ns,
            )

            if stat.st_size != source_info.get("size"):
                raise ValueError("Source size does not match index")

            digest = hashlib.sha256()

            while chunk := self.stream.read(8 * 1024 * 1024):
                digest.update(chunk)

            if digest.hexdigest() != source_info.get("sha256"):
                raise ValueError("Source SHA-256 does not match index")

            self.stream.seek(0)

        except BaseException:
            self.close()
            raise

    def _check_source_unchanged(self):
        stat = os.fstat(self.stream.fileno())
        current = (
            stat.st_dev,
            stat.st_ino,
            stat.st_size,
            stat.st_mtime_ns,
        )

        if current != self._stat_signature:
            raise ValueError("Source file changed after reader verification")

    def read_bytes(self, entry: dict) -> bytes:
        if self.stream is None or self.stream.closed:
            raise ValueError("Source reader is closed")

        self._check_source_unchanged()

        offset = entry.get("offset")
        length = entry.get("length")

        if (
            not isinstance(offset, int)
            or isinstance(offset, bool)
            or not isinstance(length, int)
            or isinstance(length, bool)
            or offset < 0
            or length <= 0
        ):
            raise ValueError("Invalid indexed byte range")

        source_size = self.index["source"]["size"]

        if offset + length > source_size:
            raise ValueError("Indexed byte range exceeds source size")

        self.stream.seek(offset)
        data = self.stream.read(length)

        if len(data) != length:
            raise ValueError(
                f"Short read: expected {length} bytes, received {len(data)}"
            )

        self._check_source_unchanged()
        return data

    def read_text(self, entry: dict) -> str:
        return self.read_bytes(entry).decode("utf-8", errors="replace")

    def close(self):
        if self.stream is not None and not self.stream.closed:
            self.stream.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()
        return False
