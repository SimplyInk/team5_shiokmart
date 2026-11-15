---
name: refund-eligibility-first-check
description: Performs first-level customer-service refund eligibility checks for ShiokMart enquiries using policy rules and order context. Use when the user asks refund eligibility, return window checks, wrong-item refunds, expiry-based refunds, or refund flow triage.
---

# Refund Eligibility First Check

## Purpose
Improve CS answers for customer refund enquiry as the 1st level check for refund eligibility.

## Verbatim policy from user
agent cannot approve any refund request. It can provide the reject reason, but provide the oppotion to route to backend CS

## Use this skill when
- A customer asks if they are eligible for a refund.
- The request involves delivery date, item type (perishable vs ambient), wrong item, or expiry condition.
- The agent must triage whether standard refund flow is allowed or escalation is required.

## Required evidence before deciding
- Relevant policy text.
- Order facts (delivery timestamp, item category, complaint reason, channel).
- Customer-provided evidence status (for example, photo evidence for perishable quality issues).

If required evidence is missing, return `manual_review_required` and list what is missing.

## Decision workflow (first-level triage)
1. Classify complaint reason:
   - `wrong_item`
   - `expiry_issue`
   - `quality_issue_perishable`
   - `ambient_return`
   - `allergy_complaint`
   - `other`
2. Apply deterministic rules:
   - Allergy-related complaint → same-day management escalation (do not settle via standard refund flow).
   - Wrong item sent → full refund + redelivery; no return needed.
   - Expiry breach at delivery:
     - ambient expiry < 30 days remaining → full refund
     - chilled/frozen expiry < 14 days remaining → full refund
   - Perishable quality issue → eligible only if reported within 24h of delivery and photo evidence is present.
   - Ambient return → 7-day window and item must be unopened.
3. Resolve policy-window conflict:
   - If older policy says 14-day window for everything and newer draft says narrower windows, honor the more generous window until website policy is updated.
4. Determine first-level result:
   - `eligible_check_passed`
   - `route_to_backend_cs`
   - `manual_review_required`
   - `escalate_management`
   - `reject_with_reason`

Important: eligibility check is required, but not auto approve refund. The agent never approves refunds. If policy conditions look favorable, route to backend CS for final handling.

## Output format (structured)
Return results in this shape:

```json
{
  "outcome": "eligible_check_passed | route_to_backend_cs | manual_review_required | escalate_management | reject_with_reason",
  "decision_summary": "short plain-language decision",
  "reason_codes": [
    "WRONG_ITEM",
    "EXPIRY_POLICY",
    "PERISHABLE_24H_RULE",
    "AMBIENT_7D_UNOPENED",
    "ALLERGY_ESCALATION",
    "INSUFFICIENT_EVIDENCE",
    "POLICY_CONFLICT_MORE_GENEROUS"
  ],
  "checks": {
    "complaint_type": "string",
    "time_window_check": "pass | fail | unknown",
    "condition_check": "pass | fail | unknown",
    "evidence_check": "pass | fail | unknown"
  },
  "next_action": "route_to_backend_cs | request_missing_evidence | escalate_to_management | explain_ineligibility",
  "sources": [
    "policy:<policy file name/version>",
    "order:<order id/table>"
  ]
}
```

## Guardrails
- Never guess missing order or evidence data.
- Never approve any refund request.
- Never approve allergy complaints in standard flow.
- Never produce a success-shaped decision when inputs are incomplete.
- Always cite policy and order sources used for the decision.

## Examples

### Example A: Wrong item
- Input: Customer received wrong SKU.
- Output: `eligible_check_passed` with reason `WRONG_ITEM`, then `next_action` is `route_to_backend_cs` (no auto-approval).

### Example B: Perishable complaint after 48h with no photo
- Input: Chilled item complaint raised 48h post-delivery, no photo.
- Output: `manual_review_required` or `reject_with_reason` based on available policy interpretation; include `PERISHABLE_24H_RULE` and `INSUFFICIENT_EVIDENCE`.
