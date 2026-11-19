"""Option A routing fixes (branch fix/allergy-routing-option-a), from docs/review/CHATBOT_ROUTING_ARCHITECTURE_ANALYSIS.md.

1. "order" used as a verb about buying is a product question when no order or consignment ID is given
   (TC-SM-P-003; sheet Q2 "Thinking to order the frozen pineapple tart balls ...").
2. Conversational filler is removed from the product name used for the search.
"""

import unittest

from langchain_core.messages import HumanMessage

from shiokmart.backend import product_query, route


def _lookup(query):
    return []


def _route(text):
    return route({"messages": [HumanMessage(content=text)], "request_id": "t"}, _lookup)


class PreOrderIsAProductQuestion(unittest.TestCase):
    def test_thinking_to_order_frozen_tart_balls_is_a_product_question(self):
        out = _route("Thinking to order the frozen pineapple tart balls for a party next month. what's the expiry date ah?")
        self.assertEqual(out.get("intent"), "product")
        self.assertNotIn("order ID", out.get("answer", ""))

    def test_if_i_order_the_laksa_paste_is_a_product_question(self):
        out = _route("if I order the laksa paste today what is the best before on the one I get")
        self.assertEqual(out.get("intent"), "product")

    def test_i_want_to_order_a_product_with_a_sku_is_a_product_question(self):
        out = _route("I want to order the SM-1001 laksa noodles, is it halal?")
        self.assertEqual(out.get("intent"), "product")


class RealOrderEnquiriesStillGoToOrders(unittest.TestCase):
    def test_my_order_with_an_id_is_an_order_enquiry(self):
        out = _route("where is my order 90004?")
        self.assertEqual(out.get("intent"), "order")
        self.assertEqual(out.get("order_id"), 90004)

    def test_my_order_without_an_id_still_asks_for_one(self):
        out = _route("where is my order?")
        self.assertEqual(out.get("intent"), "order")
        self.assertEqual(out.get("outcome"), "clarification")


class ProductQueryDropsFiller(unittest.TestCase):
    def test_tart_balls_question_leaves_only_the_product_name(self):
        # Storage words ("frozen") are not in this product name, so they are dropped from the search.
        self.assertEqual(
            product_query("Thinking to order the frozen pineapple tart balls for a party next month. what's the expiry date ah?"),
            "pineapple tart balls")

    def test_allergen_word_that_is_part_of_a_name_is_kept(self):
        # Regression: "Prawn Crackers" must keep "prawn" (tests/test_conversation.py).
        self.assertIn("prawn", product_query("Do the prawn crackers contain shellfish?").lower())


if __name__ == "__main__":
    unittest.main()
