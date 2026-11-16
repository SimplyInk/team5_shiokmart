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



class IngredientsHeader(unittest.TestCase):
    """SM-1006: the 'INGREDIENTS:' header read at 38% on its own line; the list itself reads at 93-95%.
    The header word must not make the whole list low confidence (added 11 Nov 2026)."""

    def lines(self, header_conf):
        return [r.Line(1, "INGREDIENTS:", header_conf, ((("INGREDIENTS:", header_conf),))),
                r.Line(2, "Salt, garlic, pandan", 93.0, (("Salt,", 93.0), ("garlic,", 94.0), ("pandan", 93.0))),
                r.Line(3, "extract", 95.0, (("extract", 95.0),)),
                r.Line(4, "ALLERGEN INFO: Contains none", 96.0, (("ALLERGEN", 96.0),))]

    def test_low_header_word_does_not_flag_the_list(self):
        res = r.ingredients(self.lines(38.0), "Salt, garlic, pandan extract")
        self.assertEqual(res.status, "unchecked")  # safety field, readings agree: needs a person, not low_conf
        self.assertEqual(res.reason, "readings agree")
        self.assertEqual(res.lowest_conf, 93.0)

    def test_low_word_in_the_list_still_flags_it(self):
        lines = self.lines(38.0)
        lines[2] = r.Line(3, "extract", 45.0, (("extract", 45.0),))
        res = r.ingredients(lines, "Salt, garlic, pandan extract")
        self.assertEqual(res.status, "low_conf")
        self.assertEqual(res.evidence_line_id, 1)

    def test_list_citation_points_at_the_header_line(self):
        res = r.ingredients(self.lines(38.0), "Salt, garlic, pandan extract")
        self.assertEqual(res.evidence_line_id, 1)



class BatchHeader(unittest.TestCase):
    """SM-1004: 'BATCH:' and the SKU read low; the batch code itself reads high. Only the code counts (11 Nov 2026)."""

    def test_low_label_word_and_sku_do_not_flag_the_batch(self):
        line = r.Line(1, "BATCH: A5196 | SKU ‘SM-1004", 40.0,
                      (("BATCH:", 45.0), ("A5196", 94.0), ("|", 90.0), ("SKU", 50.0), ("‘SM-1004", 38.0)))
        res = r.batch([line], "A5196")
        self.assertEqual(res.status, "pass")  # a clean standard field passes
        self.assertEqual(res.lowest_conf, 94.0)

    def test_low_word_in_the_batch_code_still_flags_it(self):
        line = r.Line(1, "BATCH: A5196", 40.0, (("BATCH:", 94.0), ("A5196", 40.0)))
        self.assertEqual(r.batch([line], "A5196").status, "low_conf")


class Taxonomy(unittest.TestCase):
    """The controlled allergen list (scripts/stage2/taxonomy/allergens.yaml)."""

    def test_seafood_covers_fish_crustacean_and_mollusc_terms(self):
        seafood = r.VC.expand("seafood")
        self.assertIn("salmon", seafood)
        self.assertIn("prawn", seafood)
        self.assertIn("clam", seafood)

    def test_terms_are_known_to_the_checks(self):
        self.assertEqual(r.VC.check_words("clams, prawns, salmon", r.VC.ALLERGEN_TERMS), [])

    def test_a_child_term_maps_to_its_own_category_not_the_parent(self):
        self.assertEqual(r.VC.ALLERGEN_CATEGORY["salmon"], "fish")
        self.assertEqual(r.VC.ALLERGEN_CATEGORY["seafood"], "seafood")

    def test_a_cycle_is_refused(self):
        cats = {"a": {"terms": set(), "children": ["b"], "source": "s"},
                "b": {"terms": set(), "children": ["a"], "source": "s"}}
        with self.assertRaises(ValueError):
            r.VC.expand("a", cats)

    def test_category_without_source_is_refused(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "t.yaml"
            f.write_text("categories:\n  x:\n    terms: [a]\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                r.VC.load_taxonomy(f)

    def test_unknown_child_is_refused(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "t.yaml"
            f.write_text("categories:\n  x:\n    source: s\n    children: [nope]\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                r.VC.load_taxonomy(f)


class DigitsForLetters(unittest.TestCase):
    """OCR reads 'gg' as '99' and 'g' as '9', like 'rn' for 'm' (11 Nov 2026)."""

    def test_a_number_in_a_word_list_is_flagged(self):
        flags = r.VC.check_words("Wheat flour, kaya (coconut, 99, sugar)", r.VC.BASE_VOCAB)
        self.assertTrue(any(f.startswith("probable misread: 99") for f in flags), flags)

    def test_a_known_word_is_not_flagged(self):
        flags = r.VC.check_words("eggs", r.VC.BASE_VOCAB)
        self.assertEqual(flags, [])


class IngredientsOneWrongWord(unittest.TestCase):
    """SM-1053: the label says 'coconut, egg, sugar'; OCR reads 'egg' as '99'. Not 'readings agree' (11 Nov 2026)."""

    def test_a_misread_number_in_a_long_list_is_a_disagreement(self):
        lines = [r.Line(1, "INGREDIENTS:", 90.0, ()),
                 r.Line(2, "Wheat flour, butter (milk), kaya (coconut, 99, sugar, pandan), salt", 90.0, ())]
        res = r.ingredients(lines, "Wheat flour, butter (milk), kaya (coconut, egg, sugar, pandan), salt",
                            vocab=r.VC.BASE_VOCAB)
        self.assertEqual(res.status, "conflict")
        self.assertIn("99", res.reason)
        self.assertIn("egg", res.reason)


class WordCheck(unittest.TestCase):
    """Vocabulary flags (added 11 Nov 2026). Flags only: a probable misread is a conflict, an unknown word
    needs a person (low_conf). Nothing is corrected."""

    def test_misread_allergen_is_a_conflict(self):
        lines = L("May contain traces of nuts, sesarne and gluten.")
        res = r.allergens(lines, "May contain traces of nuts, sesame and gluten.", "may_contain")
        self.assertEqual(res.status, "conflict")
        self.assertIn("sesarne", res.reason)

    def test_known_allergens_are_clean(self):
        res = r.allergens(L("ALLERGEN INFO: Contains milk"), "milk", "contains")
        self.assertIn(res.status, ("unchecked", "pass"))

    def test_rn_for_m_is_named_as_the_cause(self):
        flags = r.VC.check_words("traces of nuts, sesarne and gluten", r.VC.ALLERGEN_TERMS)
        self.assertEqual(flags, ["probable misread: sesarne (reads as sesame: OCR rn read for m)"])

    def test_halal_words_on_the_allergen_line_are_not_allergen_flags(self):
        res = r.allergens(L("ALLERGEN INFO: Contains none NON HALAL"), "none", "contains")
        self.assertNotIn("unrecognised", res.reason)

    def test_unknown_ingredient_word_needs_a_person(self):
        lines = [r.Line(1, "INGREDIENTS:", 90.0, ()), r.Line(2, "Wheat flour, zorbleflax", 90.0, ())]
        res = r.ingredients(lines, "Wheat flour, zorbleflax", vocab=r.VC.BASE_VOCAB)
        self.assertEqual(res.status, "low_conf")
        self.assertIn("zorbleflax", res.reason)

    def test_misread_ingredient_word_is_a_conflict(self):
        lines = [r.Line(1, "INGREDIENTS:", 90.0, ()), r.Line(2, "Wheat flour, gIucose", 90.0, ())]
        res = r.ingredients(lines, "Wheat flour, glucose", vocab=r.VC.BASE_VOCAB)
        self.assertEqual(res.status, "conflict")

if __name__ == "__main__":
    unittest.main()
