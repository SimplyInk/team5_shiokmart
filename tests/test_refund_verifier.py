"""Test refund eligibility verification."""

import pytest
from shiokmart.tools import ToolResult
from shiokmart.refund_verifier import (
    HandoffDestination,
    verify_refund_eligibility,
    format_for_client,
    format_for_staff,
    create_structured_answer,
)


class TestRefundVerification:
    """Test refund eligibility verification."""

    def test_eligible_routes_to_cs(self):
        """Eligible refund routes to customer service."""
        result = ToolResult(
            outcome="route_to_backend_cs",
            answer="Your refund is eligible.",
            sources=["shiokmart.orders"],
            business_status="route_to_backend_cs",
            order_id=12345,
            handoff_reason="Wrong item delivered",
        )
        
        verification = verify_refund_eligibility(result)
        
        assert verification.order_id == 12345
        assert verification.eligibility_status == "eligible"
        assert verification.handoff_to == HandoffDestination.ROUTE_TO_CS
        assert "WRONG_ITEM" in verification.reason_codes

    def test_allergy_escalates_to_management(self):
        """Allergy complaint escalates to management."""
        result = ToolResult(
            outcome="escalate_management",
            answer="Allergy concern escalated.",
            sources=["shiokmart.orders"],
            business_status="escalate_management",
            order_id=12345,
            handoff_reason="Allergy escalation",
        )
        
        verification = verify_refund_eligibility(result)
        
        assert verification.handoff_to == HandoffDestination.ESCALATE_MANAGEMENT
        assert "ALLERGY_ESCALATION" in verification.reason_codes

    def test_manual_review_for_missing_evidence(self):
        """Missing evidence requires manual review."""
        result = ToolResult(
            outcome="manual_review_required",
            answer="Requires specialist review.",
            sources=["shiokmart.orders"],
            business_status="manual_review_required",
            order_id=12345,
            missing_fields=["photo_evidence", "delivery_date"],
            handoff_reason="Insufficient evidence",
        )
        
        verification = verify_refund_eligibility(result)
        
        assert verification.handoff_to == HandoffDestination.MANUAL_REVIEW
        assert "incomplete_evidence" in verification.data_quality_flags
        assert len(verification.missing_fields) == 2

    def test_already_approved_no_handoff(self):
        """Already approved refund needs no handoff."""
        result = ToolResult(
            outcome="already_approved",
            answer="Refund approved.",
            sources=["shiokmart.refunds"],
            business_status="already_approved",
            order_id=12345,
        )
        
        verification = verify_refund_eligibility(result)
        
        assert verification.eligibility_status == "eligible"
        assert verification.handoff_to == HandoffDestination.NO_HANDOFF

    def test_already_rejected_no_handoff(self):
        """Already rejected refund needs no handoff."""
        result = ToolResult(
            outcome="already_rejected",
            answer="Refund rejected.",
            sources=["shiokmart.refunds"],
            business_status="already_rejected",
            order_id=12345,
        )
        
        verification = verify_refund_eligibility(result)
        
        assert verification.eligibility_status == "ineligible"
        assert verification.handoff_to == HandoffDestination.NO_HANDOFF

    def test_undetermined_eligibility(self):
        """Undetermined eligibility when missing info."""
        result = ToolResult(
            outcome="undetermined",
            answer="Cannot determine eligibility.",
            sources=["shiokmart.orders"],
            business_status="undetermined",
            order_id=12345,
            missing_fields=["delivery_date"],
        )
        
        verification = verify_refund_eligibility(result)
        
        assert verification.eligibility_status == "undetermined"


class TestClientFormatting:
    """Test formatting for client (external) view."""

    def test_client_format_eligible(self):
        """Format eligible refund for client."""
        result = ToolResult(
            outcome="route_to_backend_cs",
            answer="Your refund is eligible.",
            sources=["shiokmart.orders"],
            business_status="route_to_backend_cs",
            order_id=12345,
        )
        
        verification = verify_refund_eligibility(result)
        output = format_for_client(verification, result)
        
        assert output["order_id"] == 12345
        assert "Eligible" in output["eligibility"]
        assert "customer support" in output["next_action"].lower()
        assert "support@shiokmart.sg" in output["contact"]["email"]

    def test_client_format_escalation(self):
        """Format escalation for client."""
        result = ToolResult(
            outcome="escalate_management",
            answer="Escalated.",
            sources=["shiokmart.orders"],
            business_status="escalate_management",
            order_id=12345,
        )
        
        verification = verify_refund_eligibility(result)
        output = format_for_client(verification, result)
        
        assert "management" in output["next_action"].lower()
        assert "24 hours" in output["next_action"].lower()


class TestStaffFormatting:
    """Test formatting for staff (internal) view."""

    def test_staff_format_with_reason_codes(self):
        """Format detailed staff view with reason codes."""
        result = ToolResult(
            outcome="route_to_backend_cs",
            answer="Eligible for refund.",
            sources=["shiokmart.orders"],
            business_status="route_to_backend_cs",
            order_id=12345,
            handoff_reason="Wrong item delivered",
        )
        
        verification = verify_refund_eligibility(result)
        output = format_for_staff(verification, result)
        
        assert output["order_id"] == 12345
        assert output["eligibility_status"] == "eligible"
        assert "WRONG_ITEM" in output["reason_codes"]
        assert output["handoff_to"] == "route_to_cs"

    def test_staff_format_with_flags(self):
        """Format staff view with data quality flags."""
        result = ToolResult(
            outcome="manual_review_required",
            answer="Requires review.",
            sources=["shiokmart.orders"],
            business_status="manual_review_required",
            order_id=12345,
            missing_fields=["photo_evidence"],
        )
        
        verification = verify_refund_eligibility(result)
        output = format_for_staff(verification, result)
        
        assert "incomplete_evidence" in output["data_quality_flags"]
        assert "photo_evidence" in output["missing_fields"]


class TestStructuredAnswer:
    """Test creating complete structured answers."""

    def test_structured_answer_client_mode(self):
        """Create structured answer in client mode."""
        result = ToolResult(
            outcome="route_to_backend_cs",
            answer="Your refund is eligible.",
            sources=["shiokmart.orders"],
            business_status="route_to_backend_cs",
            order_id=12345,
        )
        
        answer = create_structured_answer(result, internal_mode=False)
        
        assert answer["mode"] == "external"
        assert answer["verification"]["eligibility"] == "eligible"
        assert answer["verification"]["handoff"] == "route_to_cs"
        assert "contact" in answer["output"]

    def test_structured_answer_staff_mode(self):
        """Create structured answer in staff mode."""
        result = ToolResult(
            outcome="escalate_management",
            answer="Escalated to management.",
            sources=["shiokmart.orders"],
            business_status="escalate_management",
            order_id=12345,
            handoff_reason="Allergy escalation",
        )
        
        answer = create_structured_answer(result, internal_mode=True)
        
        assert answer["mode"] == "internal"
        assert answer["verification"]["handoff"] == "escalate_management"
        assert "ALLERGY_ESCALATION" in answer["verification"]["reason_codes"]
        assert answer["output"]["outcome"] == "escalate_management"


class TestGoldenCases:
    """Golden test cases for refund verification."""

    def test_golden_wrong_item_route_to_cs(self):
        """GOLDEN: Wrong item → eligible, route to CS for approval."""
        result = ToolResult(
            outcome="route_to_backend_cs",
            answer="You received a different product. This is eligible for a full refund.",
            sources=["shiokmart.orders", "courier_manifest_jun2026.csv"],
            business_status="route_to_backend_cs",
            order_id=1001,
            handoff_reason="Wrong item delivered",
        )
        
        # Verify
        verification = verify_refund_eligibility(result)
        assert verification.eligibility_status == "eligible"
        assert verification.handoff_to == HandoffDestination.ROUTE_TO_CS
        assert "WRONG_ITEM" in verification.reason_codes
        
        # Client view
        client = format_for_client(verification, result)
        assert "Eligible" in client["eligibility"]
        assert "customer support" in client["next_action"].lower()
        
        # Staff view
        staff = format_for_staff(verification, result)
        assert staff["handoff_to"] == "route_to_cs"

    def test_golden_allergy_escalation(self):
        """GOLDEN: Allergy → escalate to management immediately."""
        result = ToolResult(
            outcome="escalate_management",
            answer="Your allergy concern is escalated for immediate review.",
            sources=["shiokmart.orders"],
            business_status="escalate_management",
            order_id=1002,
            handoff_reason="Allergy escalation",
        )
        
        # Verify
        verification = verify_refund_eligibility(result)
        assert verification.handoff_to == HandoffDestination.ESCALATE_MANAGEMENT
        assert "ALLERGY_ESCALATION" in verification.reason_codes
        
        # Client view
        client = format_for_client(verification, result)
        assert "management" in client["next_action"].lower()
        assert "24 hours" in client["next_action"].lower()
        
        # Staff view
        staff = format_for_staff(verification, result)
        assert staff["handoff_to"] == "escalate_management"

    def test_golden_manual_review_missing_evidence(self):
        """GOLDEN: Missing evidence → manual review required."""
        result = ToolResult(
            outcome="manual_review_required",
            answer="Your perishable claim requires photo evidence and delivery confirmation.",
            sources=["shiokmart.orders"],
            business_status="manual_review_required",
            order_id=1003,
            missing_fields=["photo_evidence", "delivery_date"],
            handoff_reason="Insufficient evidence for perishable damage",
        )
        
        # Verify
        verification = verify_refund_eligibility(result)
        assert verification.handoff_to == HandoffDestination.MANUAL_REVIEW
        assert "incomplete_evidence" in verification.data_quality_flags
        
        # Client view
        client = format_for_client(verification, result)
        assert "specialist" in client["next_action"].lower()
        assert "2-3" in client["next_action"].lower() or "business days" in client["next_action"].lower()
        
        # Staff view
        staff = format_for_staff(verification, result)
        assert staff["missing_fields"] == ["photo_evidence", "delivery_date"]

    def test_golden_already_approved_final(self):
        """GOLDEN: Already approved → no handoff, final answer."""
        result = ToolResult(
            outcome="already_approved",
            answer="Your refund SGD 45.00 has been approved. Processing in 5-7 business days.",
            sources=["shiokmart.refunds"],
            business_status="already_approved",
            order_id=1004,
        )
        
        # Verify
        verification = verify_refund_eligibility(result)
        assert verification.handoff_to == HandoffDestination.NO_HANDOFF
        assert verification.eligibility_status == "eligible"
        
        # Client view
        client = format_for_client(verification, result)
        assert "no further review" in client["next_action"].lower()
        
        # Staff view
        staff = format_for_staff(verification, result)
        assert staff["outcome"] == "already_approved"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
