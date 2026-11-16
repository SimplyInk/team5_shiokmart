"""Tests for the one-finished-result constraint and the current views in the label store.

Uses temporary files only. No API calls, no real store, no client data.
"""

import hashlib
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import label_store as ls  # noqa: E402

H1 = hashlib.sha256(b"photo-1").hexdigest()
H2 = hashlib.sha256(b"photo-1-replaced").hexdigest()


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "store.db"
        self.conn = ls.connect(self.db)
        self.name = "label_SM-1001.jpg"

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def set_manifest(self, digest, present=1):
        ls.save_manifest(self.conn, self.name, file_hash=digest, present=present,
                         ocr_state="ok", vlm_state="ok", flag=None)

    def vlm_row(self):
        return {"sku_vision": "SM-1001", "sku_check": "ok", "product_name": "Noodles", "problems": []}


class ConstraintTests(StoreTests):
    def test_second_finished_vlm_result_for_same_content_is_refused(self):
        ls.record_vlm(self.conn, self.name, H1, model="gpt-4o-mini", row=self.vlm_row())
        with self.assertRaises(sqlite3.IntegrityError):
            # bypass record_vlm's own supersede step, as a buggy writer might
            self.conn.execute("INSERT INTO vlm_scans (filename, file_hash, scanned_at, model, status) "
                              "VALUES (?, ?, 'now', 'm', 'ok')", (self.name, H1))

    def test_same_for_ocr(self):
        ls.record_ocr(self.conn, self.name, H1, status="ok", summary={"words": 1}, text="x")
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("INSERT INTO ocr_scans (filename, file_hash, scanned_at, engine, status) "
                              "VALUES (?, ?, 'now', 'tesseract', 'ok')", (self.name, H1))

    def test_failed_attempts_are_not_limited(self):
        for _ in range(3):
            ls.record_vlm(self.conn, self.name, H1, model="gpt-4o-mini", error_type="TimeoutError")
        n = self.conn.execute("SELECT COUNT(*) FROM vlm_scans WHERE status='failed'").fetchone()[0]
        self.assertEqual(n, 3)

    def test_same_content_after_a_failure_can_still_succeed(self):
        ls.record_vlm(self.conn, self.name, H1, model="gpt-4o-mini", error_type="TimeoutError")
        ls.record_vlm(self.conn, self.name, H1, model="gpt-4o-mini", row=self.vlm_row())
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM vlm_scans WHERE status='ok'").fetchone()[0], 1)


class CurrentViewTests(StoreTests):
    def test_current_view_shows_result_for_the_hash_on_disk(self):
        ls.record_vlm(self.conn, self.name, H1, model="gpt-4o-mini", row=self.vlm_row())
        self.set_manifest(H1)
        rows = self.conn.execute("SELECT file_hash FROM current_vlm_scans").fetchall()
        self.assertEqual(rows, [(H1,)])

    def test_changed_photo_drops_out_of_the_view_and_new_result_takes_over(self):
        ls.record_vlm(self.conn, self.name, H1, model="gpt-4o-mini", row=self.vlm_row())
        self.set_manifest(H2)  # the photo on disk is now H2; no result for H2 yet
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM current_vlm_scans").fetchone()[0], 0)
        ls.record_vlm(self.conn, self.name, H2, model="gpt-4o-mini", row=self.vlm_row())
        self.assertEqual(self.conn.execute("SELECT file_hash FROM current_vlm_scans").fetchall(), [(H2,)])
        # the old result is still in the table, marked superseded, not deleted
        self.assertEqual(self.conn.execute("SELECT status FROM vlm_scans WHERE file_hash=?", (H1,)).fetchone()[0],
                         "superseded")

    def test_missing_photo_is_not_current(self):
        ls.record_ocr(self.conn, self.name, H1, status="ok", summary={"words": 1}, text="x")
        self.set_manifest(H1, present=0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM current_ocr_scans").fetchone()[0], 0)

    def test_failed_result_is_not_current(self):
        self.set_manifest(H1)
        ls.record_vlm(self.conn, self.name, H1, model="gpt-4o-mini", error_type="TimeoutError")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM current_vlm_scans").fetchone()[0], 0)


class DirtyStoreTests(unittest.TestCase):
    def test_store_with_duplicates_is_refused_and_not_changed(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db = Path(tmp.name) / "dirty.db"
        conn = ls.connect(db)
        # create the duplicate the way an old writer could: drop the index, insert twice
        conn.execute("DROP INDEX IF EXISTS ux_vlm_one_ok")
        for _ in range(2):
            conn.execute("INSERT INTO vlm_scans (filename, file_hash, scanned_at, model, status) "
                         "VALUES ('label_SM-1.jpg', ?, 'now', 'm', 'ok')", (H1,))
        conn.commit()
        conn.close()
        before = db.read_bytes()
        with self.assertRaises(ls.StoreError) as cm:
            ls.connect(db)
        self.assertIn("resolve the duplicates", str(cm.exception))
        self.assertEqual(db.read_bytes(), before)  # the file was not modified


if __name__ == "__main__":
    unittest.main()
