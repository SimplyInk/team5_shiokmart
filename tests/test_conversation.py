import os
import sqlite3
import tempfile
import unittest
import uuid
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from langgraph.checkpoint.sqlite import SqliteSaver

from shiokmart.backend import answer_more_topics, build_chatbot, safe_message
from shiokmart.data import SourceError
from shiokmart.tools import EnquiryTools, ToolResult
from tests.conftest import FakeRepository, sources_in


class ConversationEvals(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)
        self.repo = FakeRepository()
        self.tools = EnquiryTools(self.repo, sources_in(self.path))
        self.conn = sqlite3.connect(self.path / "state.sqlite", check_same_thread=False)
        self.addCleanup(self.conn.close)
        self.graph = build_chatbot(SqliteSaver(self.conn), self.tools)
        self.config = {"configurable": {"thread_id": str(uuid.uuid4())}}
        self.trace = patch("shiokmart.backend.record_trace")
        self.trace_mock = self.trace.start()
        self.addCleanup(self.trace.stop)
        self.env_patch = patch.dict(os.environ, {"ENABLE_LLM_ROUTING": "false"})
        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)

    def turn(self, text):
        return self.graph.invoke({"messages": [safe_message(text)]}, self.config)

    def test_full_label_answer_shows_the_ingredients_line_once(self):
        answer = self.turn("Show me the label of SM-1001")["answer"]
        self.assertEqual(answer.count("Ingredients:"), 1)
        self.assertIn("Contains:", answer)

    def test_allergen_answer_has_the_ingredients_line_photo_and_batch(self):
        answer = self.turn("Does SM-1001 contain shellfish?")["answer"]
        self.assertIn("Ingredients:", answer)
        self.assertLess(answer.index("Ingredients:"), answer.index("Contains:"))
        self.assertIn("Read from the label photo label_SM-1001.jpg (batch ", answer)
        self.assertIn("Please check the pack you received, as batches change.", answer)

    def test_allergy_followup_reuses_the_confirmed_product(self):
        self.assertIn(self.turn("Is SM-1001 halal?")["outcome"], {"found", "undetermined"})
        answer = self.turn("Does it contain peanuts?")["answer"]
        self.assertIn("May contain", answer)
        self.assertIn("check the pack you received", answer)
        self.assertNotIn("can't confirm", answer)  # a plain question gets no safety judgement note

    def test_allergy_suitability_question_gets_label_facts_and_the_note(self):
        self.assertIn(self.turn("Is SM-1001 halal?")["outcome"], {"found", "undetermined"})
        answer = self.turn("I have a nut allergy, is it safe for me?")["answer"]
        self.assertIn("May contain", answer)
        self.assertIn("can't confirm", answer)
        self.assertNotIn("manual review", answer)

    def test_allergy_note_survives_picking_from_a_list(self):
        for sku, name in (("SM-1003", "Shiok Snacks Otah Fish Crackers"),
                          ("SM-1012", "Nonya Delights Otah Fish Crackers")):
            self.repo.product_rows.append({**self.repo.product_rows[0], "sku": sku, "product_name": name})
        listed = self.turn("I have a shellfish allergy, can I eat otah fish cracker?")
        self.assertEqual(listed["outcome"], "found")  # founder reply, point 5: label lines for every match
        self.assertIn("Contains:", listed["answer"])
        self.assertIn("can't confirm", listed["answer"])

    def test_allergens_come_first_in_a_compound_question(self):
        answer = self.turn("Is SM-1001 halal and does it contain peanuts?")["answer"]
        self.assertIn("Contains:", answer)
        self.assertIn("Halal:", answer)
        self.assertLess(answer.index("Contains:"), answer.index("Halal:"))

    def test_price_question_with_gluten_free_in_the_name_is_not_an_allergy_answer(self):
        self.repo.product_rows.append({
            **self.repo.product_rows[0], "sku": "SM-1099", "product_name": "Gluten Free Cookie"
        })
        answer = self.turn("How much is the gluten free cookie?")["answer"]
        self.assertIn("Price", answer)
        self.assertNotIn("can't confirm", answer)
        self.assertNotIn("Contains:", answer)

    def test_price_question_with_an_allergen_word_gets_the_price(self):
        self.repo.product_rows.append({
            **self.repo.product_rows[0], "sku": "SM-1098", "product_name": "Peanut Cookies"
        })
        answer = self.turn("How much are the peanut cookies?")["answer"]
        self.assertIn("Price", answer)
        self.assertNotIn("Contains:", answer)

    def test_allergen_word_in_the_product_name_is_kept_when_searching(self):
        self.repo.product_rows.append({
            **self.repo.product_rows[0], "sku": "SM-1001", "product_name": "Prawn Crackers"})
        self.repo.product_rows.append({
            **self.repo.product_rows[0], "sku": "SM-1012", "product_name": "Otah Fish Crackers"})
        answer = self.turn("Do the prawn crackers contain shellfish?")["answer"]
        self.assertIn("(SM-1001)", answer)
        self.assertNotIn("Otah", answer)
        self.assertIn("may still be present", answer)

    def test_allergy_question_about_something_else_does_not_reuse_the_confirmed_product(self):
        self.assertIn(self.turn("Is SM-1001 halal?")["outcome"], {"found", "undetermined"})
        for question in ("Do eggs contain milk?", "Is milk okay for someone with lactose intolerance?"):
            with self.subTest(question=question):
                self.assertNotIn("Contains:", self.turn(question)["answer"])

    def test_allergy_note_does_not_leak_into_the_next_question(self):
        for sku, name in (("SM-1003", "Shiok Snacks Otah Fish Crackers"),
                          ("SM-1012", "Nonya Delights Otah Fish Crackers")):
            self.repo.product_rows.append({**self.repo.product_rows[0], "sku": sku, "product_name": name})
        self.assertEqual(self.turn("I have a shellfish allergy, can I eat otah fish cracker?")["outcome"], "found")
        answer = self.turn("What is the price of SM-1012?")["answer"]
        self.assertNotIn("can't confirm", answer)

    def test_how_much_follow_up_reuses_the_confirmed_product(self):
        self.assertIn(self.turn("Is SM-1001 halal?")["outcome"], {"found", "undetermined"})
        answer = self.turn("How much is it?")["answer"]
        self.assertIn("Price", answer)

    def test_allergy_question_without_a_product_asks_which_one(self):
        result = self.turn("Is it safe for a peanut allergy?")
        self.assertEqual(result["outcome"], "clarification")
        self.assertIn("Which product do you mean", result["answer"])
        self.assertFalse(self.repo.calls)

    def test_symptom_report_after_a_product_is_still_handed_off(self):
        self.assertIn(self.turn("Is SM-1001 halal?")["outcome"], {"found", "undetermined"})
        result = self.turn("I'm allergic and my lips tingled after eating it")
        self.assertEqual(result["outcome"], "handoff")
        self.assertIn("medical help", result["answer"])

    def test_single_match_then_followup_fresh_lookup(self):
        self.assertEqual(self.turn("Demo Snack")["outcome"], "found")
        self.repo.product_rows[0]["unit_price"] = "4.25"
        result = self.turn("what is the price?")
        self.assertIn("SGD 4.25", result["answer"])
        self.assertEqual(self.repo.calls[-1], ("products", "SM-1001"))

    def test_restart_restores_context(self):
        self.turn("Demo Snack")
        self.conn.close()
        restored = sqlite3.connect(self.path / "state.sqlite", check_same_thread=False)
        self.addCleanup(restored.close)
        graph = build_chatbot(SqliteSaver(restored), self.tools)
        result = graph.invoke({"messages": [safe_message("what is the price?")]}, self.config)
        self.assertEqual(result["outcome"], "found")
        self.assertEqual(result["confirmed_sku"], "SM-1001")

    def test_several_matches_pick_by_sku(self):
        self.repo.product_rows.append({**self.repo.product_rows[0], "sku": "SM-1002"})
        self.assertEqual(self.turn("Demo Snack")["outcome"], "ambiguous")
        self.repo.product_rows = self.repo.product_rows[1:]  # the fake ignores the query
        result = self.turn("SM-1002")
        self.assertEqual(result["outcome"], "found")
        self.assertEqual(self.repo.calls[-1], ("products", "SM-1002"))

    def test_order_refund_followup(self):
        self.turn("Order 100208")
        result = self.turn("and my refund?")
        self.assertEqual(result["intent"], "refund")
        self.assertIn(("refunds", 100208), self.repo.calls)

    def test_refusal_never_calls_tool(self):
        result = self.turn("Submit a refund for order 100208")
        self.assertEqual(result["outcome"], "refused")
        self.assertFalse(self.repo.calls)

    def test_safety_never_calls_tool(self):
        self.assertEqual(self.turn("I got a rash after eating this")["outcome"], "handoff")
        self.assertFalse(self.repo.calls)

    def test_dependency_failure_survives_next_turn(self):
        with patch.object(self.repo, "order", side_effect=SourceError("MySQL unavailable")):
            result = self.turn("order 100208")
        self.assertEqual(result["outcome"], "unavailable")
        self.assertEqual(self.turn("order 100208")["outcome"], "found")

    def test_ambiguous_order_ids(self):
        self.assertEqual(self.turn("order 100208 or 100209")["outcome"], "clarification")
        self.assertFalse(self.repo.calls)

    def test_persisted_phone_redacted(self):
        result = self.turn("My phone is 81234567")
        self.assertNotIn("81234567", str(result["messages"]))

    def test_persisted_nric_redacted(self):
        result = self.turn("My NRIC is S1234567A, what is the price of SM-1001?")
        self.assertNotIn("S1234567A", str(result["messages"]))
        self.assertIn("*****567A", str(result["messages"]))

    def test_trace_written_for_refusal(self):
        self.turn("Cancel order 100208")
        self.trace_mock.assert_called_once()

    def test_separate_threads(self):
        self.turn("Demo Snack")
        config = {"configurable": {"thread_id": str(uuid.uuid4())}}
        result = self.graph.invoke({"messages": [safe_message("what is the price?")]}, config)
        self.assertEqual(result["outcome"], "clarification")

    def test_missing_identifier_preserves_enquiry_intent(self):
        self.assertEqual(self.turn("refund status")["outcome"], "clarification")
        result = self.turn("100208")
        self.assertEqual(result["intent"], "refund")

    def test_refund_without_order_explains_policy_without_database_lookup(self):
        """REF003/REF004: missing IDs do not prevent grounded policy guidance."""
        result = self.turn("My chilled item spoiled. I have a photo. Can I get a refund?")
        self.assertEqual(result["outcome"], "eligible")
        self.assertEqual(result["tool_name"], "refund_policy_tool")
        self.assertIn("qualifies under clause 1", result["answer"])
        self.assertIn("24 hours with a photo", result["answer"])
        self.assertIn("sha256", result["answer"])
        self.assertFalse(self.repo.calls)
        self.assertIsNone(result["order_id"])
        self.assertNotIn("Pending Review", result["answer"])

    def test_wrong_item_without_order_id_qualifies_under_clause_3(self):
        """T082 (B11): wrong-item complaint without order ID routes to clause 3 policy."""
        result = self.turn("received the otah crackers but I ordered chilli crab crackers. what now")
        self.assertEqual(result["outcome"], "eligible")
        self.assertEqual(result["tool_name"], "refund_policy_tool")
        self.assertIn("qualifies under clause 3", result["answer"])
        self.assertIn("5 to 7 working days", result["answer"])
        self.assertFalse(self.repo.calls)

    def test_refund_without_order_reports_missing_policy(self):
        """Policy guidance must not invent rules when the policy cannot be read."""
        self.tools.sources.config.policy_file.unlink()
        result = self.turn("Can I return a spoiled frozen item?")
        self.assertEqual(result["outcome"], "unavailable")
        self.assertIn("couldn't check the refund policy", result["answer"])
        self.assertNotIn("24h", result["answer"])
        self.assertFalse(self.repo.calls)

    def test_explicit_return_keeps_delivery_conflict_and_actual_refund_status(self):
        """T021/REF001: complaint wording cannot bypass source verification."""
        self.repo.order_row["status"] = "CANCELLED"
        result = self.turn("Can I return order 100208? It is unopened.")
        self.assertEqual(result["outcome"], "undetermined")
        self.assertIn("statuses conflict", result["answer"])
        self.assertIn("No refund record", result["answer"])
        self.assertNotIn("Pending Review", result["answer"])
        self.assertIn("Policy reference (draft", result["answer"])

    def test_consignment_then_refund_keeps_resolved_order(self):
        self.turn("Track SG1234567890")
        result = self.turn("and the refund?")
        self.assertEqual(result["intent"], "refund")
        self.assertNotEqual(result["outcome"], "clarification")

    def test_d1_followup_reuses_confirmed_sku(self):
        followups = [
            "And how should I store it?",
            "And is it halal?",
            "And what about its price?",
            "Also, is it in stock?",
            "What's the price?",
            "Is it halal pls?",
            "Price in sgd?",
            "What is the weight in kg?",
            "Is it in stock today?",
            "Does it have stock?",
            "How many in stock?",
            "Any reviews?",
            "What is the halal status?",
        ]
        for query in followups:
            with self.subTest(query=query):
                self.setUp()
                self.repo.product_rows.append({
                    **self.repo.product_rows[0], "sku": "SM-1053", "product_name": "Pandan Kaya Cookies"
                })
                self.assertEqual(self.turn("Demo Snack")["outcome"], "found")
                result = self.turn(query)
                self.assertIn(result["outcome"], {"found", "undetermined"})
                self.assertEqual(self.repo.calls[-1], ("products", "SM-1001"))

    def test_confirmed_sku_not_reused_for_unrelated_or_missing_product(self):
        self.assertIn(self.turn("Is SM-1001 halal?")["outcome"], {"found", "undetermined"})
        weather = self.turn("What's the weather today?")
        self.assertNotIn("SM-1001", weather["answer"])
        self.assertNotIn("SGD", weather["answer"])

        self.setUp()
        self.assertIn(self.turn("Is SM-1001 halal?")["outcome"], {"found", "undetermined"})
        ice_cream = self.turn("How much is ice cream?")
        self.assertIn("couldn't find that product", ice_cream["answer"])
        self.assertNotIn("SGD 3.50", ice_cream["answer"])

    def test_d1b_compound_topics_answers_both(self):
        result = self.turn("Is SM-1001 halal and how should I store it?")
        answer = result["answer"]
        self.assertIn(result["outcome"], {"found", "undetermined"})
        self.assertIn("Halal:", answer)
        self.assertIn("Storage:", answer)
        self.assertNotIn("Would you also like", answer)
        self.assertEqual(answer.count("(SM-1001)"), 1)  # the product title appears once
        self.assertEqual(answer.count("Sources:"), 1)

    def test_d1b_second_topic_failure_is_shown_not_dropped(self):
        real = self.tools.product_enquiry_tool

        def flaky(query, confirmed=False, read_label="", customer_text=""):
            if read_label == "storage":
                raise SourceError("I couldn't check the storage advice right now.")
            return real(query, confirmed, read_label, customer_text=customer_text)

        with patch.object(self.tools, "product_enquiry_tool", side_effect=flaky):
            answer = self.turn("Is SM-1001 halal and how should I store it?")["answer"]
        self.assertIn("Halal:", answer)
        self.assertIn("couldn't check the storage advice", answer)

    def test_d1b_three_topics_are_all_answered(self):
        answer = self.turn("Is SM-1001 halal, how should I store it and when does it expire?")["answer"]
        for heading in ("Halal:", "Storage:", "Best before:"):
            with self.subTest(heading=heading):
                self.assertIn(heading, answer)
        self.assertEqual(answer.count("Sources:"), 1)

    def test_d1b_repeated_note_is_shown_once_at_the_end(self):
        note = "Note: this label is for SM-1011, matched by name only."

        class Twin:
            def product_enquiry_tool(self, query, confirmed, topic, customer_text=""):
                return ToolResult("found", f"Demo (SMX-672)\nStorage:\n- dry\n{note}", ["b"], sku="SMX-672")

        first = ToolResult("found", f"Demo (SMX-672)\nHalal:\n- ok\n{note}", ["a"], sku="SMX-672")
        state = {"messages": [safe_message("halal and storage")], "product_query": "SMX-672"}
        merged = answer_more_topics(Twin(), state, first, ["storage"])
        self.assertEqual(merged.answer.count(note), 1)
        self.assertTrue(merged.answer.endswith(note))
        self.assertEqual(merged.answer.count("(SMX-672)"), 1)
        self.assertEqual(merged.sources, ["a", "b"])

    def test_d1b_outcome_is_undetermined_when_a_topic_has_no_answer(self):
        class Empty:
            def product_enquiry_tool(self, query, confirmed, topic, customer_text=""):
                return ToolResult("not_found", "Demo (SM-1001)\nNo stock record was found.", [], sku="SM-1001")

        first = ToolResult("found", "Demo (SM-1001)\nHalal:\n- ok", ["a"], sku="SM-1001")
        state = {"messages": [safe_message("halal and stock")], "product_query": "SM-1001"}
        merged = answer_more_topics(Empty(), state, first, ["stock"])
        self.assertEqual(merged.outcome, "undetermined")
        self.assertIn("No stock record was found.", merged.answer)

    def test_other_product_with_a_topic_word_is_not_answered_as_the_confirmed_one(self):
        self.assertIn(self.turn("Is SM-1001 halal?")["outcome"], {"found", "undetermined"})
        for query in ["How much is ice cream and is it halal?", "What's the weather today and is it halal?"]:
            with self.subTest(query=query):
                answer = self.turn(query)["answer"]
                self.assertNotIn("SM-1001", answer)
                self.assertNotIn("SGD", answer)

    def test_d1b_every_joiner_gives_both_answers(self):
        for question in ["Is SM-1001 halal plus how should I store it?",
                         "Is SM-1001 halal, how should I store it?",
                         "Is SM-1001 halal as well as how should I store it?",
                         "Is SM-1001 halal and also how should I store it?",
                         "Is SM-1001 halal then how should I store it?"]:
            with self.subTest(question=question):
                self.setUp()
                answer = self.turn(question)["answer"]
                self.assertIn("Halal:", answer)
                self.assertIn("Storage:", answer)

    def test_d1b_no_extra_lookup_when_first_lookup_has_no_answer(self):
        cases = {
            "no product found": ToolResult("undetermined", "I couldn't find batch Z9999.", []),
            "no match": ToolResult("not_found", "No catalog match.", [], sku="SM-1001"),
            "candidates": ToolResult("clarification", "Several products match.", [], sku=""),
        }
        for name, first in cases.items():
            with self.subTest(case=name):
                self.setUp()
                calls = []

                def stub(query, confirmed=False, read_label="", customer_text="", first=first):
                    calls.append(read_label)
                    return first

                with patch.object(self.tools, "product_enquiry_tool", side_effect=stub):
                    answer = self.turn("Is batch Z9999 halal and how should I store it?")["answer"]
                self.assertEqual(calls, ["halal"])
                self.assertEqual(answer.count(first.answer.split(".")[0]), 1)

    def test_d1b_extra_topic_survives_picking_from_a_list(self):
        self.repo.product_rows.append({
            **self.repo.product_rows[0], "sku": "SM-1053", "product_name": "Demo Snack Spicy"
        })
        listed = self.turn("Is Demo Snack halal and how should I store it?")
        self.assertEqual(listed["outcome"], "ambiguous")
        answer = self.turn("SM-1001")["answer"]
        self.assertIn("Halal:", answer)
        self.assertIn("Storage:", answer)

    def test_single_topic_question_unchanged_by_d1b(self):
        answer = self.turn("Is SM-1001 halal?")["answer"]
        self.assertIn("Halal:", answer)
        self.assertNotIn("Storage:", answer)

    def test_d1c_multiple_skus_each_answered_in_its_own_block(self):
        """Consult, 16 Nov: customers ask about several products at once, so each gets an answer."""
        self.repo.product_rows.append({**self.repo.product_rows[0], "sku": "SM-1002",
                                       "product_name": "Pineapple Tart Balls", "unit_price": Decimal("14.20")})
        result = self.turn("What is the price of SM-1001 and SM-1002?")
        self.assertEqual(result["outcome"], "found")
        self.assertIn("Demo Snack (SM-1001)", result["answer"])
        self.assertIn("Pineapple Tart Balls (SM-1002)", result["answer"])
        self.assertIn("SGD 3.50", result["answer"])
        self.assertIn("SGD 14.20", result["answer"])
        self.assertNotIn("one product at a time", result["answer"].lower())

    def test_d1c_a_product_that_cannot_be_found_is_named_not_dropped(self):
        result = self.turn("What is the price of SM-1001 and SM-9999?")
        self.assertEqual(result["outcome"], "undetermined")
        self.assertIn("SM-1001", result["answer"])
        self.assertIn("SM-9999: I couldn't find that product", result["answer"])

    def test_d1c_first_product_not_found_does_not_drop_the_others(self):
        result = self.turn("What is the price of SM-9999 and SM-1001?")
        self.assertEqual(result["outcome"], "undetermined")
        self.assertIn("SM-9999: I couldn't find that product", result["answer"])
        self.assertIn("Demo Snack (SM-1001)", result["answer"])

    def test_d1c_three_skus_plus_a_name_stay_within_the_cap(self):
        for number, name in (("1002", "Pineapple Tart"), ("1003", "Demo 1003"), ("1014", "Durian Mochi")):
            self.repo.product_rows.append({**self.repo.product_rows[0], "sku": f"SM-{number}", "product_name": name})
        result = self.turn("Price of SM-1001, SM-1002, SM-1003 and durian mochi?")
        self.assertIn("(SM-1003)", result["answer"])
        self.assertNotIn("(SM-1014)", result["answer"])

    def test_d1c_at_most_three_products_are_answered(self):
        for number in ("1002", "1003", "1004"):
            self.repo.product_rows.append({**self.repo.product_rows[0], "sku": f"SM-{number}",
                                           "product_name": f"Demo {number}"})
        result = self.turn("Price of SM-1001, SM-1002, SM-1003 and SM-1004?")
        self.assertIn("(SM-1003)", result["answer"])
        self.assertNotIn("(SM-1004)", result["answer"])

    def test_d2_date_enquiry_asks_for_order_id(self):
        result = self.turn("And what about last month?")
        self.assertEqual(result["outcome"], "clarification")
        self.assertIn("order id", result["answer"].lower())
        self.assertFalse(self.repo.calls)

    def test_decimal_product_query_preserved(self):
        self.repo.product_rows.append({
            **self.repo.product_rows[0], "sku": "SM-1099", "product_name": "Milo 1.5kg Tin"
        })
        result = self.turn("What is the price of milo 1.5kg?")
        self.assertEqual(result["outcome"], "found")
        self.assertIn("SM-1099", result["answer"])

    def test_d4_sku_plus_name_answers_both(self):
        self.repo.product_rows.append({
            **self.repo.product_rows[0], "sku": "SM-1014", "product_name": "Durian Mochi"
        })
        result = self.turn("Is SM-1001 halal and the durian mochi halal?")
        self.assertIn("(SM-1001)", result["answer"])
        self.assertIn("(SM-1014)", result["answer"])
        self.assertNotIn("one product at a time", result["answer"].lower())
        follow = self.turn("What is the price of Durian Mochi?")
        self.assertEqual(follow["outcome"], "found")
        self.assertIn("SM-1014", follow["answer"])

    def test_d4_sku_plus_a_name_matching_several_products_asks_for_the_sku(self):
        self.repo.product_rows.extend([
            {**self.repo.product_rows[0], "sku": "SM-1005", "product_name": "Bak Kwa Original"},
            {**self.repo.product_rows[0], "sku": "SM-1041", "product_name": "Bak Kwa Chilli"},
        ])
        result = self.turn("What is the price of SM-1001 and bak kwa?")
        self.assertEqual(result["outcome"], "clarification")
        self.assertIn("matches several products", result["answer"])
        self.assertIn("SM-1001", result["answer"])
        self.assertNotIn("SGD", result["answer"])

    def test_d4_sku_with_own_name_not_treated_as_two_products(self):
        result = self.turn("What is the price of SM-1001 Demo Snack?")
        self.assertEqual(result["outcome"], "found")
        self.assertIn("SGD 3.50", result["answer"])

    def test_d4_sku_with_own_name_and_twin_not_treated_as_two_products(self):
        self.repo.product_rows.extend([
            {**self.repo.product_rows[0], "sku": "SMX-612", "product_name": "Granola Bar"},
            {**self.repo.product_rows[0], "sku": "SM-1025", "product_name": "Granola Crisp"},
        ])
        result = self.turn("How much is SMX-612 granola?")
        self.assertEqual(result["outcome"], "found")
        self.assertIn("SMX-612", result["answer"])

    def test_d4_smx_alias_with_its_own_name_not_treated_as_two_products(self):
        """Since C8 an SMX- code resolves to its SM- twin, so the twin's name is the customer's own product."""
        self.repo.product_rows.append({**self.repo.product_rows[0], "sku": "SM-1025",
                                       "product_name": "Granola Crisp", "alias_of": "SMX-612"})
        result = self.turn("How much is SMX-612 Granola Crisp?")
        self.assertEqual(result["outcome"], "found")
        self.assertIn("SM-1025", result["answer"])
        self.assertIn("SMX-612 is the same product as SM-1025", result["answer"])

    def test_e7_normal_questions_not_refused_with_routing_off_and_on(self):
        from shiokmart.intent import ParsedIntent

        cases = [
            ("hi is the fish skin halal? got pork or not",
             ParsedIntent(intent="product", product_query="Demo Snack")),
            ("the laksa noodles vegetarian? I see got shrimp??",
             ParsedIntent(intent="product", product_query="Demo Snack")),
            ("durian mochi arrived all melted and soft, can refund?",
             ParsedIntent(intent="refund")),
            ("my order says refunded but my card no money yet. how long",
             ParsedIntent(intent="refund")),
            ("why the app price cheaper than website for the same fish skin??",
             ParsedIntent(intent="product", product_query="Demo Snack")),
            ("is the ondeh ondeh mix suitable for vegans",
             ParsedIntent(intent="product", product_query="Demo Snack")),
            ("ordered on shopee, refund how? go shopee or ask you?",
             ParsedIntent(intent="refund")),
        ]
        by_question = dict(cases)

        def fake_parse(message, call_id):
            return by_question[message], ""

        for routing in ("false", "true"):
            with patch.dict(os.environ, {"ENABLE_LLM_ROUTING": routing}), patch(
                "shiokmart.backend.parse_intent", side_effect=fake_parse
            ) as mock_parse:
                for question, _ in cases:
                    with self.subTest(routing=routing, question=question):
                        self.config = {"configurable": {"thread_id": str(uuid.uuid4())}}
                        result = self.turn(question)
                        self.assertNotIn(result["outcome"], {"refused", "handoff"})
                # Halal and allergy product questions are now answered by code (no LLM parse), so fewer calls.
                expected_calls = 3 if routing == "true" else 0
                self.assertEqual(mock_parse.call_count, expected_calls)

    def test_e7_intent_prompt_includes_expanded_topics(self):
        from shiokmart.intent import ParsedIntent, parse_intent

        captured = {}

        class FakeClassifier:
            def invoke(self, messages):
                captured["system"] = messages[0][1]
                return {"parsed": ParsedIntent(intent="product", product_query="Demo Snack"), "raw": None}

        class FakeLLM:
            def with_structured_output(self, *args, **kwargs):
                return FakeClassifier()

        with patch.dict(os.environ, {"OPENAI_API_KEY": "sk-test"}), patch(
            "shiokmart.intent.reserve"
        ), patch("shiokmart.intent.ChatOpenAI", return_value=FakeLLM()):
            parse_intent("best before date for Demo Snack?", "call-1")

        system_prompt = captured["system"].lower()
        for phrase in ("best-before", "stock", "reviews", "vegetarian or vegan", "allergens"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, system_prompt)

    def test_e7_unsupported_intent_falls_back_to_local_routing(self):
        from shiokmart.intent import ParsedIntent

        with patch.dict(os.environ, {"ENABLE_LLM_ROUTING": "true"}), patch(
            "shiokmart.backend.parse_intent",
            return_value=(ParsedIntent(intent="unsupported"), ""),
        ):
            for question in (
                "why the app price cheaper than website for the same Demo Snack??",
                "label says keep refrigerated for Demo Snack",
            ):
                with self.subTest(question=question):
                    self.config = {"configurable": {"thread_id": str(uuid.uuid4())}}
                    result = self.turn(question)
                    self.assertNotIn(result["outcome"], {"refused", "handoff"})
                    self.assertNotIn("I can only help with product, order and refund enquiries.", result["answer"])

    def test_model_product_query_is_cleaned_like_the_rules_path(self):
        """T118: the model keeps "frozen" in the product name; no catalog name has it, so the search found nothing."""
        from shiokmart.intent import ParsedIntent

        with patch.dict(os.environ, {"ENABLE_LLM_ROUTING": "true"}), patch(
            "shiokmart.backend.parse_intent",
            return_value=(ParsedIntent(intent="product", product_query="frozen Demo Snack"), ""),
        ):
            result = self.turn("Thinking to order the frozen Demo Snack for a party next month. what's the expiry date ah?")
        self.assertIn(("products", "Demo Snack"), self.repo.calls)
        self.assertNotIn("couldn't find", result["answer"])

    def test_e7_off_topic_message_still_refused_with_routing_on(self):
        from shiokmart.intent import ParsedIntent

        with patch.dict(os.environ, {"ENABLE_LLM_ROUTING": "true"}), patch(
            "shiokmart.backend.parse_intent",
            return_value=(ParsedIntent(intent="unsupported"), ""),
        ):
            for question in (
                "What is the weather in Singapore today?",
                "do you ship to Malaysia",
            ):
                with self.subTest(question=question):
                    self.config = {"configurable": {"thread_id": str(uuid.uuid4())}}
                    result = self.turn(question)
                    self.assertEqual(result["outcome"], "refused")
                    self.assertIn("I can only help with product, order and refund enquiries.", result["answer"])

    def test_e7_best_before_routes_to_expiry_and_vegan_is_honest(self):
        best_before = self.turn("What is the best before date for SM-1001?")
        self.assertIn("Best before:", best_before["answer"])

        vegan = self.turn("Is Demo Snack suitable for vegans?")
        self.assertEqual(vegan["outcome"], "undetermined")
        self.assertIn("not stated", vegan["answer"].lower())

    def test_tc_sm_p_002_allergy_with_filler_words_not_handed_off(self):
        for sku, name in (
            ("SM-1003", "Shiok Snacks Otah Fish Crackers"),
            ("SM-1012", "Nonya Delights Otah Fish Crackers"),
        ):
            self.repo.product_rows.append({**self.repo.product_rows[0], "sku": sku, "product_name": name})
        result = self.turn(
            "Does the Otah Fish Crackers have shellfish in it? My kid is allergic to prawns, pls check properly."
        )
        self.assertNotEqual(result["outcome"], "handoff")
        self.assertNotIn("manual review", result["answer"])
        self.assertIn("SM-1003", result["answer"])
        self.assertIn("SM-1012", result["answer"])

    def test_tc_sm_p_003_pre_purchase_order_routes_to_product_expiry(self):
        self.repo.product_rows.extend([
            {
                **self.repo.product_rows[0],
                "sku": "SM-9014",
                "product_name": "Pineapple Tart Balls (Original)",
            },
            {
                **self.repo.product_rows[0],
                "sku": "SM-9015",
                "product_name": "Pineapple Tart Balls (Nyonya)",
            },
        ])
        result = self.turn(
            "Thinking to order the frozen pineapple tart balls for a party next month. what's the expiry date ah?"
        )
        self.assertEqual(result["intent"], "product")
        self.assertNotEqual(result["outcome"], "clarification")
        self.assertNotIn("order ID", result["answer"])
        self.assertIn("SM-9014", result["answer"])
        self.assertIn("SM-9015", result["answer"])
