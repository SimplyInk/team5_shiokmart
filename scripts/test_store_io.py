"""Dump and load round trip on a temporary store. Run: python -m unittest scripts.test_store_io"""

from __future__ import annotations

import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import label_store  # noqa: E402
import store_io  # noqa: E402


class RoundTrip(unittest.TestCase):
    def test_dump_then_load_keeps_the_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            src = tmp / "src.db"
            conn = label_store.connect(src)
            conn.close()
            sql = tmp / "dump.sql"
            store_io.dump(src, sql)
            copy = tmp / "copy.db"
            store_io.load(sql, copy)
            a = sqlite3.connect(src)
            b = sqlite3.connect(copy)
            for table in ("manual_checks", "verification", "manifest"):
                self.assertEqual(a.execute(f"SELECT count(*) FROM {table}").fetchone(),
                                 b.execute(f"SELECT count(*) FROM {table}").fetchone(), table)
            a.close(); b.close()

    def test_load_refuses_to_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            label_store.connect(tmp / "x.db").close()
            (tmp / "d.sql").write_text("")
            with self.assertRaises(SystemExit):
                store_io.load(tmp / "d.sql", tmp / "x.db")


if __name__ == "__main__":
    unittest.main()
