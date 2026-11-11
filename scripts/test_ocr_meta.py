"""SKU and batch picked out of OCR text (stage 2). Synthetic lines modelled on the real label.

Run from the repository root:  python -m unittest scripts.test_ocr_meta
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "stage2"))
import ocr_meta as OM  # noqa: E402
import rules as r  # noqa: E402


def L(*texts, conf=90.0):
    return [r.Line(i + 1, t, conf) for i, t in enumerate(texts)]


class Extract(unittest.TestCase):
    def test_sku_after_batch_on_same_line_with_curly_quote(self):
        hits = OM.sku_hits(L("BATCH: A5196 | SKU ‘SM-1004"))
        self.assertEqual([h.value for h in hits], ["SM-1004"])

    def test_sku_without_label_or_space(self):
        self.assertEqual(OM.sku_hits(L("SM1004"))[0].value, "SM-1004")
        self.assertEqual(OM.sku_hits(L("sku smx 971"))[0].value, "SMX-971")

    def test_batch_label_word_is_never_the_value(self):
        self.assertEqual(OM.batch_hits(L("BATCH: BATCH: A5196"))[0].value, "A5196")
        self.assertEqual(OM.batch_hits(L("BATCH CODE")), [])

    def test_batch_needs_a_digit(self):
        self.assertEqual(OM.batch_hits(L("Batch: Ingredients")), [])

    def test_two_different_skus_are_ambiguous(self):
        value, ambiguous = OM.one(OM.sku_hits(L("SM-1004", "SM-1040")))
        self.assertIsNone(value)
        self.assertTrue(ambiguous)


class Rules(unittest.TestCase):
    def test_batch_from_label_agrees_with_model(self):
        res = r.batch(L("BATCH: A5196 | SKU ‘SM-1004"), "A5196")
        self.assertEqual(res.status, "pass")

    def test_batch_misread_is_conflict(self):
        res = r.batch(L("BATCH: 01624 | SKU SM-1011"), "D1624")
        self.assertEqual(res.status, "conflict")
        self.assertIn("01624", res.reason)

    def test_missing_model_batch_is_conflict_when_label_prints_one(self):
        self.assertEqual(r.batch(L("BATCH: A5196"), None).status, "conflict")

    def test_sku_read_from_label_matches_file_name(self):
        res = r.sku("missing", None, L("BATCH: A5196 | SKU ‘SM-1004"), "SM-1004")
        self.assertEqual(res.status, "pass")

    def test_sku_on_label_differs_from_file_name_is_conflict(self):
        res = r.sku("ok", "SM-1004", L("SKU SM-1040"), "SM-1004")
        self.assertEqual(res.status, "conflict")

    def test_sku_without_ocr_keeps_the_model_check(self):
        self.assertEqual(r.sku("ok", "SM-1001", [], "SM-1001").status, "pass")
        self.assertEqual(r.sku("not_in_filename", "SM-1052", [], "SM-1052").status, "conflict")


if __name__ == "__main__":
    unittest.main()
