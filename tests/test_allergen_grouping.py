"""Grouped allergen answers for several products (founder reply, 17 Nov, point 5).

Products share one block only when every printed label line is identical. A different line, or a gap,
must keep the product in its own block, so grouping never hides a difference that matters for an allergy.
"""

import unittest

from shiokmart.verified_facts import LabelFact, LabelGap, LabelLookup, group_allergen_answers

CATS = ("ingredients", "allergens_contains", "allergens_may_contain")


def _fact(batch, raw, photo):
    return LabelFact(batch=batch, value=raw.lower(), photo_file=photo, decision_id=1,
                     decided_at="2026-11-14T00:00:00", rule_version="2026-11-11.6", raw=raw)


def _product(sku, name, batch, photo, contains, may="traces of nuts, sesame and gluten."):
    return (sku, name, {
        "ingredients": LabelLookup(facts=[_fact(batch, "Fish paste (mackerel), tapioca starch", photo)]),
        "allergens_contains": LabelLookup(facts=[_fact(batch, contains, photo)]),
        "allergens_may_contain": LabelLookup(facts=[_fact(batch, may, photo)]),
    })


class GroupingRule(unittest.TestCase):
    def test_identical_lines_are_shown_once_with_each_batch_and_photo(self):
        text, cited = group_allergen_answers([
            _product("SM-1003", "Shiok Snacks Otah Fish Crackers", "D5389", "label_SM-1003.jpg", "fish"),
            _product("SM-1012", "Nonya Delights Otah Fish Crackers", "A9356", "label_SM-1012.jpg", "fish"),
        ])
        self.assertEqual(text.count("Contains: fish"), 1)
        self.assertIn("same label lines", text)
        self.assertIn("(SM-1003), batch D5389, read from label_SM-1003.jpg", text)
        self.assertIn("(SM-1012), batch A9356, read from label_SM-1012.jpg", text)
        self.assertTrue(any("label_SM-1012.jpg" in c for c in cited))

    def test_a_different_contains_line_is_never_merged(self):
        text, _ = group_allergen_answers([
            _product("SM-1003", "Otah A", "D5389", "label_SM-1003.jpg", "fish"),
            _product("SM-9999", "Otah B", "Z1111", "label_SM-9999.jpg", "fish, crustacean"),
        ])
        self.assertIn("Contains: fish\n", text)
        self.assertIn("Contains: fish, crustacean", text)
        self.assertEqual(text.count("Contains:"), 2)

    def test_a_product_with_a_gap_is_listed_as_unanswered_not_hidden(self):
        gap_product = ("SM-9001", "Otah C", {
            "ingredients": LabelLookup(gaps=[LabelGap("B1", "label unreadable", "label_SM-9001.jpg")]),
            "allergens_contains": LabelLookup(gaps=[LabelGap("B1", "label unreadable", "label_SM-9001.jpg")]),
            "allergens_may_contain": LabelLookup(gaps=[LabelGap("B1", "label unreadable", "label_SM-9001.jpg")]),
        })
        text, _ = group_allergen_answers([
            _product("SM-1003", "Otah A", "D5389", "label_SM-1003.jpg", "fish"),
            gap_product,
        ])
        self.assertIn("Otah C (SM-9001): no verified label facts", text)
        self.assertIn("Otah A (SM-1003)", text)

    def test_single_product_has_no_same_lines_heading(self):
        text, _ = group_allergen_answers([_product("SM-1009", "Assam Laksa Paste", "B2134", "label_SM-1009.jpg", "crustacean")])
        self.assertNotIn("same label lines", text)
        self.assertIn("Contains: crustacean", text)


class DirectAnswerFirst(unittest.TestCase):
    def test_shellfish_question_with_no_shellfish_on_the_label_is_answered_first(self):
        text, _ = group_allergen_answers([
            _product("SM-1003", "Otah A", "D5389", "label_SM-1003.jpg", "fish"),
        ], asked="Does the Otah Fish Crackers have shellfish in it? My kid is allergic to prawns")
        self.assertTrue(text.startswith("None of these labels lists shellfish under Contains or May contain."))

    def test_shellfish_listed_under_contains_is_said_plainly(self):
        text, _ = group_allergen_answers([
            _product("SM-1009", "Assam Laksa Paste", "B2134", "label_SM-1009.jpg", "crustacean"),
        ], asked="is there prawn in the Assam laksa paste?")
        self.assertTrue(text.startswith("The label lists prawn under Contains for: Assam Laksa Paste (SM-1009)"))

    def test_spices_are_not_guessed_and_the_limit_is_stated(self):
        p = _product("SM-1003", "Otah A", "D5389", "label_SM-1003.jpg", "fish")
        p[2]["ingredients"] = LabelLookup(facts=[_fact("D5389", "Fish paste, rempah spices", "label_SM-1003.jpg")])
        text, _ = group_allergen_answers([p], asked="does it have shellfish?")
        self.assertIn("without saying what those spices contain", text)
        self.assertNotIn("shrimp", text.lower())

    def test_non_shellfish_question_gets_no_shellfish_lead(self):
        text, _ = group_allergen_answers([
            _product("SM-1003", "Otah A", "D5389", "label_SM-1003.jpg", "fish"),
        ], asked="is there peanut?")
        self.assertNotIn("shellfish", text.split("\n")[0])


class DisclaimerHasSupportHours(unittest.TestCase):
    def test_suitability_note_gives_the_support_channel_and_hours(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        from shiokmart.support_hours import suitability_note
        note = suitability_note(datetime(2026, 11, 19, 10, 0, tzinfo=ZoneInfo("Asia/Singapore")))
        self.assertIn("support@shiokmart.sg", note)
        self.assertIn("Monday to Saturday, 9am to 6pm, closed on public holidays", note)


class EchoesTheWordAsked(unittest.TestCase):
    def test_shrimp_question_gets_shrimp_back(self):
        text, _ = group_allergen_answers([
            _product("SM-1003", "Otah A", "D5389", "label_SM-1003.jpg", "fish"),
        ], asked="Does the Otah Fish Crackers have shrimp in it?")
        self.assertTrue(text.startswith("None of these labels lists shrimp under Contains or May contain."))
        self.assertNotIn("prawn", text.split("\n")[0])


class SpicePhraseIsQuoted(unittest.TestCase):
    def test_the_printed_phrase_is_quoted_not_a_fixed_word(self):
        p = _product("SM-1003", "Otah A", "D5389", "label_SM-1003.jpg", "fish")
        p[2]["ingredients"] = LabelLookup(facts=[_fact("D5389", "Fish paste (mackerel), rempah spices", "label_SM-1003.jpg")])
        text, _ = group_allergen_answers([p], asked="does it have shrimp?")
        self.assertIn("'rempah spices'", text)
        self.assertNotIn("listed only as", text)

    def test_a_different_spice_term_is_quoted_as_printed(self):
        p = _product("SM-9", "Other", "Z1", "label_SM-9.jpg", "fish")
        p[2]["ingredients"] = LabelLookup(facts=[_fact("Z1", "Chilli paste, curry spices", "label_SM-9.jpg")])
        text, _ = group_allergen_answers([p], asked="does it have prawn?")
        self.assertIn("'curry spices'", text)


if __name__ == "__main__":
    unittest.main()


class MolluscsCountAsShellfish(unittest.TestCase):
    """Clams, mussels and the like are shellfish to a customer, even when the label or question uses their own name."""

    def test_clam_on_the_label_is_listed_under_contains_for_a_shellfish_question(self):
        text, _ = group_allergen_answers([
            _product("SM-9010", "Seafood Chowder Base", "C1001", "label_SM-9010.jpg", "clams"),
        ], asked="does it have shellfish?")
        self.assertTrue(text.startswith("The label lists shellfish under Contains for: Seafood Chowder Base (SM-9010)"),
                        text)

    def test_clams_in_the_question_is_echoed_back(self):
        text, _ = group_allergen_answers([
            _product("SM-9010", "Seafood Chowder Base", "C1001", "label_SM-9010.jpg", "clams"),
        ], asked="is there clams in the chowder base?")
        self.assertTrue(text.startswith("The label lists clams under Contains for"), text)

    def test_no_shellfish_claim_when_the_label_only_says_mussels_in_may_contain(self):
        text, _ = group_allergen_answers([
            _product("SM-9011", "Otah B", "C1002", "label_SM-9011.jpg", "fish", may="mussels and sesame."),
        ], asked="does it have shellfish?")
        self.assertTrue(text.startswith("The label lists shellfish only under May contain for: Otah B (SM-9011)"),
                        text)
        self.assertNotIn("None of these labels", text)


class ChatterIsNotProductName(unittest.TestCase):
    def test_a_product_word_is_kept_in_the_search(self):
        from shiokmart.backend import product_query
        self.assertEqual(product_query("what is the expiry date of the granola"), "granola")


class MayContainIsShownWithAContainsProduct(unittest.TestCase):
    def test_a_may_contain_product_is_not_dropped_when_another_product_has_contains(self):
        text, _ = group_allergen_answers([
            _product("SM-9020", "Otah Contains", "E1001", "label_SM-9020.jpg", "prawn"),
            _product("SM-9021", "Otah May", "E1002", "label_SM-9021.jpg", "fish", may="shrimp and sesame."),
        ], asked="is there shrimp in it?")
        self.assertIn("Otah Contains (SM-9020)", text.split("\n")[0])
        self.assertIn("only under May contain for: Otah May (SM-9021)", text.split("\n")[0])
