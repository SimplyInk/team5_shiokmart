"""The safety gate: label facts are answered only from a current human check of the photo."""

import sqlite3
import sys
import tempfile
import unittest
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import label_store  # noqa: E402

from shiokmart.data import CommerceRepository, LocalSources  # noqa: E402
from shiokmart.manual_checks import ManualCheckReader  # noqa: E402
from shiokmart.tools import EnquiryTools  # noqa: E402


def make_store(folder: Path, sku: str = "SM-1001", photo_hash: str = "hash-a") -> Path:
    """A store with one current photo for the SKU, and no checks yet."""
    path = folder / "product_labels.db"
    conn = label_store.connect(path)
    label_store._touch_image(conn, f"label_{sku}.jpg", photo_hash)
    conn.commit()
    conn.close()
    return path


def add_check(path: Path, *, sku="SM-1001", field="halal", verdict="confirmed",
              value=None, reviewer="Shanli", photo_hash="hash-a") -> None:
    conn = sqlite3.connect(path)
    label_store.record_manual_check(conn, sku=sku, filename=f"label_{sku}.jpg", file_hash=photo_hash,
                                    field=field, verdict=verdict, reviewer=reviewer,
                                    corrected_value=value)
    conn.close()


class GateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)
        self.db = make_store(self.folder)
        self.label_file = self.folder / "label_checked.json"
        self.label_file.write_text(
            '[{"sku": "SM-1001", "verified": false, "halal_status": "Certified — MUIS", '
            '"best_before": null, "product_name": "Laksa"}]', encoding="utf-8")
        sources = LocalSources(replace(LocalSources().config, label_checked_file=self.label_file))
        self.repo = CommerceRepository()
        self.tools = EnquiryTools(self.repo, sources, ManualCheckReader(self.db))
        self.row = {"sku": "SM-1001", "product_name": "Laksa", "brand": "Shiok", "unit_price": Decimal("6.22"),
                    "net_weight_g": 340, "storage_type": "ambient", "status": "ACTIVE"}

    def tearDown(self):
        self.tmp.cleanup()

    def ask(self, topic="halal"):
        return self.tools.label_fact(self.row, topic).render()

    def test_no_check_means_refused_even_if_file_says_certified(self):
        text = self.ask()
        self.assertIn("not yet manually verified", text)
        self.assertNotIn("MUIS", text)

    def test_confirmed_check_gives_the_confirmed_value_with_citation(self):
        add_check(self.db, verdict="confirmed")
        text = self.ask()
        self.assertIn("Halal: Certified — MUIS", text)
        self.assertIn("manual check", text)
        self.assertIn("Shanli", text)

    def test_corrected_check_uses_the_corrected_value(self):
        add_check(self.db, verdict="corrected", value="NOT CERTIFIED HALAL")
        self.assertIn("Halal: NOT CERTIFIED HALAL", self.ask())

    def test_unclear_check_refuses(self):
        add_check(self.db, verdict="unclear")
        self.assertIn("not yet manually verified", self.ask())

    def test_confirmed_absence_is_said_plainly(self):
        add_check(self.db, field="expiry", verdict="confirmed")
        self.assertIn("Best before: not stated on the label", self.ask("expiry"))

    def test_changed_photo_loses_the_check(self):
        add_check(self.db, verdict="confirmed")
        conn = sqlite3.connect(self.db)
        label_store._touch_image(conn, "label_SM-1001.jpg", "hash-b")  # photo replaced
        conn.commit(); conn.close()
        self.assertIn("not yet manually verified", self.ask())

    def test_check_for_other_field_does_not_answer_halal(self):
        add_check(self.db, field="expiry", verdict="confirmed")
        self.assertIn("not yet manually verified", self.ask("halal"))

    def test_missing_store_refuses(self):
        tools = EnquiryTools(self.repo, self.tools.sources, ManualCheckReader(self.folder / "absent.db"))
        self.assertIn("not yet manually verified", tools.label_fact(self.row, "halal").render())


class StoreRuleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = make_store(Path(self.tmp.name))

    def tearDown(self):
        self.tmp.cleanup()

    def test_checks_are_append_only(self):
        add_check(self.db, verdict="confirmed")
        conn = sqlite3.connect(self.db)
        with self.assertRaisesRegex(sqlite3.IntegrityError, "append-only|not allowed|abort"):
            conn.execute("UPDATE manual_checks SET verdict='unclear'")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "append-only|not allowed|abort"):
            conn.execute("DELETE FROM manual_checks")
        conn.close()

    def test_bad_inputs_are_refused(self):
        conn = sqlite3.connect(self.db)
        kw = dict(sku="SM-1001", filename="label_SM-1001.jpg", file_hash="hash-a", reviewer="Shanli")
        with self.assertRaises(ValueError):
            label_store.record_manual_check(conn, field="halal", verdict="maybe", **kw)
        with self.assertRaises(ValueError):
            label_store.record_manual_check(conn, field="weight", verdict="confirmed", **kw)
        with self.assertRaises(ValueError):
            label_store.record_manual_check(conn, field="halal", verdict="corrected", **kw)
        with self.assertRaises(ValueError):
            label_store.record_manual_check(conn, field="halal", verdict="confirmed", **{**kw, "reviewer": " "})
        conn.close()


if __name__ == "__main__":
    unittest.main()
