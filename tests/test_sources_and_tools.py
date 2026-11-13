import json
import sys
import tempfile
import unittest
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from shiokmart.config import settings
from shiokmart.data import CommerceRepository, SourceError
from shiokmart.tools import STAFF_NOTE, EnquiryTools, hide_staff_notes, money
from tests.conftest import FakeRepository, sources_in


class SourceAndToolEvals(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.repo = FakeRepository()
        self.sources = sources_in(self.folder)
        self.tools = EnquiryTools(self.repo, self.sources)

    def test_single_match_answers_without_confirmation(self):
        result = self.tools.product_enquiry_tool("Demo Snack")
        self.assertEqual(result.outcome, "found")
        self.assertIn("SGD 3.50", result.render())

    def test_confirmed_product_price_and_citation(self):
        result = self.tools.product_enquiry_tool("SM-1001", confirmed=True)
        self.assertIn("SGD 3.50", result.render())
        self.assertIn("shiokmart.catalog", result.render())

    def test_multiple_current_candidates(self):
        self.repo.product_rows.append({**self.repo.product_rows[0], "sku": "SM-1002"})
        self.assertEqual(self.tools.product_enquiry_tool("Snack", True).outcome, "ambiguous")

    def test_no_product(self):
        self.repo.product_rows = []
        self.assertEqual(self.tools.product_enquiry_tool("unknown").outcome, "not_found")

    def test_courier_wins_conflict(self):
        self.repo.order_row["status"] = "SHIPPED"
        result = self.tools.order_enquiry_tool(100208)
        self.assertIn("Delivery status: DELIVERED", result.render())
        self.assertIn("Conflict", result.render())

    def test_order_items_exact_line_total(self):
        result = self.tools.order_enquiry_tool(100208)
        self.assertIn("line total SGD 7.00", result.render())
        self.assertIn("shiokmart.order_items", result.sources)

    def test_consignment_join(self):
        self.tools.order_enquiry_tool(consignment="SG1234567890")
        self.assertIn(("order", 100208), self.repo.calls)

    def test_courier_absent_falls_back(self):
        result = self.tools.order_enquiry_tool(90001)
        self.assertIn("No courier match", result.render())
        self.assertIn("Using orders status", result.render())

    def test_courier_unavailable_not_absence(self):
        self.sources.config.courier_file.unlink()
        with self.assertRaises(SourceError):
            self.tools.order_enquiry_tool(100208)

    def test_duplicate_consignment_rejected(self):
        path = self.sources.config.courier_file
        text = path.read_text()
        path.write_text(text + text.splitlines()[1] + "\n")
        with self.assertRaisesRegex(SourceError, "duplicate"):
            self.sources.courier(100208)

    def test_unknown_courier_status(self):
        self.sources = sources_in(self.folder, "MADE_UP")
        with self.assertRaisesRegex(SourceError, "unknown"):
            self.sources.courier(100208)

    def test_missing_csv_columns(self):
        self.sources.config.courier_file.write_text("order_ref\nSM-100208\n")
        with self.assertRaisesRegex(SourceError, "columns"):
            self.sources.courier(100208)

    def test_refund_status_from_refunds(self):
        self.repo.refund_rows = [{
            "refund_id": 1, "refund_date": "2026-06-03",
            "refund_amount": Decimal("3.50"), "status": "PENDING",
        }]
        result = self.tools.refund_enquiry_tool(100208)
        self.assertIn("Refund 1: PENDING", result.render())
        self.assertIn("shiokmart.refunds", result.sources)

    def test_refund_status_only_shows_status_and_amount(self):
        self.repo.refund_rows = [{
            "refund_id": 7, "refund_date": "2026-06-07",
            "refund_amount": Decimal("2.87"), "status": "REJECTED",
        }]
        result = self.tools.refund_enquiry_tool(100208, status_only=True)
        self.assertEqual(result.answer, "Order 100208 refund status:\nRefund 7: REJECTED; SGD 2.87.")
        self.assertEqual(result.sources, ["shiokmart.orders", "shiokmart.refunds"])

    def test_refund_request_with_refund_record_shows_status_and_amount(self):
        # "I request for refund 100208" (not a status question) on an order with a refund.
        self.repo.refund_rows = [{
            "refund_id": 7, "refund_date": "2026-06-07",
            "refund_amount": Decimal("2.87"), "status": "APPROVED",
        }]
        text = self.tools.refund_enquiry_tool(100208).render()
        self.assertIn("Refund 7: APPROVED; SGD 2.87.", text)
        for absent in ("No refund has been initiated", "Eligibility:", "Policy",
                       "require reconciliation"):
            self.assertNotIn(absent, text)

    def test_refund_request_without_refund_record_keeps_eligibility(self):
        text = self.tools.refund_enquiry_tool(100208).render()
        self.assertIn("Eligibility: undetermined", text)
        self.assertIn("No refund has been initiated", text)
        self.assertIn("Policy reference", text)

    def test_refund_request_client_view_hides_policy_clauses(self):
        staff = self.tools.refund_enquiry_tool(100208).render()
        client = hide_staff_notes(staff)
        self.assertIn("Eligibility: undetermined", client)
        self.assertIn("Contact customer support", client)
        self.assertIn("Policy source: returns policy", client)
        self.assertNotIn("Policy reference", client)
        self.assertNotRegex(client, r"(?m)^\s*1\. ")
        self.assertIn("Sources:", client)

    def test_refund_request_staff_view_keeps_policy_clauses(self):
        staff = self.tools.refund_enquiry_tool(100208).render()
        self.assertIn(STAFF_NOTE + "Policy reference (draft, subject to review):", staff)
        self.assertRegex(staff, r"(?m)^  1\. ")

    def test_refund_status_only_without_refund_record(self):
        text = self.tools.refund_enquiry_tool(100208, status_only=True).render()
        self.assertIn("No refund record", text)
        self.assertNotIn("Policy reference", text)

    def test_refund_exceeds_note_is_staff_only(self):
        self.repo.refund_rows = [
            {"refund_id": i, "refund_date": "2026-06-03",
             "refund_amount": Decimal("6.01"), "status": "APPROVED"} for i in (1, 2)
        ]
        result = self.tools.refund_enquiry_tool(100208, status_only=True)
        self.assertEqual(result.outcome, "undetermined")
        self.assertIn("exceeding the original order total", result.handoff_reason)  # trace
        self.assertIn(STAFF_NOTE + "Recorded refund amounts", result.render())    # staff view
        client = hide_staff_notes(result.render())
        self.assertNotIn("exceeding", client)
        self.assertIn("Refund 2: APPROVED; SGD 6.01.", client)

    def test_dump_refunded_status_looks_up_refunds(self):
        self.repo.order_row["status"] = "REFUNDED"
        result = self.tools.order_enquiry_tool(100208)
        self.assertIn(("refunds", 100208), self.repo.calls)
        self.assertIn("Order status: REFUNDED", result.render())

    def test_refund_missing_record_not_invented(self):
        self.assertIn("No refund record", self.tools.refund_enquiry_tool(100208).render())

    def test_refund_draft_and_policy_conflict(self):
        result = self.tools.refund_enquiry_tool(100208)
        self.assertEqual(result.outcome, "undetermined")
        self.assertIn("7 versus 14", result.render())
        self.assertNotIn("NOTE (internal)", result.render())
        self.assertTrue(any("sha256" in source for source in result.sources))

    def test_refund_delivery_conflict(self):
        self.repo.order_row["status"] = "CANCELLED"
        self.assertEqual(self.tools.refund_enquiry_tool(100208).outcome, "undetermined")

    def test_refund_no_delivery_evidence(self):
        self.repo.order_row["order_id"] = 90001
        result = self.tools.refund_enquiry_tool(90001)
        self.assertEqual(result.outcome, "undetermined")
        self.assertIn("evidence is missing", result.render())

    def test_refund_status_gate(self):
        sources_in(self.folder, "RTS")
        self.repo.order_row["status"] = "RTS"
        # Unknown orders status is never silently mapped.
        self.assertEqual(self.tools.refund_enquiry_tool(100208).outcome, "undetermined")
        self.repo.order_row["status"] = "CANCELLED"
        with patch.object(self.sources, "courier", return_value=(
            [{"delivery_status": "CANCELLED"}], "synthetic.csv"
        )):
            self.assertEqual(self.tools.refund_enquiry_tool(100208).outcome, "ineligible")

    def test_refund_exceeds_order(self):
        self.repo.refund_rows = [
            {"refund_id": i, "refund_date": "2026-06-03",
             "refund_amount": Decimal("6.01"), "status": "PENDING"} for i in (1, 2)
        ]
        result = self.tools.refund_enquiry_tool(100208)
        self.assertIn("SGD 12.02", result.render())
        self.assertIn("not money paid", result.render())

    def test_unknown_refund_status(self):
        self.repo.refund_rows = [{"refund_id": 1, "refund_date": "2026-06-03",
                                 "refund_amount": Decimal("1"), "status": "PAID?"}]
        with self.assertRaisesRegex(SourceError, "unknown"):
            self.tools.refund_enquiry_tool(100208)

    def test_policy_dependency_failure(self):
        self.sources.config.policy_file.unlink()
        with self.assertRaisesRegex(SourceError, "policy"):
            self.tools.refund_enquiry_tool(100208)

    def test_unreachable_label_facts_degrade_honestly(self):
        """If the verified facts database cannot be reached, a label question says so and never invents a value."""
        from shiokmart.data import SourceError
        from shiokmart.tools import EnquiryTools

        class Unreachable:
            def lookup(self, sku, category):
                raise SourceError("I'm unable to check the verified label facts right now.")

        tools = EnquiryTools(self.tools.repository, self.tools.sources, Unreachable())
        result = tools.product_enquiry_tool("SM-1001", True, True)
        self.assertEqual(result.outcome, "error")
        self.assertIn("unable to check", result.render())
        self.assertNotIn("MUIS", result.render())

    def test_halal_question_gets_only_the_halal_answer(self):
        text = self._tools_with_check("SM-1001", "halal").product_enquiry_tool("SM-1001", False, "halal").render()
        self.assertIn("batch A1: The label says non-halal", text)
        self.assertIn("decision 1", text)
        for extra in ("SGD 3.50", "Ingredients", "Batch"):
            self.assertNotIn(extra, text)

    def test_topic_missing_from_label_is_said_plainly(self):
        text = self._tools_with_check("SM-1001", "expiry").product_enquiry_tool("SM-1001", False, "expiry").render()
        self.assertIn("batch A1: not stated on the label", text)

    def _tools_with_check(self, sku, field):
        """Tools whose verified facts hold one stored value for this SKU and field.
        halal stores NON_HALAL; any other field stores an empty value (not stated on the label)."""
        from shiokmart.verified_facts import LabelFact, LabelLookup
        category = {"expiry": "best_before"}.get(field, field)
        value = "NON_HALAL" if field == "halal" else ""

        class StoredFact:
            def lookup(self, asked_sku, asked_category):
                if (asked_sku, asked_category) == (sku, category):
                    return LabelLookup([LabelFact("A1", value, f"label_{sku}.jpg", 1, "2026-11-12", "2026-11-11.8")])
                return LabelLookup()

        return EnquiryTools(self.tools.repository, self.tools.sources, StoredFact())

    def test_missing_mysql_password_explicit(self):
        repo = CommerceRepository(replace(settings, mysql_password=""))
        with self.assertRaisesRegex(SourceError, "MYSQL_PASSWORD"):
            repo.order(100208)

    def test_remote_database_requires_tls(self):
        repo = CommerceRepository(replace(settings, mysql_host="remote.invalid",
                                         mysql_password="synthetic", mysql_ssl_ca=""))
        with self.assertRaisesRegex(SourceError, "TLS"):
            repo.order(100208)

    def test_no_model_sql_and_pii_columns(self):
        captured = []
        repo = CommerceRepository()
        with patch.object(repo, "_query", side_effect=lambda sql, args: captured.append((sql, args)) or []):
            repo.order(100208)
            repo.items(100208)
            repo.refunds(100208)
        self.assertTrue(all(args == (100208,) for _, args in captured))
        self.assertTrue(all("customer_name" not in sql and "customer_phone" not in sql for sql, _ in captured))

    def test_smx_query_keeps_own_row_and_names_sm_twin(self):
        """Regression: "price of SMX-612" answered with SM-1025's row (the SM twin)."""
        repo = CommerceRepository()
        old = {**self.repo.product_rows[0], "sku": "SMX-123", "unit_price": Decimal("2.50")}
        with patch.object(repo, "_query", side_effect=[[old], [self.repo.product_rows[0], old]]):
            rows = repo.products("SMX-123")
        self.assertEqual([row["sku"] for row in rows], ["SMX-123"])
        self.assertEqual(rows[0]["unit_price"], Decimal("2.50"))
        self.assertEqual(rows[0]["label_twin"], "SM-1001")

    def test_smx_without_sm_twin_has_no_label_twin(self):
        repo = CommerceRepository()
        old = {**self.repo.product_rows[0], "sku": "SMX-123"}
        with patch.object(repo, "_query", side_effect=[[old], [old]]):
            rows = repo.products("SMX-123")
        self.assertEqual([row["sku"] for row in rows], ["SMX-123"])
        self.assertNotIn("label_twin", rows[0])

    def test_smx_with_two_sm_name_matches_does_not_guess_twin(self):
        repo = CommerceRepository()
        old = {**self.repo.product_rows[0], "sku": "SMX-123"}
        sm_a, sm_b = self.repo.product_rows[0], {**self.repo.product_rows[0], "sku": "SM-1002"}
        with patch.object(repo, "_query", side_effect=[[old], [sm_a, sm_b, old]]):
            self.assertNotIn("label_twin", repo.products("SMX-123")[0])

    def smx_row(self):
        return {**self.repo.product_rows[0], "sku": "SMX-123", "unit_price": Decimal("2.50"),
                "net_weight_g": None, "label_twin": "SM-1001"}

    def test_smx_price_answer_uses_own_row_and_says_label_is_twins(self):
        self.repo.product_rows = [self.smx_row()]
        (self.folder / "label_SM-1001.jpg").write_bytes(b"x")
        result = self.tools.product_enquiry_tool("SMX-123")
        text = result.render()
        self.assertIn("(SMX-123)", text)
        self.assertIn("SGD 2.50", text)
        self.assertNotIn("SGD 3.50", text)
        self.assertIn("this label is for SM-1001", text)
        self.assertEqual((result.sku, result.image_sku), ("SMX-123", "SM-1001"))

    def test_smx_label_fact_reads_twin_label_and_says_so(self):
        # Ported from the label-file version: the SM- twin's verified fact is read and cited.
        from shiokmart.verified_facts import LabelFact, LabelLookup

        class TwinFact:
            def lookup(self, asked_sku, asked_category):
                if (asked_sku, asked_category) == ("SM-1001", "halal"):
                    return LabelLookup([LabelFact("A1", "NON_HALAL", "label_SM-1001.jpg", 1,
                                                  "2026-11-12", "2026-11-11.8")])
                return LabelLookup()

        tools = EnquiryTools(self.tools.repository, self.tools.sources, TwinFact())
        self.repo.product_rows = [self.smx_row()]
        text = tools.product_enquiry_tool("SMX-123", read_label="halal").render()
        self.assertIn("(SMX-123)", text)
        self.assertIn("non-halal", text.lower())
        self.assertIn("this label is for SM-1001", text)
        self.assertIn("label_SM-1001.jpg", text)

    def test_sm_answer_has_no_twin_note(self):
        (self.folder / "label_SM-1001.jpg").write_bytes(b"x")
        self.assertNotIn("this label is for", self.tools.product_enquiry_tool("SM-1001").render())

    def test_invalid_amounts(self):
        for amount in ("NaN", "-1", None, "not-money"):
            with self.subTest(amount=amount), self.assertRaises(SourceError):
                money(amount)

    def test_stock_lookup_unit_conversion_and_hold_flags(self):
        sources = settings
        local = self.sources.__class__(settings)
        res_hold = local.stock("SM-1026")
        self.assertTrue(res_hold["found"])
        self.assertEqual(res_hold["record"]["unit_weight_g"], 220)
        self.assertEqual(res_hold["record"]["expiry_nearest_batch_iso"], "2026-07-29")
        self.assertTrue(res_hold["record"]["has_qc_hold"])
        self.assertIn("QC hold noted", res_hold["text"])
        self.assertIn("3pl_stock_on_hand.xlsx", res_hold["source"])

        res_missing = local.stock("SM-1012")
        self.assertFalse(res_missing["found"])
        self.assertIn("No 3PL warehouse stock record", res_missing["text"])

    def test_reviews_deduplication_and_safety_conflict_flag(self):
        local = self.sources.__class__(settings)
        all_rows, _ = local.all_reviews()
        # 2,200 raw rows minus 1 exact 4-key duplicate (60589 & 62060 on SM-1064) = 2,199
        self.assertEqual(len(all_rows), 2199)
        # The verified label for SM-1046 lists no shellfish, so the prawn claims conflict with it.
        no_shellfish = lambda sku: "noodles wheat"  # noqa: E731
        res_1046 = local.reviews("SM-1046", query="prawn", limit=3, label_allergen_text=no_shellfish)
        self.assertTrue(res_1046["found"])
        self.assertIn("CUSTOMER OPINION", res_1046["text"])
        self.assertIn("review_id=60018", res_1046["text"])
        self.assertIn("WARNING", res_1046["text"])

    def test_reviews_safety_conflict_warning_uses_requested_sku(self):
        local = self.sources.__class__(settings)
        no_shellfish = lambda sku: "noodles wheat"  # noqa: E731
        res_1034 = local.reviews("SM-1034", query="prawn", limit=3, label_allergen_text=no_shellfish)
        self.assertTrue(res_1034["found"])
        self.assertIn("conflicts with the verified label facts for SM-1034", res_1034["text"])
        self.assertNotIn("SM-1046", res_1034["text"])

    def test_shellfish_claim_with_no_verified_facts_is_flagged_not_silent(self):
        local = self.sources.__class__(settings)
        res = local.reviews("SM-1034", query="prawn", limit=3, label_allergen_text=lambda sku: None)
        self.assertIn("couldn't check it against the verified label facts for SM-1034", res["text"])
        self.assertNotIn("WARNING", res["text"])

    def test_shellfish_claim_checked_against_shellfish_label_is_not_a_conflict(self):
        local = self.sources.__class__(settings)
        res = local.reviews("SM-1034", query="prawn", limit=3, label_allergen_text=lambda sku: "prawn crackers")
        self.assertNotIn("WARNING", res["text"])
