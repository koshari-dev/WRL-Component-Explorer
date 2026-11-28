"""Tests for verified random-access WRL source reading."""

import tempfile
import unittest
from pathlib import Path

from backend.processing.source_indexer import build_index
from backend.processing.source_reader import IndexedSourceReader


class SourceReaderTests(unittest.TestCase):

    def test_reads_exact_inline_and_shared_blocks(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source.wrl"

            source.write_text(
                """# café before indexed blocks
DEF inlinePart ObjectVM {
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
""",
                encoding="utf-8",
            )

            index = build_index(source)
            inline = next(
                e for e in index["entries"] if e["kind"] == "inline"
            )
            shared = next(
                e for e in index["entries"] if e["kind"] == "shared"
            )

            with IndexedSourceReader(source, index) as reader:
                inline_text = reader.read_text(inline)
                shared_text = reader.read_text(shared)

            self.assertTrue(inline_text.startswith("DEF inlinePart"))
            self.assertIn("geometry IndexedFaceSet", inline_text)
            self.assertTrue(shared_text.startswith("geometry DEF sharedMesh"))
            self.assertIn("coordIndex", shared_text)

    def test_rejects_modified_source(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source.wrl"
            source.write_text("DEF part ObjectVM { }", encoding="utf-8")
            index = build_index(source)

            source.write_text("DEF other ObjectVM { }", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "Source (size|SHA-256)"):
                IndexedSourceReader(source, index)

    def test_rejects_wrong_source_path(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source.wrl"
            other = root / "other.wrl"

            source.write_text("DEF part ObjectVM { }", encoding="utf-8")
            other.write_text("DEF part ObjectVM { }", encoding="utf-8")

            index = build_index(source)

            with self.assertRaisesRegex(ValueError, "different source path"):
                IndexedSourceReader(other, index)

    def test_rejects_invalid_ranges(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source.wrl"
            source.write_text("DEF part ObjectVM { }", encoding="utf-8")
            index = build_index(source)

            with IndexedSourceReader(source, index) as reader:
                for entry in (
                    {"offset": -1, "length": 2},
                    {"offset": 0, "length": 0},
                    {"offset": 0, "length": index["source"]["size"] + 1},
                    {"offset": 0.5, "length": 2},
                ):
                    with self.subTest(entry=entry):
                        with self.assertRaises(ValueError):
                            reader.read_bytes(entry)

    def test_reader_closes_after_context(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "source.wrl"
            source.write_text("DEF part ObjectVM { }", encoding="utf-8")
            index = build_index(source)

            with IndexedSourceReader(source, index) as reader:
                stream = reader.stream
                self.assertFalse(stream.closed)

            self.assertTrue(stream.closed)



    def test_rejects_same_size_source_modification_by_hash(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "source.wrl"
            original = b"DEF part ObjectVM { }"
            changed = b"DEF xxxx ObjectVM { }"

            self.assertEqual(len(original), len(changed))
            source.write_bytes(original)
            index = build_index(source)

            source.write_bytes(changed)

            with self.assertRaisesRegex(ValueError, "SHA-256"):
                IndexedSourceReader(source, index)


if __name__ == "__main__":
    unittest.main()
