"""Provenance for citations: relative photo path and tesseract version. No API calls, no live files.

Run from the repository root:  python -m unittest scripts.test_provenance
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "stage1"))
import flatfiles  # noqa: E402
import ingest  # noqa: E402
import label_store  # noqa: E402
import ocr_one  # noqa: E402

REPO = HERE.parent


class Provenance(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.conn = label_store.connect(self.tmp / "store.db")

    def tearDown(self):
        self.conn.close()

    def test_relative_path_is_stored_and_is_a_repo_path(self):
        digest = "c" * 64
        label_store.set_image_location(self.conn, "label_SM-1001.jpg", digest,
                                       "data/images/product_labels/label_SM-1001.jpg")
        row = self.conn.execute("SELECT file_hash, relative_path FROM images WHERE filename=?",
                                ("label_SM-1001.jpg",)).fetchone()
        self.assertEqual(row, (digest, "data/images/product_labels/label_SM-1001.jpg"))

    def test_ingest_records_path_from_repo_root(self):
        folder = REPO / "data" / "images" / "product_labels"
        photo = next(folder.glob("*.jpg"))  # a real label photo, read only
        name = photo.name
        root = self.tmp / "flat"  # empty: nothing to load, only locations recorded
        ingest.ingest(self.conn, folder, root)
        stored = self.conn.execute("SELECT relative_path FROM images WHERE filename=?", (name,)).fetchone()
        self.assertEqual(stored[0], f"data/images/product_labels/{name}")

    def test_photo_outside_repo_is_recorded_by_name(self):
        outside = self.tmp / "photos"
        outside.mkdir()
        (outside / "label_TEST.jpg").write_bytes(b"x")
        self.assertEqual(ingest._relative_to_repo(outside / "label_TEST.jpg"), "label_TEST.jpg")

    def test_tool_version_is_read_and_stored(self):
        version = ocr_one.tool_version()
        self.assertIsNotNone(version, "tesseract should be available in the shiokmart environment")
        self.assertRegex(version, r"^\d+\.\d+")
        label_store.record_ocr(self.conn, "label_SM-1001.jpg", "d" * 64, status="failed",
                               tool_version=version)
        stored = self.conn.execute("SELECT tool_version FROM ocr_scans").fetchone()[0]
        self.assertEqual(stored, version)

    def test_ocr_flat_file_carries_tool_version(self):
        photo = self.tmp / "label_TEST.jpg"
        from PIL import Image
        Image.new("RGB", (200, 80), "white").save(photo)
        root = self.tmp / "flat"
        ocr_one.produce(photo, root)
        result = flatfiles.read_result("ocr", flatfiles.sha256_of(photo), root)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["tool_version"], ocr_one.tool_version())


if __name__ == "__main__":
    unittest.main()
