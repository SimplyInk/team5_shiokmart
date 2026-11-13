"""Stage 2 against a temporary store: repeatable rows, the queue, and checks that stop counting
when a photo changes. No API calls, no live files.

Run from the repository root:  python -m unittest scripts.test_stage2_store
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "stage2"))
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "stage1"))
import label_store  # noqa: E402
import verify  # noqa: E402
import vlm_one  # noqa: E402
import flatfiles  # noqa: E402


class Stage2Store(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.photos = self.tmp / "photos"
        self.photos.mkdir()
        self.photo = self.photos / "label_SM-1009.jpg"
        self.photo.write_bytes(b"photo bytes one")
        self.conn = label_store.connect(self.tmp / "store.db")
        self.digest = flatfiles.sha256_of(self.photo)
        lines = [{"block": 1, "par": 1, "line": 1, "text": "Certified — MUIS", "min_conf": 95.0, "mean_conf": 95.0,
                  "words": [{"text": "Certified", "conf": 95.0}, {"text": "MUIS", "conf": 95.0}]},
                 {"block": 1, "par": 1, "line": 2, "text": "Storage: Keep refrigerated 0-4°C", "min_conf": 95.0,
                  "mean_conf": 95.0, "words": []}]
        label_store.record_ocr(self.conn, self.photo.name, self.digest, status="ok",
                               summary={"mean_confidence": 95, "min_word_confidence": 95, "words_below_threshold": 0,
                                        "words": 4}, text="Certified — MUIS\nStorage: Keep refrigerated 0-4°C",
                               psm=6, lang="eng", lines=lines, threshold=60, tool_version="5.5.3")
        label_store.record_vlm(self.conn, self.photo.name, self.digest, model="gpt-4o-mini",
                               row={"halal_status": "Certified — MUIS", "storage": "Keep refrigerated 0-4°C",
                                    "product_name": "Test", "sku_check": "ok", "sku_vision": "SM-1009",
                                    "problems": []},
                               config_hash=vlm_one.CONFIG_HASH, temperature=0.0)

    def tearDown(self):
        self.conn.close()

    def run_once(self, when=date(2026, 11, 9)):
        return verify.run(self.conn, self.photos, when, out_dir=None)

    def test_rerun_with_same_date_adds_nothing(self):
        first = self.run_once()
        second = self.run_once()
        self.assertGreater(first["rows_written"], 0)
        self.assertEqual(second["rows_written"], 0)

    def test_halal_mark_is_ai_read_and_in_queue_until_checked(self):
        self.run_once()
        queue = self.run_once()["queue"]
        self.assertGreater(queue, 0)
        rows = dict(self.conn.execute("SELECT field, status FROM verification WHERE file_hash=?",
                                      (self.digest,)).fetchall())
        self.assertEqual(rows["halal"], "ai_read")
        self.assertNotEqual(rows["halal"], "pass")

    def test_confirmed_check_clears_the_safety_field_only_while_the_photo_is_unchanged(self):
        self.run_once()
        label_store.record_manual_check(self.conn, sku="SM-1009", filename=self.photo.name, file_hash=self.digest,
                                        field="halal", verdict="confirmed", reviewer="Shanli")
        self.assertIsNotNone(verify.cleared_by(self.conn, self.digest, "halal"))
        # the photo changes: the old hash no longer matches, so the check no longer applies to it
        self.photo.write_bytes(b"photo bytes two")
        new_digest = flatfiles.sha256_of(self.photo)
        self.assertNotEqual(new_digest, self.digest)
        self.assertIsNone(verify.cleared_by(self.conn, new_digest, "halal"))

    def test_storage_statement_gives_unchecked_not_pass(self):
        self.run_once()
        status = self.conn.execute("SELECT status FROM verification WHERE file_hash=? AND field='storage'",
                                   (self.digest,)).fetchone()[0]
        self.assertEqual(status, "unchecked")


if __name__ == "__main__":
    unittest.main()
