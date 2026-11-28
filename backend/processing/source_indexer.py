"""Bounded-memory byte indexer for WRL geometry blocks."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from collections import deque
from pathlib import Path


# Preserve complete WRL identifiers, including punctuation and digits.
TOKEN_RE = re.compile(rb'[#{}"\\]|[^\s#{}"\\]+')


def file_fingerprint(path: Path) -> dict:
    digest = hashlib.sha256()
    size = 0

    with path.open("rb") as stream:
        while chunk := stream.read(8 * 1024 * 1024):
            digest.update(chunk)
            size += len(chunk)

    return {"size": size, "sha256": digest.hexdigest()}



READ_CHUNK_SIZE = 1024 * 1024
MAX_TOKEN_BYTES = 1024 * 1024


def tokens_from_file(path: Path):
    """Yield lexical tokens with exact byte offsets using fixed-size reads."""

    absolute_offset = 0
    token_start = None
    token = bytearray()

    in_string = False
    escaped = False
    in_comment = False

    def emit_word():
        nonlocal token_start, token
        if token:
            value = bytes(token).decode("utf-8", errors="replace")
            result = ("word", value, token_start, absolute_offset)
            token = bytearray()
            token_start = None
            return result
        return None

    with path.open("rb") as stream:
        while True:
            chunk = stream.read(READ_CHUNK_SIZE)
            if not chunk:
                break

            for byte in chunk:
                current_offset = absolute_offset
                absolute_offset += 1

                if in_comment:
                    if byte == 10:
                        in_comment = False
                    continue

                if in_string:
                    if byte == 92:
                        escaped = not escaped
                    else:
                        if byte == 34 and not escaped:
                            in_string = False
                        escaped = False
                    continue

                if byte == 35:  # #
                    pending = emit_word()
                    if pending:
                        yield pending
                    in_comment = True
                    continue

                if byte == 34:  # "
                    pending = emit_word()
                    if pending:
                        yield pending
                    in_string = True
                    escaped = False
                    continue

                if byte in (123, 125):  # { }
                    pending = emit_word()
                    if pending:
                        yield pending
                    value = chr(byte)
                    yield (value, value, current_offset, current_offset + 1)
                    continue

                if byte == 92 or byte in b" \t\r\n\v\f":
                    pending = emit_word()
                    if pending:
                        yield pending
                    continue

                if token_start is None:
                    token_start = current_offset

                if len(token) >= MAX_TOKEN_BYTES:
                    raise ValueError(
                        "WRL token exceeds maximum size of "
                        f"{MAX_TOKEN_BYTES} bytes at byte offset "
                        f"{token_start}"
                    )

                token.append(byte)

    pending = emit_word()
    if pending:
        yield pending

    if in_string:
        raise ValueError("Unterminated quoted string in WRL source")

def build_index(source: Path) -> dict:
    source = Path(source).resolve()

    if not source.is_file():
        raise FileNotFoundError(source)

    # Fingerprint both sides of the scan so a changing source cannot
    # produce byte offsets paired with a fingerprint from another version.
    fingerprint_before = file_fingerprint(source)

    history = deque(maxlen=4)
    candidates = []
    entries = []
    depth = 0

    seen_inline = set()
    seen_shared = set()

    for token in tokens_from_file(source):
        kind, value, start, end = token

        if value == "{":
            candidate = None
            previous = list(history)

            # DEF componentId ObjectVM {
            if (
                len(previous) >= 3
                and previous[-3][1] == "DEF"
                and previous[-2][0] == "word"
                and previous[-1][1] == "ObjectVM"
            ):
                component_id = previous[-2][1]
                candidate = {
                    "kind": "inline",
                    "id": component_id,
                    "node_type": "ObjectVM",
                    "start": previous[-3][2],
                }

            # geometry DEF geometryId IndexedFaceSet {
            elif (
                len(previous) >= 4
                and previous[-4][1] == "geometry"
                and previous[-3][1] == "DEF"
                and previous[-2][0] == "word"
                and previous[-1][1] == "IndexedFaceSet"
            ):
                geometry_id = previous[-2][1]
                candidate = {
                    "kind": "shared",
                    "id": geometry_id,
                    "node_type": "IndexedFaceSet",
                    "start": previous[-4][2],
                }

            depth += 1

            if candidate:
                candidate["depth"] = depth
                candidate["block_start"] = start
                candidates.append(candidate)

        elif value == "}":
            if depth <= 0:
                raise ValueError(
                    f"Unexpected closing brace at byte offset {start}"
                )

            # Complete any indexed block ending at this brace.
            while candidates and candidates[-1]["depth"] == depth:
                candidate = candidates.pop()
                kind_name = candidate["kind"]
                identifier = candidate["id"]

                seen = seen_inline if kind_name == "inline" else seen_shared

                if identifier in seen:
                    raise ValueError(
                        f"Duplicate {kind_name} definition: {identifier}"
                    )

                seen.add(identifier)

                entries.append({
                    "kind": kind_name,
                    "id": identifier,
                    "node_type": candidate["node_type"],
                    "offset": candidate["start"],
                    "length": end - candidate["start"],
                    "block_offset": candidate["block_start"],
                    "block_length": end - candidate["block_start"],
                })

            depth -= 1

        history.append(token)

    if depth != 0:
        raise ValueError(f"Unbalanced WRL braces: final depth {depth}")

    if candidates:
        raise ValueError(
            f"Unclosed indexed blocks: {len(candidates)}"
        )

    entries.sort(key=lambda item: item["offset"])

    fingerprint_after = file_fingerprint(source)
    if fingerprint_before != fingerprint_after:
        raise ValueError("Source changed while the index was being built")

    return {
        "schema_version": 1,
        "source": {
            "path": str(source),
            **fingerprint_after,
        },
        "counts": {
            "inline": sum(e["kind"] == "inline" for e in entries),
            "shared": sum(e["kind"] == "shared" for e in entries),
            "total": len(entries),
        },
        "entries": entries,
    }


def write_index(index: dict, output: Path) -> None:
    output = Path(output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)

    fd, temporary_name = tempfile.mkstemp(
        prefix=f".{output.name}.",
        suffix=".partial",
        dir=output.parent,
    )

    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(index, stream, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())

        os.replace(temporary_name, output)

        directory_fd = os.open(output.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)

    except BaseException:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise


def main():
    import argparse

    parser = argparse.ArgumentParser(
        description="Build a byte-offset index of WRL geometry blocks"
    )
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()

    index = build_index(args.source)
    write_index(index, args.output)

    print("WRL source index complete")
    print("Inline components:", index["counts"]["inline"])
    print("Shared geometries:", index["counts"]["shared"])
    print("Total indexed blocks:", index["counts"]["total"])
    print("Source bytes:", index["source"]["size"])
    print("SHA-256:", index["source"]["sha256"])
    print("Index:", args.output.resolve())


if __name__ == "__main__":
    main()
