import os
import sqlite3
import tempfile
import unittest
from dataclasses import replace
from decimal import Decimal
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from langraph_rag_backend import build_chatbot, safe_message
from langgraph.checkpoint.sqlite import SqliteSaver
from shiokmart_config import settings
from shiokmart_data import SourceError
from shiokmart_intent import ParsedIntent, parse_intent, prices, reserve
from shiokmart_tools import EnquiryTools
from tests.support import FakeRepository, sources_in


class IntentBudgetEvals(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.local = replace(settings, trace_file=self.folder / "trace.sqlite")
        self.patch = patch("shiokmart_intent.settings", self.local)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def test_budget_reservation_blocks_overrun(self):
        reserve(Decimal("1"), Decimal("1"), Decimal(".01"), "first")
        with self.assertRaisesRegex(SourceError, "budget"):
            reserve(Decimal("1"), Decimal("1"), Decimal(".01"), "second")

    def test_missing_prices_fail_closed(self):
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(SourceError):
            prices()

    def test_invalid_prices_fail_closed(self):
        with patch.dict(os.environ, {
            "MODEL_INPUT_USD_PER_MILLION": "NaN", "MODEL_OUTPUT_USD_PER_MILLION": "1",
            "API_BUDGET_USD": "1",
        }), self.assertRaises(SourceError):
            prices()

    def test_missing_key_no_model_call(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": ""}):
            with patch("shiokmart_intent.ChatOpenAI") as llm, self.assertRaises(SourceError):
                parse_intent("Where is it?", "no-key")
            llm.assert_not_called()

    def test_parser_only_gets_redacted_current_message(self):
        with patch.dict(os.environ, {
            "OPENAI_API_KEY": "synthetic", "MODEL_INPUT_USD_PER_MILLION": "1",
            "MODEL_OUTPUT_USD_PER_MILLION": "1", "API_BUDGET_USD": "1",
        }), patch("shiokmart_intent.ChatOpenAI") as llm:
            raw = type("Raw", (), {"usage_metadata": {"input_tokens": 50, "output_tokens": 10}})()
            classifier = llm.return_value.with_structured_output.return_value
            classifier.invoke.return_value = {
                "raw": raw, "parsed": ParsedIntent(intent="product", product_query="Demo Snack"),
            }
            parsed, warning = parse_intent("Demo Snack; phone 81234567", "synthetic-call")
            self.assertEqual(parsed.intent, "product")
            self.assertEqual(warning, "")
            payload = str(classifier.invoke.call_args)
            self.assertNotIn("81234567", payload)
            self.assertNotIn("policy", payload)
            with closing(sqlite3.connect(self.local.trace_file)) as connection:
                row = connection.execute(
                    "SELECT input_tokens, output_tokens, cost_usd FROM llm_calls"
                ).fetchone()
            self.assertEqual(row, (50, 10, "0.00006"))

    def test_model_unknown_usage_retains_reservation(self):
        with patch.dict(os.environ, {
            "OPENAI_API_KEY": "synthetic", "MODEL_INPUT_USD_PER_MILLION": "1",
            "MODEL_OUTPUT_USD_PER_MILLION": "1", "API_BUDGET_USD": "1",
        }), patch("shiokmart_intent.ChatOpenAI") as llm:
            classifier = llm.return_value.with_structured_output.return_value
            classifier.invoke.return_value = {"parsed": ParsedIntent(intent="unsupported")}
            _, warning = parse_intent("Hello?", "missing-usage")
            self.assertIn("reservation", warning)
            with closing(sqlite3.connect(self.local.trace_file)) as connection:
                self.assertEqual(connection.execute(
                    "SELECT status FROM llm_calls"
                ).fetchone()[0], "reserved")

    def test_llm_cannot_invent_order_identifier(self):
        repo = FakeRepository()
        with closing(sqlite3.connect(":memory:", check_same_thread=False)) as conn:
            graph = build_chatbot(SqliteSaver(conn), EnquiryTools(repo, sources_in(self.folder)))
            with patch("langraph_rag_backend.enabled", return_value=True), patch(
                "langraph_rag_backend.parse_intent",
                return_value=(ParsedIntent(intent="order", order_id=12345), ""),
            ), patch("langraph_rag_backend.record_trace"):
                result = graph.invoke(
                    {"messages": [safe_message("Where is my parcel?")]},
                    {"configurable": {"thread_id": "synthetic"}},
                )
        self.assertIn("unsupported identifier", result["answer"])
        self.assertFalse(any(call[0] == "order" for call in repo.calls))

    def test_guards_run_before_optional_model(self):
        repo = FakeRepository()
        with closing(sqlite3.connect(":memory:", check_same_thread=False)) as conn:
            graph = build_chatbot(SqliteSaver(conn), EnquiryTools(repo, sources_in(self.folder)))
            with patch("langraph_rag_backend.enabled", return_value=True), patch(
                "langraph_rag_backend.parse_intent"
            ) as parse, patch("langraph_rag_backend.record_trace"):
                result = graph.invoke(
                    {"messages": [safe_message("Is it halal?")]},
                    {"configurable": {"thread_id": "synthetic"}},
                )
        self.assertEqual(result["outcome"], "handoff")
        parse.assert_not_called()

    def test_trace_links_actual_usage_to_request(self):
        from langraph_rag_backend import record_trace

        reserve(Decimal("1"), Decimal("1"), Decimal("1"), "linked")
        with patch("langraph_rag_backend.settings", self.local):
            record_trace({"configurable": {"thread_id": "test"}}, {
                "request_id": "linked", "tool_name": "product_enquiry_tool", "outcome": "found",
            })
        with closing(sqlite3.connect(self.local.trace_file)) as connection:
            row = connection.execute(
                "SELECT r.cost_usd, l.cost_usd FROM requests r JOIN llm_calls l "
                "ON r.request_id=l.id"
            ).fetchone()
        self.assertEqual(row, ("0.008448", "0.008448"))
