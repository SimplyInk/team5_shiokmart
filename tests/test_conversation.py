import sqlite3
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from langgraph.checkpoint.sqlite import SqliteSaver

from shiokmart.backend import build_chatbot, safe_message
from shiokmart.data import SourceError
from shiokmart.tools import EnquiryTools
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

    def turn(self, text):
        return self.graph.invoke({"messages": [safe_message(text)]}, self.config)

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
        self.assertEqual(self.turn("Is this safe for a peanut allergy?")["outcome"], "handoff")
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
        self.assertEqual(result["outcome"], "undetermined")
        self.assertEqual(result["tool_name"], "refund_policy_tool")
        self.assertIn("24h with photo evidence", result["answer"])
        self.assertIn("order ID", result["answer"])
        self.assertIn("sha256", result["answer"])
        self.assertFalse(self.repo.calls)
        self.assertIsNone(result["order_id"])
        self.assertNotIn("Pending Review", result["answer"])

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
