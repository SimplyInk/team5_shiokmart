"""Stage 2 rules, from spec section 9. Synthetic label lines modelled on the real OCR text.

Run from the repository root:  python -m unittest scripts.test_stage2
"""

from __future__ import annotations

import sys
import unittest
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "stage2"))
import rules as r  # noqa: E402

CHECK = date(2026, 11, 9)


def L(*texts, conf=90.0):
    return [r.Line(i + 1, t, conf) for i, t in enumerate(texts)]


class Halal(unittest.TestCase):
    def test_mui_mark_is_ai_read_never_pass(self):
        res = r.halal(L("Certified — MUIS"), "Certified — MUIS")
        self.assertEqual(res.status, "ai_read")
        self.assertNotEqual(res.status, "pass")

    def test_mui_variants_all_read(self):
        for t in ("Certified – MUIS", "Certified - MUIS", "Certified → MUIS", "HALAL Certified — MUIS"):
            self.assertEqual(r.halal(L(t), t).status, "ai_read", t)

    def test_non_halal_is_cited_not_passed(self):
        res = r.halal(L("Contains pork - NON HALAL, soy"), "NON HALAL")
        self.assertEqual(res.status, "ai_read")
        self.assertIn("non-halal", res.reason)

    def test_not_certified_is_not_a_halal_finding(self):
        res = r.halal(L("NOT CERTIFIED HALAL"), "NOT CERTIFIED HALAL")
        self.assertEqual(res.status, "ai_read")
        self.assertIn("not certified", res.reason)

    def test_no_wording_is_missing_not_non_halal(self):
        res = r.halal(L("Store in cool dry place"), None)
        self.assertEqual(res.status, "missing")

    def test_model_disagreeing_with_label_is_conflict(self):
        res = r.halal(L("Certified — MUIS"), "NON HALAL")
        self.assertEqual(res.status, "conflict")

    def test_both_mui_and_non_on_label_is_conflict(self):
        res = r.halal(L("Certified — MUIS", "NON HALAL"), None)
        self.assertEqual(res.status, "conflict")

    def test_low_confidence_halal_line(self):
        res = r.halal([r.Line(1, "Certified — MUIS", 40.0)], "Certified — MUIS")
        self.assertEqual(res.status, "low_conf")

    def test_result_cites_the_line(self):
        res = r.halal(L("Store in cool dry place", "Certified — MUIS"), "Certified — MUIS")
        self.assertEqual(res.evidence_line_id, 2)


class Allergens(unittest.TestCase):
    def test_contains_none_is_unchecked_not_pass(self):
        res = r.allergens(L("ALLERGEN INFO: Contains none"), "none", "contains")
        self.assertEqual(res.status, "unchecked")

    def test_missing_may_contain_line_is_missing(self):
        res = r.allergens(L("ALLERGEN INFO: Contains gluten, milk"), "gluten, milk", "may_contain")
        self.assertEqual(res.status, "missing")

    def test_may_contain_agrees_with_model(self):
        lines = L("May contain traces of nuts, sesame and gluten.")
        res = r.allergens(lines, "nuts, sesame, gluten", "may_contain")
        self.assertEqual(res.status, "unchecked")

    def test_contains_disagreement_is_conflict(self):
        res = r.allergens(L("ALLERGEN INFO: Contains gluten, milk, egg"), "gluten, milk", "contains")
        self.assertEqual(res.status, "conflict")

    def test_model_gave_nothing_is_conflict(self):
        res = r.allergens(L("ALLERGEN INFO: Contains gluten"), None, "contains")
        self.assertEqual(res.status, "conflict")


class BestBefore(unittest.TestCase):
    def test_formats_parse(self):
        self.assertEqual(r.parse_best_before("BEST BEFORE: 04 Jul 2027"), ("date", date(2027, 7, 4)))
        self.assertEqual(r.parse_best_before("BEST BEFORE: 04/2027"), ("date", date(2027, 4, 30)))
        self.assertEqual(r.parse_best_before("BEST BEFORE: 22/08/27"), ("date", date(2027, 8, 22)))

    def test_month_year_is_last_day_of_month(self):
        self.assertEqual(r.parse_best_before("06/2027"), ("date", date(2027, 6, 30)))

    def test_day_and_month_both_twelve_or_less_is_ambiguous(self):
        self.assertEqual(r.parse_best_before("BEST BEFORE: 12/01/27"), ("ambiguous", None))

    def test_first_part_above_twelve_is_day(self):
        self.assertEqual(r.parse_best_before("22/08/27"), ("date", date(2027, 8, 22)))

    def test_eight_twenty_six_is_expired_on_nine_november(self):
        res = r.best_before(L("BEST BEFORE: 08/2026"), None, CHECK)
        self.assertEqual(res.status, "expired")

    def test_ambiguous_date_is_ambiguous(self):
        res = r.best_before(L("BEST BEFORE: 12/01/27"), None, CHECK)
        self.assertEqual(res.status, "ambiguous")

    def test_future_date_is_unchecked(self):
        res = r.best_before(L("BEST BEFORE: 04/2027"), None, CHECK)
        self.assertEqual(res.status, "unchecked")

    def test_no_date_is_missing(self):
        res = r.best_before(L("Store in cool dry place"), None, CHECK)
        self.assertEqual(res.status, "missing")

    def test_reference_date_changes_the_answer(self):
        lines = L("BEST BEFORE: 04/2027")
        self.assertEqual(r.best_before(lines, None, date(2027, 4, 1)).status, "unchecked")
        self.assertEqual(r.best_before(lines, None, date(2027, 5, 1)).status, "expired")


class Storage(unittest.TestCase):
    def test_statement_sets_category(self):
        res = r.storage(L("Store in cool dry place"), "Store in cool dry place", "Test Product")
        self.assertEqual(res.status, "unchecked")
        self.assertIn("ambient", res.reason)

    def test_frozen_and_chilled_statements(self):
        self.assertIn("frozen", r.storage(L("Keep frozen -18°C"), None, None).reason)
        self.assertIn("chilled", r.storage(L("Keep refrigerated 0-4°C"), None, None).reason)

    def test_name_never_sets_category(self):
        res = r.storage(L("Store in cool dry place"), None, "Frozen Dumplings")
        self.assertEqual(res.status, "conflict")  # the name contradicts the statement; it does not set it
        self.assertIn("ambient", res.reason)

    def test_sm_1014_name_frozen_statement_refrigerated_is_conflict(self):
        lines = L("Nonya Delights Durian Mochi (6pc, frozen)", "Keep refrigerated 0-4°C")
        res = r.storage(lines, "Keep refrigerated 0-4°C", "Nonya Delights Durian Mochi (6pc, frozen)")
        self.assertEqual(res.status, "conflict")

    def test_no_statement_is_missing(self):
        res = r.storage(L("Nonya Delights Durian Mochi (6pc, frozen)"), None, "Nonya Delights Durian Mochi (6pc, frozen)")
        self.assertEqual(res.status, "missing")

    def test_two_statements_disagreeing_is_conflict(self):
        res = r.storage(L("Store in cool dry place", "Keep frozen -18°C"), None, None)
        self.assertEqual(res.status, "conflict")

    def test_model_disagreeing_is_conflict(self):
        res = r.storage(L("Keep frozen -18°C"), "Store in cool dry place", None)
        self.assertEqual(res.status, "conflict")


class Ingredients(unittest.TestCase):
    def test_agreeing_readings_are_unchecked_not_pass(self):
        res = r.ingredients(L("INGREDIENTS: chilli, shallot, palm oil"), "chilli, shallot, palm oil")
        self.assertEqual(res.status, "unchecked")

    def test_differing_readings_are_conflict(self):
        res = r.ingredients(L("INGREDIENTS: chilli, shallot, palm oil"), "chilli, sugar, salt")
        self.assertEqual(res.status, "conflict")

    def test_no_line_is_missing(self):
        self.assertEqual(r.ingredients(L("Store in cool dry place"), "x").status, "missing")


class Standard(unittest.TestCase):
    def test_name_found_in_label_is_pass(self):
        res = r.product_name(L("Shiok Snacks Char Siu Jerky (SM-1010)"), "Shiok Snacks Char Siu Jerky (SM-1010)")
        self.assertEqual(res.status, "pass")

    def test_name_not_found_is_conflict(self):
        res = r.product_name(L("Something else"), "Shiok Snacks Char Siu Jerky")
        self.assertEqual(res.status, "conflict")

    def test_sku_mismatch_is_conflict(self):
        self.assertEqual(r.sku("not_in_filename", "SM-1052").status, "conflict")

    def test_sku_match_is_pass(self):
        self.assertEqual(r.sku("ok", "SM-1001").status, "pass")


class Queue(unittest.TestCase):
    def test_safety_field_never_leaves_the_queue_without_a_check(self):
        res = r.Result("halal", "safety", "unchecked", "x")
        self.assertTrue(r.needs_attention(res, cleared=False))
        self.assertFalse(r.needs_attention(res, cleared=True))

    def test_hard_status_stays_even_when_cleared(self):
        res = r.Result("best_before", "safety", "expired", "x")
        self.assertTrue(r.needs_attention(res, cleared=True))

    def test_standard_pass_is_not_in_queue(self):
        self.assertFalse(r.needs_attention(r.Result("sku", "standard", "pass", "x"), cleared=False))


class Regressions(unittest.TestCase):
    """Found by the first run on the 64 real labels."""

    def test_non_halal_and_not_certified_together_is_not_a_conflict(self):
        res = r.halal(L("ALLERGEN INFO: Contains pork - NON HALAL, soy", "NOT CERTIFIED HALAL"), "NON HALAL")
        self.assertNotEqual(res.status, "conflict")
        self.assertEqual(res.status, "ai_read")

    def test_mark_with_negative_statement_is_conflict(self):
        res = r.halal(L("Certified — MUIS", "NOT CERTIFIED HALAL"), None)
        self.assertEqual(res.status, "conflict")

    def test_model_contains_prefix_is_ignored(self):
        lines = L("ALLERGEN INFO: Contains gluten, crustacean")
        res = r.allergens(lines, "contains gluten, crustacean", "contains")
        self.assertEqual(res.status, "unchecked")

    def test_model_may_contain_prefix_is_ignored(self):
        lines = L("May contain traces of nuts, sesame and gluten.")
        res = r.allergens(lines, "may contain nuts, sesame, gluten", "may_contain")
        self.assertEqual(res.status, "unchecked")

    def test_full_stop_separated_items(self):
        lines = L("May contain traces of nuts. sesame and gluten.")
        res = r.allergens(lines, "nuts, sesame, gluten", "may_contain")
        self.assertEqual(res.status, "unchecked")

    def test_ocr_misread_letter_is_a_conflict_for_a_person(self):
        lines = L("May contain traces of nuts, sesarne and gluten.")
        res = r.allergens(lines, "nuts, sesame, gluten", "may_contain")
        self.assertEqual(res.status, "conflict")

    def test_real_difference_still_conflicts(self):
        res = r.allergens(L("ALLERGEN INFO: Contains gluten, milk, egg"), "gluten, milk", "contains")
        self.assertEqual(res.status, "conflict")

    def test_contains_none_with_model_contains_none(self):
        res = r.allergens(L("ALLERGEN INFO: Contains none"), "contains none", "contains")
        self.assertEqual(res.status, "unchecked")

    def test_ingredients_list_continues_over_lines(self):
        lines = L("INGREDIENTS:",
                  "Pork, sugar, soy sauce (soybean, wheat), fish sauce,",
                  "spices",
                  "ALLERGEN INFO: Contains pork - NON HALAL, soy, gluten, fish")
        res = r.ingredients(lines, "Pork, sugar, soy sauce (soybean, wheat), fish sauce, spices")
        self.assertEqual(res.status, "unchecked")
        self.assertNotIn("contains", res.ocr_value.lower())


class OcrMisreads(unittest.TestCase):
    def test_mui_mark_with_ocr_misread_is_still_found(self):
        for t in ("Certified — murs", "Certified — MuUIS", "Certified ~ MUIS"):
            self.assertEqual(r.halal(L(t), None).status, "ai_read", t)

    def test_net_weight_ignores_spacing(self):
        res = r.net_weight(L("NET WEIGHT: 100 g"), "100g")
        self.assertEqual(res.status, "pass")

    def test_batch_misread_is_a_conflict_for_a_person(self):
        res = r.batch(L("BATCH: 01624 | SKU SM-1011"), "D1624")
        self.assertEqual(res.status, "conflict")


if __name__ == "__main__":
    unittest.main()
