"""Tests for the streaming WRL byte-offset indexer."""

import json
import tempfile
import unittest
from pathlib import Path

from backend.processing.source_indexer import build_index, write_index


class SourceIndexerTests(unittest.TestCase):

    def test_indexes_inline_and_shared_geometry(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source.wrl"

            content = '''# café before the first definition
# DEF fake ObjectVM { this is a comment }
WorldInfo {
    title "A string containing { braces } and DEF fake ObjectVM"
}

DEF inlinePart ObjectVM {
    name "Inline { component }"
    geometry IndexedFaceSet {
        coord Coordinate {
            point [0 0 0, 1 0 0, 0 1 0]
        }
        coordIndex [0 1 2 -1]
    }
}

Shape {
    geometry DEF sharedMesh IndexedFaceSet {
        coord Coordinate {
            point [0 0 0, 2 0 0, 0 2 0]
        }
        coordIndex [0 1 2 -1]
    }
}
'''
            source.write_bytes(content.encode("utf-8"))

            index = build_index(source)

            self.assertEqual(index["counts"]["inline"], 1)
            self.assertEqual(index["counts"]["shared"], 1)
            self.assertEqual(index["counts"]["total"], 2)

            inline = next(
                e for e in index["entries"] if e["kind"] == "inline"
            )
            shared = next(
                e for e in index["entries"] if e["kind"] == "shared"
            )

            self.assertEqual(inline["id"], "inlinePart")
            self.assertEqual(shared["id"], "sharedMesh")

            data = source.read_bytes()

            inline_bytes = data[
                inline["offset"]:inline["offset"] + inline["length"]
            ]
            shared_bytes = data[
                shared["offset"]:shared["offset"] + shared["length"]
            ]

            self.assertTrue(inline_bytes.startswith(b"DEF inlinePart"))
            self.assertTrue(inline_bytes.rstrip().endswith(b"}"))
            self.assertTrue(shared_bytes.startswith(b"geometry DEF sharedMesh"))
            self.assertTrue(shared_bytes.rstrip().endswith(b"}"))

    def test_handles_escaped_quotes_and_braces_in_strings(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "source.wrl"
            source.write_text(
                r'''
                WorldInfo {
                    title "escaped quote: \" and brace { }"
                }
                DEF part ObjectVM {
                    name "part"
                    geometry IndexedFaceSet {
                        coord Coordinate {
                            point [0 0 0, 1 0 0, 0 1 0]
                        }
                        coordIndex [0 1 2 -1]
                    }
                }
                ''',
                encoding="utf-8",
            )

            index = build_index(source)
            self.assertEqual(index["counts"]["inline"], 1)

    def test_duplicate_inline_definition_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "duplicate.wrl"
            source.write_text(
                """
                DEF same ObjectVM { }
                DEF same ObjectVM { }
                """,
                encoding="utf-8",
            )

            with self.assertRaisesRegex(ValueError, "Duplicate inline"):
                build_index(source)

    def test_unbalanced_braces_are_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "bad.wrl"
            source.write_text(
                "DEF part ObjectVM { geometry IndexedFaceSet { ",
                encoding="utf-8",
            )

            with self.assertRaisesRegex(ValueError, "Unbalanced"):
                build_index(source)

    def test_index_is_written_atomically_as_valid_json(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source.wrl"
            output = root / "index.json"

            source.write_text("DEF part ObjectVM { }", encoding="utf-8")

            index = build_index(source)
            write_index(index, output)

            saved = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(saved["counts"]["inline"], 1)
            self.assertEqual(saved["source"]["size"], source.stat().st_size)
            self.assertEqual(saved["source"]["sha256"], index["source"]["sha256"])



    def test_preserves_punctuation_and_digit_prefixed_def_names(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "identifiers.wrl"
            source.write_text(
                """
                DEF part-01.v2 ObjectVM { }
                DEF 123part ObjectVM { }
                Shape {
                    geometry DEF mesh-02.v3 IndexedFaceSet { }
                }
                """,
                encoding="utf-8",
            )

            index = build_index(source)

            inline_ids = {
                e["id"] for e in index["entries"]
                if e["kind"] == "inline"
            }
            shared_ids = {
                e["id"] for e in index["entries"]
                if e["kind"] == "shared"
            }

            self.assertEqual(inline_ids, {"part-01.v2", "123part"})
            self.assertEqual(shared_ids, {"mesh-02.v3"})



    def test_indexes_definitions_after_large_single_line_content(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "long-line.wrl"

            # Deliberately exceed common 64 KB and 1 MB read-buffer sizes.
            prefix = (
                b'WorldInfo { title "'
                + b'x' * (2 * 1024 * 1024 + 137)
                + b'" } '
            )
            suffix = (
                b'DEF longPart ObjectVM { '
                b'geometry IndexedFaceSet { coordIndex [0 1 2 -1] } '
                b'} '
                b'Shape { geometry DEF longMesh IndexedFaceSet { } }'
            )
            source.write_bytes(prefix + suffix)

            index = build_index(source)

            inline = next(
                e for e in index["entries"] if e["kind"] == "inline"
            )
            shared = next(
                e for e in index["entries"] if e["kind"] == "shared"
            )

            self.assertEqual(inline["id"], "longPart")
            self.assertEqual(shared["id"], "longMesh")

            data = source.read_bytes()
            self.assertEqual(
                data[inline["offset"]:inline["offset"] + inline["length"]],
                b"DEF longPart ObjectVM { geometry IndexedFaceSet { coordIndex [0 1 2 -1] } }",
            )
            self.assertTrue(
                data[shared["offset"]:shared["offset"] + shared["length"]]
                .startswith(b"geometry DEF longMesh")
            )



    def test_tokens_and_definitions_survive_tiny_chunk_boundaries(self):
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "chunk-boundaries.wrl"

            content = (
                b'WorldInfo { title "escaped quote \\" and braces { }" } '
                b'# comment containing DEF fake ObjectVM { }\n'
                b'DEF splitIdentifier ObjectVM { '
                b'geometry IndexedFaceSet { coordIndex [0 1 2 -1] } '
                b'} '
                b'Shape { geometry DEF splitMesh IndexedFaceSet { } }'
            )
            source.write_bytes(content)

            # Force tokens, quotes, comments and braces across read boundaries.
            with patch(
                "backend.processing.source_indexer.READ_CHUNK_SIZE", 5
            ):
                index = build_index(source)

            inline = next(
                e for e in index["entries"] if e["kind"] == "inline"
            )
            shared = next(
                e for e in index["entries"] if e["kind"] == "shared"
            )

            self.assertEqual(inline["id"], "splitIdentifier")
            self.assertEqual(shared["id"], "splitMesh")

            self.assertEqual(
                content[inline["offset"]:inline["offset"] + inline["length"]],
                b'DEF splitIdentifier ObjectVM { geometry IndexedFaceSet { coordIndex [0 1 2 -1] } }',
            )
            self.assertTrue(
                content[shared["offset"]:shared["offset"] + shared["length"]]
                .startswith(b"geometry DEF splitMesh")
            )


    def test_accepts_token_at_configured_size_limit(self):
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "maximum-token.wrl"
            identifier = b"x" * 32
            source.write_bytes(
                b"DEF " + identifier + b" ObjectVM { }"
            )

            with patch(
                "backend.processing.source_indexer.MAX_TOKEN_BYTES", 32
            ):
                index = build_index(source)

            inline = next(
                e for e in index["entries"] if e["kind"] == "inline"
            )
            self.assertEqual(inline["id"], identifier.decode("ascii"))

    def test_rejects_oversized_unquoted_token(self):
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "oversized-token.wrl"
            identifier = b"x" * 33
            source.write_bytes(
                b"DEF " + identifier + b" ObjectVM { }"
            )

            with patch(
                "backend.processing.source_indexer.MAX_TOKEN_BYTES", 32
            ), patch(
                "backend.processing.source_indexer.READ_CHUNK_SIZE", 7
            ):
                with self.assertRaisesRegex(
                    ValueError,
                    r"WRL token exceeds maximum size of 32 bytes at byte offset 4",
                ):
                    build_index(source)

if __name__ == "__main__":
    unittest.main()
