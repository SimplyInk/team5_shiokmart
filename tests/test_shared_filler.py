"""The shared filler list (shiokmart/filler.py) is used by the allergy hand-off check and the product search.

1. No filler word is part of a catalog product name, so removing it can never break a product match.
2. Urgency wording does not stop a plain allergy question from reaching the label answer (TC: FB004).
"""

import unittest

from langchain_core.messages import HumanMessage

from shiokmart.backend import product_query, route
from shiokmart.data import CommerceRepository, SourceError
from shiokmart.filler import SHARED_FILLER


class FillerIsNeverPartOfAName(unittest.TestCase):
    def test_no_filler_word_appears_in_a_catalog_product_name(self):
        try:
            repo = CommerceRepository()
            names = [row["product_name"].lower()
                     for n in range(1001, 1200) for row in repo.products(f"SM-{n}")]
        except SourceError as exc:
            self.skipTest(f"catalog not reachable: {exc}")
        if not names:
            self.skipTest("catalog empty")
        import re
        clashes = {w: [n for n in names if re.search(rf"\b{re.escape(w)}\b", n)] for w in SHARED_FILLER}
        clashes = {w: hits for w, hits in clashes.items() if hits}
        self.assertEqual(clashes, {}, "a filler word is part of a product name")


class UrgencyDoesNotBlockTheLabelAnswer(unittest.TestCase):
    def test_urgency_words_are_dropped_from_the_product_search(self):
        self.assertEqual(product_query("Is there peanut in the granola. Serious allergy pls reply fast"), "granola")

    def test_plain_question_with_urgency_is_not_handed_over(self):
        out = route({"messages": [HumanMessage(content="Is there peanut in the granola. Serious allergy pls reply fast")],
                     "request_id": "t"}, lambda q: [{"sku": "SM-9001", "product_name": "Granola"}])
        self.assertNotEqual(out.get("outcome"), "handoff")
        self.assertEqual(out.get("read_label"), "allergens")


if __name__ == "__main__":
    unittest.main()
