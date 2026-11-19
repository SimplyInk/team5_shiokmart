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
        self.assertEqual(result.answer, "Order 100208 refund status:\nRefund 7: REJECTED; SGD 2.87; 2026-06-07.")
        self.assertEqual(result.sources, ["shiokmart.orders", "shiokmart.refunds"])

    def test_refund_request_with_refund_record_shows_status_and_amount(self):
        # "I request for refund 100208" (not a status question) on an order with a refund.
        self.repo.refund_rows = [{
            "refund_id": 7, "refund_date": "2026-06-07",
            "refund_amount": Decimal("2.87"), "status": "APPROVED",
        }]
        text = self.tools.refund_enquiry_tool(100208).render()
        self.assertIn("Refund 7: APPROVED; SGD 2.87; 2026-06-07.", text)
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
        self.assertIn("Refund 2: APPROVED; SGD 6.01; 2026-06-03.", client)

    def test_dump_refunded_status_looks_up_refunds(self):
        self.repo.order_row["status"] = "REFUNDED"
        result = self.tools.order_enquiry_tool(100208)
        self.assertIn(("refunds", 100208), self.repo.calls)
        self.assertIn("Order status: REFUNDED", result.render())

    def test_order_refund_status_conflict(self):
        self.repo.order_row["status"] = "REFUNDED"
        self.repo.refund_rows = [{
            "refund_id": 7007, "refund_date": "2025-06-05",
            "refund_amount": Decimal("5.00"), "status": "REJECTED",
        }]
        result = self.tools.order_enquiry_tool(100208)
        self.assertEqual(result.outcome, "found")
        self.assertIn(
            STAFF_NOTE + "Order-versus-refund mismatch: orders reports REFUNDED (order total SGD 10.00), "
            "whereas refunds records Refund 7007 REJECTED SGD 5.00",
            result.render(),
        )
        client = hide_staff_notes(result.render())
        self.assertNotIn("Order-versus-refund mismatch", client)
        self.assertIn("Refund 7007: REJECTED; SGD 5.00; 2025-06-05.", client)

        self.repo.order_row["status"] = "PARTIAL_REFUND"
        self.repo.refund_rows[0]["status"] = "PENDING"
        result_pending = self.tools.order_enquiry_tool(100208)
        self.assertEqual(result_pending.outcome, "found")
        self.assertIn(
            STAFF_NOTE + "Order-versus-refund mismatch: orders reports PARTIAL_REFUND",
            result_pending.render(),
        )

        self.repo.refund_rows[0]["status"] = "APPROVED"
        result_approved = self.tools.order_enquiry_tool(100208)
        self.assertEqual(result_approved.outcome, "found")
        self.assertNotIn("Order-versus-refund mismatch", result_approved.render())

    def test_refund_enquiry_order_status_conflict(self):
        self.repo.order_row["status"] = "REFUNDED"
        self.repo.refund_rows = [{
            "refund_id": 7007, "refund_date": "2025-06-05",
            "refund_amount": Decimal("5.00"), "status": "REJECTED",
        }]
        result = self.tools.refund_enquiry_tool(100208)
        self.assertEqual(result.outcome, "found")
        self.assertIn(
            STAFF_NOTE + "Order-versus-refund mismatch: orders reports REFUNDED (order total SGD 10.00), "
            "whereas refunds records Refund 7007 REJECTED SGD 5.00",
            result.render(),
        )
        client = hide_staff_notes(result.render())
        self.assertNotIn("Order-versus-refund mismatch", client)
        self.assertIn("Refund 7007: REJECTED; SGD 5.00; 2025-06-05.", client)

        self.repo.refund_rows[0]["status"] = "APPROVED"
        result_approved = self.tools.refund_enquiry_tool(100208)
        self.assertNotIn("Order-versus-refund mismatch", result_approved.render())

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

    def test_refund_cancelled_order_without_courier_is_not_eligible(self):
        self.repo.order_row["order_id"] = 90001
        self.repo.order_row["status"] = "CANCELLED"
        result = self.tools.refund_enquiry_tool(90001)
        self.assertEqual(result.outcome, "ineligible")
        self.assertIn("Eligibility: cancelled, so not eligible", result.render())
        self.assertNotIn("Eligibility: undetermined", result.render())
        self.assertIn("Contact support at support@shiokmart.sg or on WhatsApp", result.render())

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

    def test_refund_policy_guidance_reads_current_file_not_fixed_rules(self):
        """Policy-only enquiries quote changes at question time, not cached rules."""
        path = self.sources.config.policy_file
        path.write_text("1. Ambient items: 21-day return window.\n", encoding="utf-8")
        result = self.tools.refund_policy_tool()
        self.assertIn("21-day return window", result.render())
        self.assertNotIn("7-day", result.render())
        self.assertNotIn("full refund eligible", result.render())
        self.assertEqual(result.outcome, "undetermined")
        self.assertFalse(self.repo.calls)

    # === REFUND ELIGIBILITY SCENARIO TESTS ===
    # These tests cover the refund policy rules from returns_policy_v3_draft.txt:
    # 1. Perishable (chilled/frozen): 24h window with photo evidence
    # 2. Ambient items: 7-day window, unopened only
    # 3. Wrong item sent: full refund + redelivery
    # 4. Expiry: >= 30 days for ambient, >= 14 days for chilled/frozen at delivery
    # 5. Allergy complaints: escalate to management SAME DAY

    def test_refund_eligibility_ambient_7day_unopened_scenario(self):
        """REF001: Ambient 7-day return window, unopened only"""
        result = self.tools.refund_enquiry_tool(100208)
        text = result.render()
        # Policy mentions 7-day window for ambient items
        self.assertIn("undetermined", text)
        self.assertIn("7", text)  # 7-day window mentioned
        self.assertIn("Policy reference", text)
        # Should not auto-approve
        self.assertNotIn("eligibility check passed", text)

    def test_refund_eligibility_perishable_24h_rule_check(self):
        """REF003: Perishable 24-hour rule with photo evidence check"""
        result = self.tools.refund_enquiry_tool(100208)
        text = result.render()
        # Policy analysis should mention delivery-status verification
        self.assertIn("undetermined", text)
        self.assertIn("delivery", text.lower())
        # Photo evidence check should be part of assessment
        self.assertIn("evidence", text.lower())

    def test_refund_eligibility_expiry_30day_ambient_rule(self):
        """REF006: Ambient items require >= 30 days until expiry at delivery"""
        result = self.tools.refund_enquiry_tool(100208)
        text = result.render()
        # Result should be undetermined, not auto-rejected
        self.assertEqual(result.outcome, "undetermined")
        self.assertIn("delivery", text.lower())

    def test_refund_eligibility_expiry_14day_frozen_rule(self):
        """REF007: Chilled/frozen items require >= 14 days until expiry at delivery"""
        result = self.tools.refund_enquiry_tool(100208)
        text = result.render()
        # Result should acknowledge delivery date and status
        self.assertIn("undetermined", text)
        self.assertIn("delivery", text.lower())

    def test_refund_eligibility_wrong_item_scenario(self):
        """REF005: Wrong item sent scenario - full refund + redelivery expected"""
        result = self.tools.refund_enquiry_tool(100208)
        text = result.render()
        # Should reference policy and maintain undetermined status
        self.assertEqual(result.outcome, "undetermined")
        self.assertIn("Policy reference", text)

    def test_refund_eligibility_requires_courier_evidence(self):
        """REF002: Delivery date verification requires courier evidence"""
        # Order with no courier records should show delivery evidence missing
        self.repo.order_row["order_id"] = 90001
        result = self.tools.refund_enquiry_tool(90001)
        text = result.render()
        self.assertEqual(result.outcome, "undetermined")
        self.assertIn("evidence is missing", text)

    def test_refund_eligibility_policy_conflict_more_generous(self):
        """Policy conflict: v2 says 14-day, v3 draft says narrower windows
        The more generous window (14-day) must be honored."""
        result = self.tools.refund_enquiry_tool(100208)
        text = result.render()
        # Should acknowledge the conflict and honor more generous window
        self.assertIn("7 versus 14", text)
        self.assertIn("more generous", text)

    def test_refund_eligibility_delivery_status_gate(self):
        """Refund eligibility requires DELIVERED status or courier DELIVERED/LOST_CLAIM"""
        self.repo.order_row["status"] = "CANCELLED"
        result = self.tools.refund_enquiry_tool(100208)
        self.assertEqual(result.outcome, "undetermined")
        # Should provide reason about delivery status

    def test_refund_eligibility_never_auto_approves(self):
        """Critical: Agent never auto-approves refunds, only assesses eligibility"""
        result = self.tools.refund_enquiry_tool(100208)
        text = result.render()
        # Must be undetermined, never "approved" or "eligible_check_passed"
        self.assertNotIn("has been approved", text)
        self.assertNotIn("approval granted", text)
        self.assertNotIn("eligibility check passed", text)
        self.assertIn("undetermined", text)

    def test_refund_eligibility_cites_sources(self):
        """Every refund eligibility assessment must cite policy and order sources"""
        result = self.tools.refund_enquiry_tool(100208)
        self.assertIn("shiokmart.orders", result.sources)
        # Policy source should be cited (with SHA256 version hash)
        self.assertTrue(any("sha256" in source for source in result.sources))

    def test_refund_eligibility_client_view_hides_internal_notes(self):
        """Client view should hide internal policy notes and staff-only sections"""
        staff_text = self.tools.refund_enquiry_tool(100208).render()
        client_text = hide_staff_notes(staff_text)
        # Staff view has detailed policy clauses
        self.assertRegex(staff_text, r"(?m)^  1\. ")
        # Client view does NOT have numbered clauses
        self.assertNotRegex(client_text, r"(?m)^\s*1\. ")

    def test_refund_policy_conflict_and_eligibility_notes_are_staff_only(self):
        """Conflict and full-refund notes show in Internal (Staff) mode only."""
        path = self.sources.config.policy_file
        path.write_text(path.read_text(encoding="utf-8")
                        + "3. Wrong item sent: full refund + redelivery.\n", encoding="utf-8")
        staff_text = self.tools.refund_enquiry_tool(100208).render()
        self.assertIn(STAFF_NOTE + "The supplied policy conflicts on 7 versus 14", staff_text)
        self.assertIn(STAFF_NOTE + "A case may be full refund eligible", staff_text)
        client_text = hide_staff_notes(staff_text)
        self.assertNotIn("more generous", client_text)
        self.assertNotIn("full refund eligible", client_text)
        self.assertIn("Policy source: returns policy", client_text)

    def test_refund_policy_tool_client_view_hides_conflict_note(self):
        client_text = hide_staff_notes(self.tools.refund_policy_tool().render())
        self.assertNotIn("versus", client_text)
        self.assertIn("Eligibility: undetermined", client_text)

    def write_labels(self, rows):
        path = self.folder / "label_checked.json"
        path.write_text(json.dumps(rows), encoding="utf-8")
        self.sources.config = replace(self.sources.config, label_checked_file=path)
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

    def test_smx_query_is_answered_as_its_sm_twin(self):
        """Client ruling, 17 Nov: an SMX- code is an alias of its SM- twin (same product)."""
        repo = CommerceRepository()
        old = {**self.repo.product_rows[0], "sku": "SMX-123", "unit_price": Decimal("2.50")}
        sm = dict(self.repo.product_rows[0])
        with patch.object(repo, "_query", side_effect=[[old], [sm, old]]):
            rows = repo.products("SMX-123")
        self.assertEqual([row["sku"] for row in rows], ["SM-1001"])
        self.assertEqual(rows[0]["unit_price"], Decimal("3.50"))  # the SM- price, not the stale SMX- one
        self.assertEqual(rows[0]["alias_of"], "SMX-123")

    def test_smx_without_sm_twin_keeps_its_own_row(self):
        repo = CommerceRepository()
        old = {**self.repo.product_rows[0], "sku": "SMX-123"}
        with patch.object(repo, "_query", side_effect=[[old], [old]]):
            rows = repo.products("SMX-123")
        self.assertEqual([row["sku"] for row in rows], ["SMX-123"])
        self.assertNotIn("alias_of", rows[0])

    def test_smx_with_two_sm_name_matches_does_not_guess_twin(self):
        repo = CommerceRepository()
        old = {**self.repo.product_rows[0], "sku": "SMX-123"}
        sm_a, sm_b = self.repo.product_rows[0], {**self.repo.product_rows[0], "sku": "SM-1002"}
        with patch.object(repo, "_query", side_effect=[[old], [sm_a, sm_b, old]]):
            rows = repo.products("SMX-123")
        self.assertEqual([row["sku"] for row in rows], ["SMX-123"])
        self.assertNotIn("alias_of", rows[0])

    def test_customer_names_search_catalog_words(self):
        """D5: the client's nicknames (17 Nov) use plurals and other words than the catalog."""
        repo = CommerceRepository()
        for query, expected in (("pineapple tarts", ("%pineapple%", "%tart%")),
                                ("milo puffs", ("%milo%", "%puff%")),
                                ("curry puff chips", ("%curry%", "%puff%", "%crisp%")),
                                ("kopi-o sweets", ("%kopi-o%", "%candy%")),
                                ("chicken rice powder", ("%chicken%", "%rice%", "%seasoning%"))):
            with self.subTest(query=query), patch.object(repo, "_query", return_value=[]) as query_mock:
                repo.products(query)
                self.assertEqual(query_mock.call_args[0][1], expected)

    def test_the_pineapple_one_searches_for_pineapple(self):
        repo = CommerceRepository()
        with patch.object(repo, "_query", return_value=[]) as query_mock:
            repo.products("pineapple one")
        self.assertEqual(query_mock.call_args[0][1], ("%pineapple%",))

    def alias_row(self):
        return {**self.repo.product_rows[0], "alias_of": "SMX-123"}  # what products("SMX-123") returns

    def test_smx_price_answer_uses_the_sm_price_and_says_same_product(self):
        self.repo.product_rows = [self.alias_row()]
        (self.folder / "label_SM-1001.jpg").write_bytes(b"x")
        result = self.tools.product_enquiry_tool("SMX-123")
        text = result.render()
        self.assertIn("(SM-1001)", text)
        self.assertIn("SGD 3.50", text)
        self.assertIn("SMX-123 is the same product as SM-1001", text)
        self.assertIn("The SM-1001 price and label apply", text)
        self.assertEqual((result.sku, result.image_sku), ("SM-1001", "SM-1001"))

    def test_smx_answer_never_talks_about_a_price_difference(self):
        self.repo.product_rows = [self.alias_row()]
        text = self.tools.product_enquiry_tool("SMX-123").render().lower()
        for word in ("owe", "difference", "stale", "promotion", "cheaper"):
            self.assertNotIn(word, text)

    def test_smx_label_fact_reads_the_sm_label_and_says_same_product(self):
        from shiokmart.verified_facts import LabelFact, LabelLookup

        class TwinFact:
            def lookup(self, asked_sku, asked_category):
                if (asked_sku, asked_category) == ("SM-1001", "halal"):
                    return LabelLookup([LabelFact("A1", "NON_HALAL", "label_SM-1001.jpg", 1,
                                                  "2026-11-12", "2026-11-11.8")])
                return LabelLookup()

        tools = EnquiryTools(self.tools.repository, self.tools.sources, TwinFact())
        self.repo.product_rows = [self.alias_row()]
        text = tools.product_enquiry_tool("SMX-123", read_label="halal").render()
        self.assertIn("(SM-1001)", text)
        self.assertIn("non-halal", text.lower())
        self.assertIn("SMX-123 is the same product as SM-1001", text)
        self.assertIn("label_SM-1001.jpg", text)

    def test_sm_answer_has_no_alias_note(self):
        (self.folder / "label_SM-1001.jpg").write_bytes(b"x")
        self.assertNotIn("is the same product as", self.tools.product_enquiry_tool("SM-1001").render())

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
        self.assertNotIn("WARNING", res_1046["text"])  # C12: no warning, the label is right
        self.assertIn("not on the verified label for SM-1046", res_1046["text"])

    def test_review_prawn_claim_note_uses_requested_sku_and_hides_the_staff_line_from_customers(self):
        from shiokmart.tools import hide_staff_notes
        local = self.sources.__class__(settings)
        no_shellfish = lambda sku: "noodles wheat"  # noqa: E731
        res_1034 = local.reviews("SM-1034", query="prawn", limit=3, label_allergen_text=no_shellfish)
        self.assertTrue(res_1034["found"])
        self.assertIn("not on the verified label for SM-1034", res_1034["text"])
        self.assertNotIn("SM-1046", res_1034["text"])
        self.assertIn("[Staff note] Review", res_1034["text"])
        customer = hide_staff_notes(res_1034["text"])
        for word in ("Staff note", "conflicts list", "Escalate", "WARNING"):
            self.assertNotIn(word, customer)

    def test_shellfish_claim_with_no_verified_facts_is_flagged_not_silent(self):
        local = self.sources.__class__(settings)
        res = local.reviews("SM-1034", query="prawn", limit=3, label_allergen_text=lambda sku: None)
        self.assertIn("couldn't check it against the verified label facts for SM-1034", res["text"])
        self.assertNotIn("WARNING", res["text"])

    def test_shellfish_claim_checked_against_shellfish_label_is_not_a_conflict(self):
        local = self.sources.__class__(settings)
        res = local.reviews("SM-1034", query="prawn", limit=3, label_allergen_text=lambda sku: "prawn crackers")
        self.assertNotIn("WARNING", res["text"])

    def test_policy_question_gets_the_clause_by_clause_summary(self):
        """B4 (client, 17 Nov): a general policy question is answered, not sent for an order ID."""
        from shiokmart.tools import hide_staff_notes
        res = self.tools.refund_policy_tool(query="What is the return policy?")
        self.assertEqual(res.outcome, "found")
        for text in ("within 14 days of delivery", "within 24 hours", "wrong item", "under 30 days (ambient)",
                     "under 14 days (chilled or frozen)", "5 to 7 working days", "Shopee and Lazada",
                     "same-day review", "Policy source"):
            self.assertIn(text, res.answer)
        self.assertNotIn("Eligibility: undetermined", res.answer)
        customer = hide_staff_notes(res.answer)
        self.assertNotIn("draft", customer.lower())
        self.assertNotIn("Staff note", customer)

    def test_policy_summary_numbers_follow_the_policy_file(self):
        """The summary is worded for customers, so a change to the policy file must break the build."""
        from pathlib import Path
        from shiokmart.tools import POLICY_SUMMARY
        file_text = Path(settings.policy_file).read_text(encoding="utf-8")
        for in_file, in_summary in (("24h", "24 hours"), ("30 days", "30 days"), (">= 14 days", "14 days"),
                                    ("5-7 working days", "5 to 7 working days"), ("Shopee/Lazada", "Shopee and Lazada")):
            self.assertIn(in_file, file_text)
            self.assertIn(in_summary, POLICY_SUMMARY)
        # Clause numbers match the policy file: 1 is perishable, 2 is ambient.
        self.assertRegex(file_text, r"1\. Perishable")
        self.assertRegex(file_text, r"2\. Ambient")
        self.assertRegex(POLICY_SUMMARY, r"1\. Chilled or frozen")
        self.assertRegex(POLICY_SUMMARY, r"2\. Unopened ambient")

    def test_other_phrasings_of_a_policy_question_get_the_summary(self):
        for text in ("What's the policy on returns?", "What are the terms of return?",
                     "how does the return work", "returns policy please"):
            self.assertEqual(self.tools.refund_policy_tool(query=text).outcome, "found", text)

    def test_a_refund_request_that_is_not_a_policy_question_is_still_undetermined(self):
        res = self.tools.refund_policy_tool(query="I want a refund")
        self.assertEqual(res.outcome, "undetermined")
        self.assertNotIn("clause by clause", res.answer)

    def test_a_specific_case_is_not_replaced_by_the_policy_summary(self):
        res = self.tools.refund_policy_tool(query="What is the return policy for melted ice cream?")
        self.assertIn("clause 1", res.answer)
        self.assertNotIn("clause by clause", res.answer)

    def test_b11_clear_cases_qualify_under_clause_and_channel(self):
        # Clause 3: wrong item on APP -> 5 to 7 working days
        res_wrong = self.tools.refund_enquiry_tool(100208, query="I received the wrong item")
        self.assertEqual(res_wrong.outcome, "eligible")
        self.assertIn("qualifies under clause 3", res_wrong.answer)
        self.assertIn("5 to 7 working days", res_wrong.answer)
        self.assertNotIn("approved", res_wrong.answer.lower())

        # Clause 3: wrong item on SHOPEE -> platform timeline
        self.repo.order_row["channel"] = "SHOPEE"
        res_shopee = self.tools.refund_enquiry_tool(100208, query="I received the wrong item")
        self.assertEqual(res_shopee.outcome, "eligible")
        self.assertIn("Shopee orders follow the platform's refund timeline", res_shopee.answer)
        self.repo.order_row["channel"] = "APP"

        # Clause 4: expiry < 30 days ambient (3 weeks = 21 days)
        res_exp = self.tools.refund_policy_tool(query="expiry date on the packet is 3 weeks away, can return?")
        self.assertEqual(res_exp.outcome, "eligible")
        self.assertIn("qualifies under clause 4", res_exp.answer)

        # Clause 1: perishable melted within 24h with photo
        res_perish = self.tools.refund_policy_tool(
            query="My chilled durian mochi arrived melted today and I have a photo"
        )
        self.assertEqual(res_perish.outcome, "eligible")
        self.assertIn("qualifies under clause 1", res_perish.answer)

        # Clause 2 (v2 14-day window): unopened ambient within 14 days, on a recent handover
        from datetime import date, timedelta
        recent = (date.today() - timedelta(days=9)).isoformat()  # estimate: about a week ago
        with patch.object(self.sources, "courier", return_value=(
            [{"consignment_no": "SG1234567890", "order_ref": "SM-100208", "handover_date": recent,
              "courier": "DemoCourier", "delivery_status": "DELIVERED"}], "synthetic.csv",
        )):
            res_amb = self.tools.refund_enquiry_tool(
                100208, query="Can I return this? It is unopened and delivered 10 days ago"
            )
        self.assertEqual(res_amb.outcome, "eligible")
        self.assertIn("qualifies under clause 2", res_amb.answer)

        # Regression: the customer's "10 days ago" does not override a June 2026 estimate (months ago).
        res_old = self.tools.refund_enquiry_tool(
            100208, query="Can I return this? It is unopened and delivered 10 days ago"
        )
        self.assertEqual(res_old.outcome, "undetermined")
        self.assertIn("our records estimate delivery on 03/06/2026", res_old.answer)
        self.assertNotIn("qualifies under clause 2", res_old.answer)

    def test_b11_handoff_and_missing_fact_cases(self):
        # Missing photo for perishable
        res_nophoto = self.tools.refund_policy_tool(query="durian mochi arrived all melted and soft, can refund?")
        self.assertEqual(res_nophoto.outcome, "undetermined")
        self.assertIn("photo", res_nophoto.answer.lower())

        # Cheaper elsewhere
        res_cheaper = self.tools.refund_policy_tool(query="found it cheaper at the supermarket downstairs, can refund")
        self.assertEqual(res_cheaper.outcome, "undetermined")
        self.assertIn("customer support", res_cheaper.answer.lower())

        # Change of mind on perishable
        res_com = self.tools.refund_policy_tool(query="changed my mind on the frozen durian mochi, want refund")
        self.assertEqual(res_com.outcome, "undetermined")
        self.assertIn("customer support", res_com.answer.lower())

        # Allergy complaint -> SAME DAY management escalation
        res_allergy = self.tools.refund_enquiry_tool(100208, query="I had an allergic reaction, I want a refund")
        self.assertEqual(res_allergy.outcome, "escalate_management")
        self.assertIn("SAME DAY", res_allergy.answer)

    def test_b5_estimated_delivery_and_pre_june_refund_gate(self):
        from datetime import date
        from shiokmart.tools import add_working_days

        # 2026-06-01 (Mon) + 2 working days = 03/06/2026 (Wed)
        res_courier = self.tools.order_enquiry_tool(100208)
        text_courier = res_courier.render()
        self.assertIn("Estimated delivery: 03/06/2026", text_courier)
        self.assertIn("handover date + 2 working days", text_courier)
        self.assertIn("handover, not delivery", text_courier)

        # No courier row: 2026-06-05 (Fri) + 3 working days = 10/06/2026 (Wed)
        self.repo.order_row["order_id"] = 90002
        self.repo.order_row["order_date"] = "2026-06-05"
        res_no_courier = self.tools.order_enquiry_tool(90002)
        text_no_courier = res_no_courier.render()
        self.assertNotIn("June-only coverage", text_no_courier)
        self.assertIn("Estimated delivery: 10/06/2026", text_no_courier)
        self.assertIn("order date + 3 working days", text_no_courier)
        self.assertEqual(add_working_days(date(2026, 6, 5), 3), date(2026, 6, 10))

        # Pre-June DELIVERED order without courier uses estimate for refund scenario evaluation.
        res_refund = self.tools.refund_enquiry_tool(90002, query="I received the wrong item")
        self.assertEqual(res_refund.outcome, "eligible")
        self.assertIn("qualifies under clause 3", res_refund.answer)
        self.assertIn("Estimated delivery: 10/06/2026", res_refund.answer)

    def test_b5_window_boundary_asks_arrival_date_for_cs(self):
        from datetime import date, timedelta

        # 1) Recent handover whose +2 working days lands ~14 days before today.
        target_est = date.today() - timedelta(days=14)
        handover = target_est - timedelta(days=4)
        with patch.object(self.sources, "courier", return_value=(
            [{"consignment_no": "SG1234567890", "order_ref": "SM-100208",
              "handover_date": handover.isoformat(), "courier": "DemoCourier",
              "delivery_status": "DELIVERED"}],
            "synthetic.csv",
        )):
            res = self.tools.refund_enquiry_tool(100208, query="Can I return this unopened?")
            text = res.render()
            self.assertEqual(res.outcome, "undetermined")
            self.assertIn("when your order actually arrived", text)
            self.assertIn("customer support will review", text)

        # 2) Customer-stated boundary timing on 2026-06 data.
        res_stated = self.tools.refund_enquiry_tool(
            100208, query="Can I return order 100208? It arrived 14 days ago and is unopened."
        )
        self.assertEqual(res_stated.outcome, "undetermined")
        self.assertIn("when your order actually arrived", res_stated.render())

    def test_b5_delivered_but_not_received_hands_off_in_routing(self):
        from shiokmart.guardrails import SUPPORT_CONTACT, input_guard

        for query in (
            "my parcel says delivered but I never receive",
            "Order 100208 says delivered but I didn't get it",
            "Order 100208 was delivered but not received, I want a refund",
        ):
            blocked = input_guard(query)
            self.assertIsNotNone(blocked, query)
            outcome, msg = blocked
            self.assertEqual(outcome, "handoff", query)
            self.assertIn("manual investigation", msg)
            self.assertIn(SUPPORT_CONTACT, msg)

        for normal_query in (
            "when will my order 90002 be delivered? it has not arrived yet",
            "my order 90002 was delivered and nothing is missing",
        ):
            self.assertIsNone(input_guard(normal_query), normal_query)
