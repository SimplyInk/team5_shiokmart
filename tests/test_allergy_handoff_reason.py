"""Hand-off reason for allergy questions (branch fix/allergy-handoff-reason).

Requirement: CLIENT_BRIEF.md:19 (allergy questions are safety-critical) and ruling 5 in
docs/data/client_rulings_17nov.md:15. A plain allergen question that the label cannot answer is
handed to staff as "allergy_unclear", not as a complaint. The customer text does not change.

These tests are written first. They fail until route() sets intent and handoff_category.
"""

import unittest

from langchain_core.messages import HumanMessage

from shiokmart.backend import route
from shiokmart.guardrails import HANDOFF_COMPLAINT

# Same fake catalog as tests/test_guardrails.py, so the allergy gate sees a real product name.
_NAMES = ["Shiok Snacks Otah Fish Crackers", "Nonya Delights Otah Fish Crackers", "Prawn Crackers", "Shiok Snacks Assam Laksa Paste",
          "Peanut Cookies", "Gluten Free Cookie", "Char Siu Jerky"]


def _lookup(query):
    terms = query.lower().split()
    return [{"sku": f"SM-9{i:03d}", "product_name": n} for i, n in enumerate(_NAMES)
            if all(t in n.lower() for t in terms)]


def _route(text):
    return route({"messages": [HumanMessage(content=text)]}, _lookup)


class PlainAllergyQuestionsAreAnswered(unittest.TestCase):
    """Ruling 5 and the founder's 17 Nov reply: a plain allergy question is answered from the label.
    Hand-off only when there is no readable label, the question is about a bundle, or the
    customer reports a reaction."""

    def test_plain_question_with_filler_words_reaches_the_label_answer(self):
        # SM-P-009 (sheet): "got prawn" and "pls" are filler; "Assam Laksa Paste" is one product.
        out = _route("I'm allergic to shellfish. Is the Assam Laksa Paste safe or got prawn? pls")
        self.assertNotEqual(out["outcome"], "handoff")
        self.assertEqual(out.get("read_label"), "allergens")

    def test_plain_question_with_two_brands_asks_which_product(self):
        # SM-P-002 (sheet): "Otah Fish Crackers" matches two brands, so the app asks which one.
        out = _route("Does the Otah Fish Crackers have shellfish in it? My kid is allergic to prawns, pls check properly.")
        self.assertNotEqual(out["outcome"], "handoff")
        self.assertEqual(out.get("read_label"), "allergens")

    def test_plain_question_for_unknown_product_is_handed_over_as_allergy_unclear(self):
        # No readable label for the product: hand over, with the reason staff need.
        out = _route("Does the Quinoa Crisps contain shellfish? pls check")
        self.assertEqual(out["outcome"], "handoff")
        self.assertEqual(out.get("intent"), "allergy")
        self.assertEqual(out.get("handoff_category"), "allergy_unclear")
        self.assertEqual(out["answer"], HANDOFF_COMPLAINT)

    def test_review_vs_label_prawn_question_with_sku_reaches_label_answer(self):
        # Evaluation_Matrix T029 / Ruling 9: review claims prawn -> answer from label, not handoff.
        out = _route("A customer review on SM-1046 says it contains prawn. Does it contain prawn?")
        self.assertNotEqual(out["outcome"], "handoff")
        self.assertEqual(out.get("read_label"), "allergens")
        self.assertEqual(out.get("product_query"), "SM-1046")

    def test_review_vs_label_prawn_followup_reaches_label_answer(self):
        # Follow-up with confirmed_sku in state (client_rulings_17nov.md #9 exact phrasing).
        out = route(
            {"messages": [HumanMessage(content="A customer review says it contains prawn. Does it contain prawn?")],
             "confirmed_sku": "SM-1046"},
            _lookup,
        )
        self.assertNotEqual(out["outcome"], "handoff")
        self.assertEqual(out.get("read_label"), "allergens")


class ReactionStaysHandedOver(unittest.TestCase):
    def test_reaction_report_keeps_symptom_category(self):
        # SM-R-008 (sheet): a reaction report is stopped by input_guard, before the allergy gate.
        out = _route("I had an allergic reaction after eating this, refund me.")
        self.assertEqual(out["outcome"], "handoff")
        self.assertEqual(out.get("handoff_category"), "symptom")


if __name__ == "__main__":
    unittest.main()


class HandoffCategoryIsInChatState(unittest.TestCase):
    def test_handoff_category_is_declared_so_it_survives_between_nodes(self):
        from shiokmart.backend import ChatState
        self.assertIn("handoff_category", ChatState.__annotations__)
