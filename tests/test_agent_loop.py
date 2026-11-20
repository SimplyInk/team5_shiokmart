"""Unit tests for Track B: typed agent tools, deterministic fact checker, and agent loop."""

import json
import os
import sqlite3
import tempfile
import unittest
import uuid
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from langgraph.checkpoint.sqlite import SqliteSaver

from shiokmart.agent_loop import _aggregate_metadata, _fallback_answer, _plain_text, agent_loop_enabled, run_agent_turn
from shiokmart.agent_tools import build_agent_tools
from shiokmart.backend import build_chatbot, safe_message
from shiokmart.fact_checker import check_facts
from shiokmart.tools import EnquiryTools, ToolResult
from tests.conftest import FakeRepository, sources_in


class AgentToolsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)
        self.repo = FakeRepository()
        self.tools = EnquiryTools(self.repo, sources_in(self.path))
        self.agent_tools, self.call_log = build_agent_tools(self.tools)
        self.by_name = {t.name: t for t in self.agent_tools}

    def test_eight_tools_registered(self):
        self.assertEqual(
            set(self.by_name),
            {"search_products", "get_product", "get_label_fact", "get_stock",
             "get_reviews", "get_order", "get_refund_records", "get_refund_policy"},
        )

    def test_search_products_single_match_has_no_candidates(self):
        raw = self.by_name["search_products"].invoke({"query": "Demo Snack"})
        data = json.loads(raw)
        self.assertEqual(data["outcome"], "found")
        self.assertEqual(data["sku"], "SM-1001")
        self.assertEqual(data["candidates"], [])
        self.assertIn("Matched product", data["answer"])
        self.assertNotIn("candidates", data["answer"].lower())

    def test_aggregate_offers_candidates_only_when_ambiguous(self):
        single = ToolResult("found", "one", ["shiokmart.catalog"], sku="SM-1014",
                            candidates=[{"sku": "SM-1014", "name": "Durian Mochi"}])
        meta = _aggregate_metadata([{"tool": "search_products", "result": single, "payload": {}}])
        self.assertEqual(meta["outcome"], "found")
        self.assertEqual(meta["candidates"], [])
        choice = [{"sku": "SM-1001", "name": "A"}, {"sku": "SM-1002", "name": "B"}]
        many = ToolResult("ambiguous", "two", ["shiokmart.catalog"], candidates=choice)
        meta = _aggregate_metadata([{"tool": "search_products", "result": many, "payload": {}}])
        self.assertEqual(meta["outcome"], "ambiguous")
        self.assertEqual(meta["candidates"], choice)

    def test_get_refund_policy_hides_staff_notes_and_clauses(self):
        raw = self.by_name["get_refund_policy"].invoke({})
        data = json.loads(raw)
        self.assertEqual(data["outcome"], "undetermined")
        self.assertIn("returns policy", data["answer"].lower())
        self.assertNotIn("[Staff note]", data["answer"])
        self.assertNotIn("v2 policy says 14-day", data["answer"])
        self.assertNotIn("handoff_reason", data)

    def test_get_refund_policy_evaluates_melted_perishable_scenario(self):
        raw = self.by_name["get_refund_policy"].invoke({
            "query": "My chilled durian mochi arrived melted today and I have a photo, can I get a refund?"
        })
        data = json.loads(raw)
        self.assertEqual(data["outcome"], "eligible")
        self.assertIn("clause 1", data["answer"].lower())
        self.assertIn("5 to 7 working days", data["answer"].lower())

    def test_label_fact_for_an_smx_code_carries_the_alias_note(self):
        """Track B label lookups skip _product_enquiry, so they must add the SMX alias note themselves."""
        from shiokmart.verified_facts import LabelFact, LabelLookup

        class HalalFact:
            def lookup(self, asked_sku, asked_category):
                return LabelLookup([LabelFact("A1", "CERTIFIED", "label_SM-1001.jpg", 1,
                                              "2026-11-12", "2026-11-11.8")])

        self.repo.product_rows = [{**self.repo.product_rows[0], "alias_of": "SMX-123"}]
        tools = EnquiryTools(self.repo, sources_in(self.path), HalalFact())
        by_name = {t.name: t for t in build_agent_tools(tools)[0]}
        data = json.loads(by_name["get_label_fact"].invoke({"sku": "SMX-123", "category": "halal"}))
        self.assertIn("(SM-1001)", data["answer"])
        self.assertEqual(data["answer"].count("SMX-123 is the same product as SM-1001"), 1)

    def test_invalid_sku_returns_unavailable_instead_of_raising(self):
        raw = self.by_name["get_product"].invoke({"sku": "BAD-SKU"})
        data = json.loads(raw)
        self.assertEqual(data["outcome"], "unavailable")
        self.assertIn("Invalid tool arguments", data["answer"])


class FactCheckerTests(unittest.TestCase):
    def setUp(self):
        self.payloads = [{
            "outcome": "found",
            "answer": "Demo Snack (SM-1001)\nPrice: SGD 3.50\nSources: shiokmart.catalog",
            "sources": ["shiokmart.catalog"],
            "sku": "SM-1001",
            "order_id": None,
        }]

    def test_grounded_draft_passes(self):
        res = check_facts("Demo Snack (SM-1001) costs SGD 3.50. Sources: shiokmart.catalog", self.payloads)
        self.assertTrue(res.passed, res.unsupported)

    def test_invented_sku_and_amount_rejected(self):
        res = check_facts("SM-9999 costs SGD 9.99. Sources: shiokmart.catalog", self.payloads)
        self.assertFalse(res.passed)
        self.assertIn("SKU SM-9999", res.unsupported)
        self.assertIn("amount SGD 9.99", res.unsupported)

    def test_false_eligibility_claim_rejected(self):
        undetermined = [{
            "outcome": "undetermined",
            "answer": "Order 100208: Eligibility: undetermined. Sources: shiokmart.refunds",
            "sources": ["shiokmart.refunds"],
            "sku": "",
            "order_id": 100208,
        }]
        res = check_facts("Order 100208 is eligible for a refund. Sources: shiokmart.refunds", undetermined)
        self.assertFalse(res.passed)
        self.assertIn("ungrounded eligibility claim", res.unsupported)

    def test_ineligible_and_approved_do_not_authorize_eligible_claim(self):
        ineligible = [{
            "outcome": "found",
            "answer": "Order 100208: Eligibility: ineligible. Refund status: APPROVED. Sources: shiokmart.refunds",
            "sources": ["shiokmart.refunds"],
            "sku": "",
            "order_id": 100208,
        }]
        res = check_facts("Order 100208 is eligible for a refund. Sources: shiokmart.refunds", ineligible)
        self.assertFalse(res.passed)
        self.assertIn("ungrounded eligibility claim", res.unsupported)

    def test_policy_eligible_outcome_authorizes_eligible_claim(self):
        policy_eligible = [{
            "outcome": "eligible",
            "answer": "This qualifies under clause 1 of our returns policy. Sources: Returns policy",
            "sources": ["Returns policy"],
            "sku": "",
            "order_id": None,
        }]
        res = check_facts("You are eligible under clause 1 of our returns policy. Sources: Returns policy", policy_eligible)
        self.assertTrue(res.passed, res.unsupported)

    def test_policy_eligible_does_not_authorize_ineligible_order_claim(self):
        mixed = [
            {
                "outcome": "eligible",
                "answer": "This qualifies under clause 1 of our returns policy. Sources: Returns policy",
                "sources": ["Returns policy"],
                "sku": "",
                "order_id": None,
            },
            {
                "outcome": "ineligible",
                "answer": "Order 100208: Eligibility: ineligible. Sources: shiokmart.refunds",
                "sources": ["shiokmart.refunds"],
                "sku": "",
                "order_id": 100208,
            },
        ]
        res = check_facts(
            "Order 100208 is eligible for a refund. Sources: Returns policy; shiokmart.refunds",
            mixed,
        )
        self.assertFalse(res.passed)
        self.assertIn("ungrounded eligibility claim", res.unsupported)

    def test_invented_source_and_missing_sources_line_rejected(self):
        res1 = check_facts("Demo Snack (SM-1001) is SGD 3.50. Sources: invented.example", self.payloads)
        self.assertFalse(res1.passed)
        self.assertIn("unsupported source invented.example", res1.unsupported)

        res2 = check_facts("According to our source, Demo Snack (SM-1001) is SGD 3.50.", self.payloads)
        self.assertFalse(res2.passed)
        self.assertIn("missing source citation", res2.unsupported)

    def test_contradicted_status_and_halal_rejected(self):
        cancelled = [{
            "outcome": "found",
            "answer": "Order 90001 status: CANCELLED. Sources: shiokmart.orders",
            "sources": ["shiokmart.orders"],
            "sku": "",
            "order_id": 90001,
        }]
        res1 = check_facts("Order 90001 is DELIVERED. Sources: shiokmart.orders", cancelled)
        self.assertFalse(res1.passed)
        self.assertIn("status DELIVERED", res1.unsupported)

        non_halal = [{
            "outcome": "found",
            "answer": "Demo Snack (SM-1001) is non-halal. Sources: images/product_labels/label_SM-1001.jpg",
            "sources": ["images/product_labels/label_SM-1001.jpg"],
            "sku": "SM-1001",
            "order_id": None,
        }]
        res2 = check_facts(
            "Demo Snack (SM-1001) is halal certified. Sources: images/product_labels/label_SM-1001.jpg",
            non_halal,
        )
        self.assertFalse(res2.passed)
        self.assertIn("contradicted halal status", res2.unsupported)

    def test_cross_entity_amount_and_catalog_only_halal_rejected(self):
        two_skus = [
            {
                "outcome": "found",
                "answer": "Demo Snack (SM-1001) Price: SGD 3.50. Sources: shiokmart.catalog",
                "sources": ["shiokmart.catalog"],
                "sku": "SM-1001",
                "order_id": None,
            },
            {
                "outcome": "found",
                "answer": "Other Snack (SM-1002) Price: SGD 5.00. Sources: shiokmart.catalog",
                "sources": ["shiokmart.catalog"],
                "sku": "SM-1002",
                "order_id": None,
            },
        ]
        res1 = check_facts("SM-1001 is SGD 5.00. Sources: shiokmart.catalog", two_skus)
        self.assertFalse(res1.passed)
        self.assertIn("mismatched amount SGD 5.00", res1.unsupported)

        res2 = check_facts("SM-1001 is halal certified. Sources: shiokmart.catalog", two_skus[:1])
        self.assertFalse(res2.passed)
        self.assertIn("ungrounded halal claim (no verified label source)", res2.unsupported)


class _FakeBoundLLM:
    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = 0

    def invoke(self, _messages):
        resp = self._responses[self.calls]
        self.calls += 1
        return resp


class AgentLoopTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)
        self.repo = FakeRepository()
        self.tools = EnquiryTools(self.repo, sources_in(self.path))

    def _run_with_responses(self, responses):
        fake_bound = _FakeBoundLLM(responses)
        fake_llm = SimpleNamespace(bind_tools=lambda _tools: fake_bound)
        trace_db = self.path / "traces.sqlite"
        with patch.dict(os.environ, {
            "OPENAI_API_KEY": "test-key",
            "MODEL_INPUT_USD_PER_MILLION": "0.15",
            "MODEL_OUTPUT_USD_PER_MILLION": "0.60",
            "API_BUDGET_USD": "4.00",
        }), patch("shiokmart.agent_loop.ChatOpenAI", return_value=fake_llm), \
             patch("shiokmart.intent.settings", SimpleNamespace(trace_file=trace_db)), \
             patch("shiokmart.agent_loop.settings", SimpleNamespace(trace_file=trace_db)):
            return run_agent_turn("What is the price of SM-1001?", self.tools, str(uuid.uuid4())), fake_bound

    def test_multistep_grounded_answer_passes_fact_check(self):
        responses = [
            SimpleNamespace(
                content="",
                tool_calls=[{"name": "get_product", "args": {"sku": "SM-1001"}, "id": "tc1"}],
                usage_metadata={"input_tokens": 100, "output_tokens": 20},
            ),
            SimpleNamespace(
                content="Demo Snack (SM-1001) is SGD 3.50. Sources: shiokmart.catalog",
                tool_calls=[],
                usage_metadata={"input_tokens": 120, "output_tokens": 15},
            ),
        ]
        res, bound = self._run_with_responses(responses)
        self.assertTrue(res["fact_check_passed"])
        self.assertEqual(res["confirmed_sku"], "SM-1001")
        self.assertIn("SGD 3.50", res["answer"])
        self.assertEqual(bound.calls, 2)

    def test_plain_text_removes_forbidden_markdown_and_keeps_lines(self):
        raw = "**Demo Snack (SM-1001)** is *SGD 3.50*.\n### Price\n- `Unit`: __3.50__\n\nSources: shiokmart.catalog"
        self.assertEqual(
            _plain_text(raw),
            "Demo Snack (SM-1001) is SGD 3.50.\nPrice\n- Unit: 3.50\n\nSources: shiokmart.catalog",
        )

    def test_markdown_draft_reaches_user_as_plain_text(self):
        responses = [
            SimpleNamespace(
                content="",
                tool_calls=[{"name": "get_product", "args": {"sku": "SM-1001"}, "id": "tc1"}],
                usage_metadata={"input_tokens": 100, "output_tokens": 20},
            ),
            SimpleNamespace(
                content="**Demo Snack (SM-1001)** is `SGD 3.50`.\n\n### Price\n- *Unit price*: SGD 3.50\n\nSources: shiokmart.catalog",
                tool_calls=[],
                usage_metadata={"input_tokens": 120, "output_tokens": 15},
            ),
        ]
        res, _ = self._run_with_responses(responses)
        self.assertTrue(res["fact_check_passed"])
        for token in ("**", "`", "### ", "*Unit"):
            self.assertNotIn(token, res["answer"])
        self.assertIn("SGD 3.50", res["answer"])

    def test_fact_checker_retries_once_then_falls_back_to_template(self):
        responses = [
            SimpleNamespace(
                content="",
                tool_calls=[{"name": "get_product", "args": {"sku": "SM-1001"}, "id": "tc1"}],
                usage_metadata={"input_tokens": 100, "output_tokens": 20},
            ),
            SimpleNamespace(
                content="SM-9999 costs SGD 99.00.",
                tool_calls=[],
                usage_metadata={"input_tokens": 120, "output_tokens": 10},
            ),
            SimpleNamespace(
                content="Still wrong: SM-8888 costs SGD 88.00.",
                tool_calls=[],
                usage_metadata={"input_tokens": 140, "output_tokens": 10},
            ),
        ]
        res, bound = self._run_with_responses(responses)
        self.assertFalse(res["fact_check_passed"])
        self.assertEqual(bound.calls, 3)
        self.assertIn("Demo Snack (SM-1001)", res["answer"])
        self.assertIn("SGD 3.50", res["answer"])

    def test_agent_loop_disabled_by_default_in_chatbot(self):
        self.assertFalse(agent_loop_enabled())
        conn = sqlite3.connect(self.path / "state.sqlite", check_same_thread=False)
        self.addCleanup(conn.close)
        graph = build_chatbot(SqliteSaver(conn), self.tools)
        with patch("shiokmart.backend.record_trace"), \
             patch("shiokmart.backend.run_agent_turn") as agent_mock:
            out = graph.invoke(
                {"messages": [safe_message("SM-1001")]},
                {"configurable": {"thread_id": str(uuid.uuid4())}},
            )
        agent_mock.assert_not_called()
        self.assertEqual(out["outcome"], "found")

    def test_empty_call_log_does_not_publish_unchecked_draft(self):
        responses = [
            SimpleNamespace(
                content="Order 99999 is DELIVERED and costs SGD 99.00.",
                tool_calls=[],
                usage_metadata={"input_tokens": 50, "output_tokens": 10},
            ),
        ]
        res, _ = self._run_with_responses(responses)
        self.assertFalse(res["fact_check_passed"])
        self.assertEqual(res["outcome"], "clarification")
        self.assertNotIn("99999", res["answer"])

    def test_model_invented_order_id_rejected_by_provenance(self):
        responses = [
            SimpleNamespace(
                content="",
                tool_calls=[{"name": "get_order", "args": {"order_id": 999999}, "id": "tc1"}],
                usage_metadata={"input_tokens": 50, "output_tokens": 10},
            ),
            SimpleNamespace(
                content="I couldn't check that order.",
                tool_calls=[],
                usage_metadata={"input_tokens": 60, "output_tokens": 10},
            ),
        ]
        res, _ = self._run_with_responses(responses)
        self.assertFalse(res["fact_check_passed"])
        self.assertEqual(res["outcome"], "unavailable")

    def test_missing_usage_metadata_retains_conservative_reservation(self):
        call_id = str(uuid.uuid4())
        responses = [
            SimpleNamespace(
                content="",
                tool_calls=[{"name": "get_product", "args": {"sku": "SM-1001"}, "id": "tc1"}],
                usage_metadata=None,
            ),
            SimpleNamespace(
                content="Demo Snack (SM-1001) is SGD 3.50. Sources: shiokmart.catalog",
                tool_calls=[],
                usage_metadata={"input_tokens": 120, "output_tokens": 15},
            ),
        ]
        fake_bound = _FakeBoundLLM(responses)
        fake_llm = SimpleNamespace(bind_tools=lambda _tools: fake_bound)
        trace_db = self.path / "traces.sqlite"
        with patch.dict(os.environ, {
            "OPENAI_API_KEY": "test-key",
            "MODEL_INPUT_USD_PER_MILLION": "0.15",
            "MODEL_OUTPUT_USD_PER_MILLION": "0.60",
            "API_BUDGET_USD": "4.00",
        }), patch("shiokmart.agent_loop.ChatOpenAI", return_value=fake_llm), \
             patch("shiokmart.agent_loop.settings", SimpleNamespace(trace_file=trace_db)):
            run_agent_turn("What is the price of SM-1001?", self.tools, call_id)
        with closing(sqlite3.connect(trace_db)) as conn:
            status = conn.execute("SELECT status FROM llm_calls WHERE id=?", (call_id,)).fetchone()[0]
        self.assertEqual(status, "reserved")

    def test_aggregate_metadata_and_single_sources_footer(self):
        log_ineligible = [{"tool": "get_refund_records", "result": ToolResult("ineligible", "Not eligible", ["shiokmart.refunds"])}]
        self.assertEqual(_aggregate_metadata(log_ineligible)["outcome"], "ineligible")

        log_error = [{"tool": "get_label_fact", "result": ToolResult("error", "OCR error", [])}]
        self.assertEqual(_aggregate_metadata(log_error)["outcome"], "error")

        log_mixed = [
            {"tool": "get_product", "result": ToolResult("found", "Demo Snack (SM-1001)", ["shiokmart.catalog"], sku="SM-1001")},
            {"tool": "get_label_fact", "result": ToolResult("error", "OCR error", ["images/product_labels/label_SM-1001.jpg"], sku="SM-1001")},
        ]
        self.assertEqual(_aggregate_metadata(log_mixed)["outcome"], "undetermined")
        fb, _ = _fallback_answer(log_mixed)
        self.assertEqual(fb.count("\n\nSources: "), 1)
        self.assertIn("Demo Snack (SM-1001)", fb)
        self.assertIn("OCR error", fb)

    def test_refund_policy_scenario_passes_fact_check_without_order_id(self):
        query = "My chilled durian mochi arrived melted today and I have a photo, can I get a refund?"
        policy = self.tools.sources.policy()
        policy_source = f"{policy['source']} (sha256 {policy['version']})"
        responses = [
            SimpleNamespace(
                content="",
                tool_calls=[{"name": "get_refund_policy", "args": {"query": query}, "id": "tc1"}],
                usage_metadata={"input_tokens": 90, "output_tokens": 20},
            ),
            SimpleNamespace(
                content=f"You are eligible under clause 1 of our returns policy (perishable item arrived melted or damaged, reported within 24 hours with a photo); CS will process it within 5 to 7 working days.\n\nSources: {policy_source}",
                tool_calls=[],
                usage_metadata={"input_tokens": 180, "output_tokens": 30},
            ),
        ]
        res, _ = self._run_with_responses(responses)
        self.assertTrue(res["fact_check_passed"])
        self.assertEqual(res["tool_name"], "get_refund_policy")
        self.assertIn("clause 1", res["answer"].lower())
        self.assertNotIn("What would you like to check?", res["answer"])
