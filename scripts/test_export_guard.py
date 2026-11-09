"""Export guard: an empty store must never replace a non-empty label_extract.json.

Run from the repository root:  python -m unittest scripts.test_export_guard
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import label_store  # noqa: E402
import stage1_export  # noqa: E402


class ExportGuard(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.conn = label_store.connect(self.tmp / "store.db")
        self.out = self.tmp / "outputs"
        self.out.mkdir()

    def tearDown(self):
        self.conn.close()

    def test_empty_store_keeps_existing_rows(self):
        target = self.out / "label_extract.json"
        legacy = [{"source_file": "label_SM-1001.jpg", "product_name": "Kept"}]
        target.write_text(json.dumps(legacy), encoding="utf-8")
        before = target.read_bytes()

        counts = stage1_export.export(self.conn, self.out, {})

        self.assertEqual(target.read_bytes(), before)
        self.assertEqual(counts["vlm_kept"], 1)
        self.assertEqual(counts["vlm"], 0)

    def test_empty_store_with_empty_file_writes_empty_list(self):
        target = self.out / "label_extract.json"
        target.write_text("[]\n", encoding="utf-8")

        counts = stage1_export.export(self.conn, self.out, {})

        self.assertEqual(json.loads(target.read_text(encoding="utf-8")), [])
        self.assertNotIn("vlm_kept", counts)

    def test_no_file_yet_writes_empty_list(self):
        counts = stage1_export.export(self.conn, self.out, {})

        self.assertEqual(json.loads((self.out / "label_extract.json").read_text(encoding="utf-8")), [])
        self.assertNotIn("vlm_kept", counts)

    def test_unreadable_file_is_not_overwritten(self):
        target = self.out / "label_extract.json"
        target.write_text("not json {", encoding="utf-8")

        counts = stage1_export.export(self.conn, self.out, {})

        self.assertEqual(target.read_text(encoding="utf-8"), "not json {")
        self.assertEqual(counts["vlm_kept"], 1)


if __name__ == "__main__":
    unittest.main()
