"""The shared filler list (shiokmart/filler.py) is used by the allergy hand-off check and the product search.

1. No filler word is part of a catalog product name, so removing it can never break a product match.
2. Urgency wording does not stop a plain allergy question from reaching the label answer (TC: FB004).
"""

import unittest

from langchain_core.messages import HumanMessage

from shiokmart.backend import QUERY_CHATTER, product_query, route
from shiokmart.data import CommerceRepository, SourceError
from shiokmart.filler import SHARED_FILLER


class FillerIsNeverPartOfAName(unittest.TestCase):
    def _catalog_names(self) -> list[str]:
        try:
            rows = CommerceRepository()._query("SELECT product_name FROM catalog", ())
        except SourceError as exc:
            self.skipTest(f"catalog not reachable: {exc}")
        names = [row["product_name"].lower() for row in rows]
        if not names:
            self.skipTest("catalog empty")
        return names

    def _assert_no_clash(self, words, label):
        import re
        names = self._catalog_names()
        clashes = {w: [n for n in names if re.search(rf"\b{re.escape(w)}\b", n)] for w in words}
        clashes = {w: hits for w, hits in clashes.items() if hits}
        self.assertEqual(clashes, {}, f"a {label} word is part of a product name")

    def test_no_filler_word_appears_in_a_catalog_product_name(self):
        self._assert_no_clash(SHARED_FILLER, "filler")

    def test_no_query_chatter_word_appears_in_a_catalog_product_name(self):
        # "frozen" is in one product name (Durian Mochi); that product is still found without it.
        self._assert_no_clash(QUERY_CHATTER - {"frozen"}, "query chatter")

    def test_a_product_whose_name_has_a_stripped_word_is_still_found(self):
        self.assertEqual(product_query("do you have frozen durian mochi"), "durian mochi")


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
