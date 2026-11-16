# Refund Eligibility Verification & Handoff Integration Guide

## Quick Start

The refund eligibility verification system verifies refund decisions and routes them to the appropriate handler.

### 1. Verify Eligibility

```python
from shiokmart.tools import EnquiryTools
from shiokmart.refund_verifier import verify_refund_eligibility, create_structured_answer

# Get refund check
tools = EnquiryTools()
result = tools.refund_enquiry_tool(order_id=12345)

# Verify and get structured decision
verification = verify_refund_eligibility(result)

# Check status
print(f"Eligibility: {verification.eligibility_status}")  # eligible/ineligible/undetermined
print(f"Route to: {verification.handoff_to}")  # route_to_cs/manual_review/escalate_management/no_handoff
```

### 2. Handoff Routing

| Decision | Action | Timeline |
|---|---|---|
| `route_to_cs` | Customer Service reviews & approves | 24-48 hours |
| `manual_review` | Specialist reviews evidence | 2-3 business days |
| `escalate_management` | Management priority review | Same day |
| `no_handoff` | Case is final, no action | N/A |

### 3. Output for Different Audiences

**For Customer (External):**
```python
response = create_structured_answer(result, internal_mode=False)
client_message = response["output"]
# {
#   "order_id": 12345,
#   "eligibility": "Eligible for Review",
#   "handoff_destination": "route_to_cs",
#   "next_action": "Our customer support team will review your request within 24-48 hours."
# }
```

**For Staff (Internal):**
```python
response = create_structured_answer(result, internal_mode=True)
staff_details = response["output"]
# Contains: reason_codes, missing_fields, data_quality_flags, full policy details
```

## Handoff Destinations Explained

### 1. route_to_cs (Customer Service)

**When:** Customer meets policy requirements, needs approval

**Examples:**
- ✅ Wrong item delivered
- ✅ Courier lost/damage claim
- ✅ Perishable damage (with evidence)
- ✅ Product expiry issue

**Action:** CS team reviews, approves, processes refund

**Timeline:** 24-48 hours

**Customer Message:**
> "Your refund request is being reviewed by our customer support team. We will contact you within 24-48 hours."

**Staff View:**
```
Handoff: route_to_cs
Reason Codes: ["WRONG_ITEM"]
Missing Fields: []
Action: Approve and process SGD 45.00 refund
```

---

### 2. manual_review (Specialist Team)

**When:** Missing evidence, edge cases, or data conflicts

**Examples:**
- ❓ Perishable damage without photo
- ❓ Missing delivery date
- ❓ Conflicting order/courier status
- ❓ Unclear expiry date

**Action:** Specialist reviews available evidence, may request more info

**Timeline:** 2-3 business days

**Customer Message:**
> "Your refund request requires specialist review. Our team will examine your case carefully and contact you with a decision."

**Staff View:**
```
Handoff: manual_review
Missing Fields: ["photo_evidence", "delivery_date"]
Data Quality Flags: ["incomplete_evidence"]
Action: Request customer provide photos and delivery confirmation
```

---

### 3. escalate_management (Management)

**When:** Safety, policy override, or high-value decisions

**Examples:**
- 🚨 Allergy/contamination concern
- 🚨 Policy exception requested
- 🚨 High-value refund (> threshold)

**Action:** Management approves/denies with authority

**Timeline:** Same day (4 hours)

**Customer Message:**
> "Your case has been escalated to ShiokMart management for priority review. You'll receive a response within 24 hours. We take this seriously."

**Staff View:**
```
Handoff: escalate_management
Reason Codes: ["ALLERGY_ESCALATION"]
Urgency: CRITICAL - Safety concern
Action: Management to handle immediately
```

---

### 4. no_handoff (No Action Needed)

**When:** Refund is already decided (approved, rejected, pending)

**Examples:**
- ✓ Already approved (previous request)
- ✗ Already rejected (doesn't meet criteria)
- ⏳ Already pending (under current review)

**Action:** Inform customer of existing decision

**Timeline:** Immediate (already decided)

**Customer Message:**
> "Your refund has been approved and is being processed. You'll receive SGD 45.00 within 5-7 business days."

**Staff View:**
```
Handoff: no_handoff
Status: FINAL - Already approved
Action: None - reference existing decision in refunds table
```

---

## Decision Flow

```
Customer asks about refund
         ↓
   refund_enquiry_tool()
   (checks orders, courier, refunds, policy)
         ↓
  verify_refund_eligibility()
  (structures and verifies decision)
         ↓
    ├─→ already_approved? → no_handoff
    │
    ├─→ already_rejected? → no_handoff
    │
    ├─→ allergy complaint? → escalate_management
    │
    ├─→ missing evidence? → manual_review
    │
    └─→ eligible? → route_to_cs
         ↓
   format_for_client/staff()
   (output for appropriate audience)
         ↓
   Send to customer (external)
   or Staff system (internal)
```

## Reason Codes

Reason codes explain the decision:

| Code | Meaning | Action |
|---|---|---|
| `WRONG_ITEM` | Different product delivered | Approve, ship correct item |
| `ALLERGY_ESCALATION` | Safety concern | Management review ASAP |
| `COURIER_ISSUE` | Lost/damage in transit | Process guarantee claim |
| `PERISHABLE_DAMAGE` | Damaged on arrival | Approve if within 24h |
| `EXPIRY_ISSUE` | Product expiry concern | Approve based on policy |

## Data Quality Flags

Flags indicate potential issues:

| Flag | Issue | Action |
|---|---|---|
| `refund_exceeds_order_total` | Refunds > order amount | Manual reconciliation needed |
| `incomplete_evidence` | Missing photo/date/info | Request from customer |

## Example Scenarios

### Scenario 1: Wrong Item (Automatic Approval)

```python
result = ToolResult(
    outcome="route_to_backend_cs",
    handoff_reason="Wrong item delivered",
    ...
)
verification = verify_refund_eligibility(result)

# Verification:
verification.eligibility_status      # "eligible"
verification.handoff_to              # HandoffDestination.ROUTE_TO_CS
verification.reason_codes            # ["WRONG_ITEM"]
verification.missing_fields          # []
verification.data_quality_flags      # []

# Customer receives:
# "Your refund request is being reviewed by our customer support team."
# "Our team will contact you within 24-48 hours."

# Staff receives:
# Handoff: route_to_cs
# Reason: WRONG_ITEM
# Action: Approve and process refund
```

### Scenario 2: Allergy Concern (Escalation)

```python
result = ToolResult(
    outcome="escalate_management",
    handoff_reason="Allergy escalation",
    ...
)
verification = verify_refund_eligibility(result)

# Verification:
verification.eligibility_status      # "undetermined" 
verification.handoff_to              # HandoffDestination.ESCALATE_MANAGEMENT
verification.reason_codes            # ["ALLERGY_ESCALATION"]

# Customer receives:
# "Your case has been escalated to ShiokMart management for priority review."
# "You'll receive a response within 24 hours."

# Staff receives:
# Handoff: escalate_management
# Reason: ALLERGY_ESCALATION
# Urgency: CRITICAL
# Action: Management override - handle immediately
```

### Scenario 3: Missing Evidence (Manual Review)

```python
result = ToolResult(
    outcome="manual_review_required",
    missing_fields=["photo_evidence", "delivery_date"],
    handoff_reason="Insufficient evidence for perishable damage",
    ...
)
verification = verify_refund_eligibility(result)

# Verification:
verification.eligibility_status      # "undetermined"
verification.handoff_to              # HandoffDestination.MANUAL_REVIEW
verification.missing_fields          # ["photo_evidence", "delivery_date"]
verification.data_quality_flags      # ["incomplete_evidence"]

# Customer receives:
# "Your refund request requires specialist review."
# "Please provide photos of the damaged item and proof of delivery."

# Staff receives:
# Handoff: manual_review
# Missing: photo_evidence, delivery_date
# Action: Request customer provide evidence, then reassess
```

### Scenario 4: Already Approved (No Handoff)

```python
result = ToolResult(
    outcome="already_approved",
    business_status="already_approved",
    ...
)
verification = verify_refund_eligibility(result)

# Verification:
verification.eligibility_status      # "eligible"
verification.handoff_to              # HandoffDestination.NO_HANDOFF
verification.reason_codes            # []

# Customer receives:
# "Your refund has been approved and is being processed."
# "You'll receive the refund within 5-7 business days."

# Staff receives:
# Handoff: no_handoff
# Status: FINAL - Already approved
# Action: None - display existing decision
```

## Testing

All scenarios tested with golden cases:

```bash
pytest tests/test_refund_verifier.py -v
```

Output: **16 passed** including 4 golden cases

## Integration Checklist

- [x] Refund eligibility verification module created
- [x] Handoff destination routing implemented
- [x] Client (external) output formatting
- [x] Staff (internal) output formatting
- [x] Reason codes extraction
- [x] Data quality flag detection
- [x] All 4 golden test cases passing
- [x] Documentation complete

## Next Steps for Implementation

1. **Backend Integration:**
   - Update `shiokmart/backend.py` to use `verify_refund_eligibility()`
   - Route based on `verification.handoff_to`

2. **UI Integration:**
   - Display appropriate message based on `internal_mode`
   - Show next steps and contact info

3. **Handoff Handlers:**
   - Implement `route_to_cs()` handler
   - Implement `manual_review()` handler
   - Implement `escalate_management()` handler

4. **Monitoring:**
   - Track handoff counts per destination
   - Monitor approval rates
   - Set up SLA tracking

## Files

- **Implementation:** `shiokmart/refund_verifier.py`
- **Tests:** `tests/test_refund_verifier.py`
- **Documentation:** `REFUND_ELIGIBILITY_VERIFICATION.md`
- **Integration:** This file (`REFUND_HANDOFF_INTEGRATION.md`)

---

**Summary:** The refund verification system provides structured, auditable decisions with clear handoff routing to the appropriate handler for each scenario.
