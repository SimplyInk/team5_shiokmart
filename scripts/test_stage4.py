"""Stage 4 distil: halal codes and the build rules. Run: python -m unittest scripts.test_stage4"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "stage4"))
import distil as S  # noqa: E402
sys.path.insert(0, str(HERE / "stage4"))


class HalalCodes(unittest.TestCase):
    def test_each_label_wording_maps_to_one_code(self):
        cases = {
            "Certified — MUIS": "CERTIFIED",
            "HALAL Certified — MUIS": "CERTIFIED",
            "NON HALAL (Contains pork)": "NON_HALAL",
            "Non-Halal": "NON_HALAL",
            "NOT CERTIFIED HALAL": "NOT_CERTIFIED",
            "No halal certification on label": "NONE",
        }
        for text, code in cases.items():
            self.assertEqual(S.halal_code(text), code, text)

    def test_non_halal_is_not_read_as_halal(self):
        self.assertNotEqual(S.halal_code("NON HALAL"), "CERTIFIED")

    def test_unknown_wording_is_not_mapped(self):
        self.assertIsNone(S.halal_code("some other claim"))
        self.assertIsNone(S.halal_code(""))

    def test_codes_are_the_four_in_the_spec(self):
        self.assertEqual(set(S.HALAL_CODES), {"CERTIFIED", "NOT_CERTIFIED", "NON_HALAL", "NONE"})


class BestBefore(unittest.TestCase):
    def test_dates_are_stored_as_iso_dates(self):
        self.assertEqual(S.best_before_norm("04 Jul 2027"), ("2027-07-04", None))
        self.assertEqual(S.best_before_norm("04/2027"), ("2027-04-30", None))

    def test_ambiguous_day_and_month_is_a_gap_not_a_guess(self):
        self.assertEqual(S.best_before_norm("12/01/27"), (None, "ambiguous"))

    def test_unreadable_date_is_a_gap(self):
        self.assertEqual(S.best_before_norm("best before: see side"), (None, "date_unreadable"))


class Build(unittest.TestCase):
    def test_build_from_the_live_store_writes_every_category_for_every_photo(self):
        store = S.REPO / "db" / "product_labels.db"
        if not store.exists():
            self.skipTest("no live store on this machine")
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "facts.db"
            counts = S.build(store, S.photo_dirs(), out)
            self.assertEqual(counts["photos"], 64)
            self.assertEqual(counts["facts"] + counts["gaps"], 64 * len(S.CATEGORIES))
            import sqlite3
            c = sqlite3.connect(out)
            self.assertEqual(c.execute("SELECT count(*) FROM build_log").fetchone()[0], 1)
            # an ambiguous date keeps the printed value, so the gap can be read without the SQLite file
            ambiguous = c.execute("SELECT value_seen FROM gap WHERE reason='ambiguous'").fetchall()
            self.assertTrue(all(v[0] for v in ambiguous))
            # every fact names its decision or pass, its photo, and its rule version
            self.assertEqual(c.execute("SELECT count(*) FROM fact WHERE photo_hash='' OR rule_version IS NULL").fetchone()[0], 0)
            c.close()


class Publish(unittest.TestCase):
    def test_publish_refuses_the_source_database(self):
        import os
        import publish as P
        saved = os.environ.get("FACTS_MYSQL_DATABASE")
        try:
            os.environ["FACTS_MYSQL_DATABASE"] = "shiokmart"
            with self.assertRaises(SystemExit):
                P.connect_settings()
        finally:
            if saved is None:
                os.environ.pop("FACTS_MYSQL_DATABASE", None)
            else:
                os.environ["FACTS_MYSQL_DATABASE"] = saved


if __name__ == "__main__":
    unittest.main()
