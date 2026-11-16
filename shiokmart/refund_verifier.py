"""Refund eligibility verification and handoff routing.

Verifies refund eligibility decisions and routes to appropriate handlers:
- route_to_cs: Customer Service handles approval/denial
- manual_review: Specialist review required
- escalate_management: Management override needed

Separation of concerns:
- External (Client) view: Clean, simple, action-focused
- Internal (Staff) view: Policy details, reason codes, data quality flags
"""

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any, Literal

from shiokmart.tools import ToolResult


class HandoffDestination(str, Enum):
    """Where refund case should be routed."""
    ROUTE_TO_CS = "route_to_cs"
    MANUAL_REVIEW = "manual_review"
    ESCALATE_MANAGEMENT = "escalate_management"
    NO_HANDOFF = "no_handoff"


@dataclass
class RefundEligibilityVerification:
    """Structured verification result for a refund eligibility check.
    
    Per SKILL.md output format specification.
    """
    order_id: int
    eligibility_status: Literal["eligible", "ineligible", "undetermined"]
    handoff_to: HandoffDestination
    reason_codes: list[str]
    missing_fields: list[str]
    data_quality_flags: list[str]
    timestamp: str
    decision_summary: str = ""
    complaint_type: str = ""
    time_window_check: str = "unknown"
    condition_check: str = "unknown"
    evidence_check: str = "unknown"
    next_action: str = ""


def verify_refund_eligibility(tool_result: ToolResult) -> RefundEligibilityVerification:
    """Verify and structure a refund eligibility result.
    
    Transforms ToolResult (from refund_eligibility_check in tools.py) into
    RefundEligibilityVerification with full decision metadata per SKILL.md.
    
    Returns a structured verification with:
    - eligibility_status: eligible, ineligible, or undetermined
    - handoff_to: where the case should be routed
    - reason_codes: internal codes explaining decision
    - data_quality_flags: any data issues found
    - decision_summary: human-readable summary
    - complaint_type: what kind of complaint
    - time_window_check, condition_check, evidence_check: pass/fail/unknown
    - next_action: what should happen next
    """
    order_id = tool_result.order_id or 0
    outcome = tool_result.outcome
    business_status = tool_result.business_status or outcome
    
    # Determine eligibility status from outcome
    if outcome in {"already_approved", "eligible", "route_to_backend_cs", "route_to_cs", "eligible_check_passed"}:
        eligibility_status = "eligible"
    elif outcome in {"already_rejected", "ineligible", "reject_with_reason"}:
        eligibility_status = "ineligible"
    else:
        eligibility_status = "undetermined"
    
    # Determine handoff destination
    if outcome in {"already_approved", "already_rejected", "pending_review"}:
        handoff_to = HandoffDestination.NO_HANDOFF
    elif outcome == "escalate_management":
        handoff_to = HandoffDestination.ESCALATE_MANAGEMENT
    elif business_status in {"manual_review_required", "manual_review"}:
        handoff_to = HandoffDestination.MANUAL_REVIEW
    elif business_status in {"route_to_backend_cs", "route_to_cs", "eligible_check_passed"}:
        handoff_to = HandoffDestination.ROUTE_TO_CS
    else:
        # Default based on eligibility
        handoff_to = HandoffDestination.ROUTE_TO_CS if eligibility_status == "eligible" else HandoffDestination.NO_HANDOFF
    
    # Extract data quality flags
    data_quality_flags = []
    if tool_result.handoff_reason and "exceed" in tool_result.handoff_reason.lower():
        data_quality_flags.append("refund_exceeds_order_total")
    if tool_result.missing_fields:
        data_quality_flags.append("incomplete_evidence")
    
    # Reason codes from handoff reason
    reason_codes = []
    if tool_result.handoff_reason:
        if "wrong" in tool_result.handoff_reason.lower():
            reason_codes.append("WRONG_ITEM")
        if "allergy" in tool_result.handoff_reason.lower():
            reason_codes.append("ALLERGY_ESCALATION")
        if "courier" in tool_result.handoff_reason.lower():
            reason_codes.append("COURIER_ISSUE")
        if "perishable" in tool_result.handoff_reason.lower():
            reason_codes.append("PERISHABLE_DAMAGE")
        if "expiry" in tool_result.handoff_reason.lower():
            reason_codes.append("EXPIRY_ISSUE")
    
    # Build decision summary from answer
    decision_summary = tool_result.answer.split("\n")[0][:100] if tool_result.answer else "Eligibility determination pending"
    
    # Determine complaint type from reason codes
    complaint_type = "other"
    if "WRONG_ITEM" in reason_codes:
        complaint_type = "wrong_item"
    elif "ALLERGY_ESCALATION" in reason_codes:
        complaint_type = "allergy_complaint"
    elif "EXPIRY_ISSUE" in reason_codes:
        complaint_type = "expiry_issue"
    elif "PERISHABLE_DAMAGE" in reason_codes:
        complaint_type = "quality_issue_perishable"
    elif "COURIER_ISSUE" in reason_codes:
        complaint_type = "courier_issue"
    
    # Map outcome to checks
    time_window_check = "unknown"
    condition_check = "unknown"
    evidence_check = "unknown"
    
    if outcome in {"eligible_check_passed", "route_to_backend_cs"}:
        time_window_check = "pass"
        condition_check = "pass"
        evidence_check = "pass"
    elif outcome == "reject_with_reason":
        if "window" in tool_result.handoff_reason.lower() or "time" in tool_result.handoff_reason.lower():
            time_window_check = "fail"
        else:
            condition_check = "fail"
    elif outcome == "manual_review_required":
        evidence_check = "fail"
    
    # Map outcome to next_action per SKILL.md
    next_action_map = {
        "eligible_check_passed": "route_to_backend_cs",
        "route_to_backend_cs": "route_to_backend_cs",
        "manual_review_required": "request_missing_evidence",
        "escalate_management": "escalate_to_management",
        "reject_with_reason": "explain_ineligibility",
        "already_approved": None,
        "already_rejected": None,
        "pending_review": None,
    }
    next_action = next_action_map.get(outcome, "")
    
    return RefundEligibilityVerification(
        order_id=order_id,
        eligibility_status=eligibility_status,
        handoff_to=handoff_to,
        reason_codes=reason_codes,
        missing_fields=tool_result.missing_fields,
        data_quality_flags=data_quality_flags,
        timestamp=datetime.now().isoformat(),
        decision_summary=decision_summary,
        complaint_type=complaint_type,
        time_window_check=time_window_check,
        condition_check=condition_check,
        evidence_check=evidence_check,
        next_action=next_action or "",
    )


def format_for_client(verification: RefundEligibilityVerification, 
                      tool_result: ToolResult) -> dict[str, Any]:
    """Format refund eligibility result for external (client) view.
    
    Returns simple, action-focused output suitable for customers.
    """
    # Simple eligibility message for customer
    eligibility_map = {
        "eligible": "Eligible for Review",
        "ineligible": "Not Eligible",
        "undetermined": "Needs More Information",
    }
    
    # Action message based on handoff
    action_map = {
        HandoffDestination.ROUTE_TO_CS: "Our customer support team will review your request within 24-48 hours.",
        HandoffDestination.MANUAL_REVIEW: "Our specialist team will review your case, typically taking 2-3 business days.",
        HandoffDestination.ESCALATE_MANAGEMENT: "Your case has been escalated to management for priority review within 24 hours.",
        HandoffDestination.NO_HANDOFF: "Your refund status is final. No further review is needed.",
    }
    
    return {
        "order_id": verification.order_id,
        "eligibility": eligibility_map.get(verification.eligibility_status, "Undetermined"),
        "handoff_destination": verification.handoff_to.value,
        "next_action": action_map.get(verification.handoff_to, "Pending review"),
        "contact": {
            "email": "support@shiokmart.sg",
            "phone": "+65 6XXX XXXX",
            "hours": "Mon-Fri, 9AM-6PM"
        }
    }


def format_for_staff(verification: RefundEligibilityVerification,
                     tool_result: ToolResult) -> dict[str, Any]:
    """Format refund eligibility result for internal (staff) view.
    
    Returns detailed information for staff handling the case.
    """
    return {
        "order_id": verification.order_id,
        "eligibility_status": verification.eligibility_status,
        "handoff_to": verification.handoff_to.value,
        "reason_codes": verification.reason_codes,
        "missing_fields": verification.missing_fields,
        "data_quality_flags": verification.data_quality_flags,
        "timestamp": verification.timestamp,
        "outcome": tool_result.outcome,
        "business_status": tool_result.business_status,
        "handoff_reason": tool_result.handoff_reason,
        "raw_answer": tool_result.answer,
        "sources": tool_result.sources,
    }


def create_structured_answer(tool_result: ToolResult, 
                              internal_mode: bool = False) -> dict[str, Any]:
    """Create complete structured response per SKILL.md output format.
    
    Args:
        tool_result: ToolResult from refund_eligibility_check
        internal_mode: True for staff view, False for client view
    
    Returns:
        Dict with full verification structure per SKILL.md specification:
        {
            "outcome": "eligible_check_passed | route_to_backend_cs | ...",
            "decision_summary": "short plain-language decision",
            "reason_codes": ["WRONG_ITEM", ...],
            "checks": {
                "complaint_type": "string",
                "time_window_check": "pass | fail | unknown",
                "condition_check": "pass | fail | unknown",
                "evidence_check": "pass | fail | unknown"
            },
            "next_action": "route_to_backend_cs | request_missing_evidence | ...",
            "sources": ["policy:<name>", "order:<id/table>"],
            "output": { client or staff formatted view }
        }
    """
    verification = verify_refund_eligibility(tool_result)
    
    return {
        "outcome": verification.handoff_to.value,  # The routing decision
        "decision_summary": verification.decision_summary,
        "reason_codes": verification.reason_codes,
        "checks": {
            "complaint_type": verification.complaint_type,
            "time_window_check": verification.time_window_check,
            "condition_check": verification.condition_check,
            "evidence_check": verification.evidence_check,
        },
        "next_action": verification.next_action,
        "sources": tool_result.sources,
        "mode": "internal" if internal_mode else "external",
        "verification": {
            "order_id": verification.order_id,
            "eligibility": verification.eligibility_status,
            "handoff": verification.handoff_to.value,
            "reason_codes": verification.reason_codes,
            "missing_fields": verification.missing_fields,
            "data_quality_flags": verification.data_quality_flags,
        },
        "output": format_for_staff(verification, tool_result) if internal_mode else format_for_client(verification, tool_result),
    }
