"""Manual-check export and import: round trip, refusals. Temporary stores only.

Run from the repository root:  python -m unittest scripts.test_migrate_checks
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "stage1"))
import label_store  # noqa: E402
import migrate_checks as mc  # noqa: E402


class MigrateChecks(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.src = self.tmp / "src.db"
        conn = label_store.connect(self.src)
        label_store.record_manual_check(conn, sku="SM-1010", filename="label_SM-1010.jpg", file_hash="e" * 64,
                                        field="halal", verdict="corrected", corrected_value="NON HALAL",
                                        reviewer="Shanli")
        label_store.record_manual_check(conn, sku="SM-1014", filename="label_SM-1014.jpg", file_hash="f" * 64,
                                        field="storage", verdict="confirmed", reviewer="Shanli", note="ok")
        conn.close()
        self.out = self.tmp / "checks.json"

    def test_round_trip_keeps_every_row_and_dates(self):
        mc.export(self.src, self.out)
        dst = self.tmp / "dst.db"
        self.assertEqual(mc.import_checks(self.out, dst, folder=self.tmp), 0)
        a = sqlite3_rows(self.src)
        b = sqlite3_rows(dst)
        self.assertEqual(a, b)

    def test_refuses_when_target_already_has_checks(self):
        mc.export(self.src, self.out)
        dst = self.tmp / "dst.db"
        self.assertEqual(mc.import_checks(self.out, dst, folder=self.tmp), 0)
        self.assertEqual(mc.import_checks(self.out, dst, folder=self.tmp), 2)
        self.assertEqual(len(sqlite3_rows(dst)), 2)

    def test_refuses_a_tampered_file(self):
        mc.export(self.src, self.out)
        payload = json.loads(self.out.read_text(encoding="utf-8"))
        payload["rows"][0]["verdict"] = "confirmed"
        self.out.write_text(json.dumps(payload), encoding="utf-8")
        dst = self.tmp / "dst.db"
        self.assertEqual(mc.import_checks(self.out, dst, folder=self.tmp), 2)

    def test_stale_checks_are_reported_not_dropped(self):
        mc.export(self.src, self.out)
        dst = self.tmp / "dst.db"
        self.assertEqual(mc.import_checks(self.out, dst, folder=self.tmp), 0)
        self.assertEqual(len(sqlite3_rows(dst)), 2)  # both kept; the photos are absent, so both are stale


def sqlite3_rows(path: Path):
    import sqlite3
    c = sqlite3.connect(path)
    try:
        return c.execute("SELECT sku, filename, file_hash, field, verdict, corrected_value, reviewer, decided_at, note "
                         "FROM manual_checks ORDER BY id").fetchall()
    finally:
        c.close()


if __name__ == "__main__":
    unittest.main()
