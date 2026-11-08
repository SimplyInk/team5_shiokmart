"""Known-answer tests for verify_labels.check_label.

Uses invented labels only (no client data). Run from the repository root:
    python -m unittest scripts/test_verify_labels.py
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify_labels as v  # noqa: E402


def line(text, min_conf=95.0):
    return {"block": 1, "par": 1, "line": 1, "text": text, "min_conf": min_conf, "mean_conf": min_conf,
            "words": [{"text": w, "conf": min_conf} for w in text.split()]}


def run(vlm, ocr_text, lines=None):
    if lines is None:
        lines = [line(t) for t in ocr_text.split("\n")]
    words = [w for l in lines for w in l["words"]]
    # The file name is the reference SKU; the VLM sku is checked against it
    return v.check_label("SM-0001", vlm, ocr_text, words, lines)


def fields(flags):
    return sorted(f["field"] for f in flags)


GOOD = {
    "sku": "SM-0001",
    "net_weight": "340g",
    "halal_status": "Certified — MUIS",
    "allergens_contains": "gluten, milk",
    "best_before": "06/2027",
}
GOOD_OCR = "NET WEIGHT: 340g\nCertified MUIS\nALLERGEN INFO: Contains gluten, milk\nBEST BEFORE: 06/2027"


class VerifyLabelsTests(unittest.TestCase):
    def test_consistent_label_has_no_flags(self):
        self.assertEqual(run(GOOD, GOOD_OCR), [])

    def test_weight_missing_from_ocr_is_flagged(self):
        flags = run(GOOD, GOOD_OCR.replace("340g", "noise"))
        self.assertIn("net_weight", fields(flags))

    def test_weight_on_low_confidence_line_is_flagged(self):
        lines = [line("NET WEIGHT: 340g", min_conf=40.0), line("Certified MUIS"),
                 line("ALLERGEN INFO: Contains gluten, milk"), line("BEST BEFORE: 06/2027")]
        flags = run(GOOD, GOOD_OCR, lines)
        self.assertTrue(any(f["field"] == "net_weight" and "lowest OCR confidence" in f["reason"] for f in flags))

    def test_halal_disagreement_is_flagged(self):
        flags = run({**GOOD, "halal_status": "NON HALAL"}, GOOD_OCR)
        self.assertTrue(any(f["field"] == "halal" and "VLM says NON_HALAL" in f["reason"] for f in flags))

    def test_certified_without_halal_text_is_flagged(self):
        ocr = GOOD_OCR.replace("Certified MUIS", "stamp")
        flags = run(GOOD, ocr)
        self.assertTrue(any(f["field"] == "halal" for f in flags))

    def test_none_but_ocr_mentions_halal_is_flagged(self):
        vlm = {**GOOD, "halal_status": None, "allergens_contains": "gluten, milk"}
        flags = run(vlm, GOOD_OCR + "\nHalal")
        self.assertTrue(any(f["field"] == "halal" and "OCR mentions halal" in f["reason"] for f in flags))

    def test_missing_allergen_is_flagged(self):
        flags = run({**GOOD, "allergens_contains": "gluten, crustacean"}, GOOD_OCR)
        self.assertTrue(any(f["field"] == "allergens" and "crustacean" in f["reason"] for f in flags))

    def test_ambiguous_dd_mm_yy_is_flagged(self):
        flags = run({**GOOD, "best_before": "12/01/27"}, GOOD_OCR.replace("06/2027", "12/01/27"))
        self.assertTrue(any(f["field"] == "best_before" and "could be DD/MM" in f["reason"] for f in flags))

    def test_unambiguous_dd_mm_yy_is_not_flagged_as_ambiguous(self):
        flags = run({**GOOD, "best_before": "22/08/27"}, GOOD_OCR.replace("06/2027", "22/08/27"))
        self.assertEqual(flags, [])

    def test_unknown_date_format_is_flagged(self):
        flags = run({**GOOD, "best_before": "April 2027"}, GOOD_OCR)
        self.assertTrue(any(f["field"] == "best_before" and "unknown date format" in f["reason"] for f in flags))

    def test_sku_mismatch_is_flagged(self):
        flags = run({**GOOD, "sku": "SM-9999"}, GOOD_OCR)
        self.assertIn("sku", fields(flags))


if __name__ == "__main__":
    unittest.main()
