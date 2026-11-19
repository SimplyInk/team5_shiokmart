"""Halal answer for several products: the answer first, from each label's own words (founder reply, 17 Nov, points 1 and 5)."""

import unittest

from shiokmart.verified_facts import LabelFact, LabelLookup, group_halal_answer


def _halal(sku, batch, value, raw, photo):
    return (sku, f"Product {sku}", LabelLookup(facts=[LabelFact(
        batch=batch, value=value, photo_file=photo, decision_id=1, decided_at="2026-11-14T00:00:00",
        rule_version="2026-11-11.6", raw=raw)]))


class HalalAnswer(unittest.TestCase):
    def test_not_certified_and_no_mark_are_reported_in_the_labels_own_words(self):
        text, cited = group_halal_answer([
            _halal("SM-1032", "C2045", "NOT_CERTIFIED", "NOT CERTIFIED HALAL", "label_SM-1032.jpg"),
            _halal("SM-1056", "D2673", "NONE", "No halal certification on label", "label_SM-1056.jpg"),
        ])
        self.assertIn("(SM-1032), batch C2045, read from label_SM-1032.jpg: it is not certified", text)
        self.assertIn("(SM-1056), batch D2673, read from label_SM-1056.jpg: it has no halal mark or statement", text)
        self.assertNotIn("non-halal", text.lower())   # never infer non-halal from a missing mark
        self.assertEqual(len(cited), 2)

    def test_certified_product_says_so(self):
        text, _ = group_halal_answer([_halal("SM-1001", "A1", "CERTIFIED", "Certified - MUIS", "label_SM-1001.jpg")])
        self.assertIn("is halal certified (MUIS mark on the label)", text)

    def test_a_product_with_no_fact_is_named_not_dropped(self):
        text, _ = group_halal_answer([("SM-9", "Product SM-9", LabelLookup())])
        self.assertIn("Product SM-9 (SM-9): no verified halal fact", text)

    def test_the_answer_comes_before_the_disclaimer(self):
        text, _ = group_halal_answer([_halal("SM-1001", "A1", "CERTIFIED", "Certified - MUIS", "label_SM-1001.jpg")])
        self.assertTrue(text.startswith("Halal status, from each product's label:"))


if __name__ == "__main__":
    unittest.main()
