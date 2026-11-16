# Refund Eligibility Verification & Handoff Routing

**Module:** `shiokmart/refund_verifier.py`  
**Tests:** `tests/test_refund_verifier.py`  
**Integration:** `shiokmart/backend.py`, `shiokmart/tools.py`

## Overview

The refund eligibility verifier provides structured, auditable decision-making for refund requests. It transforms raw tool results into verified decisions with clear handoff routing.

**Key separation:**
- **External (Client) View:** Simple, action-focused, no policy internals
- **Internal (Staff) View:** Detailed decision factors, reason codes, data quality flags

## Architecture

```
Tool Result (from refund_enquiry_tool)
    ↓
verify_refund_eligibility()
    ↓
RefundEligibilityVerification (structured check)
    ├─→ format_for_client() → Simple output for customer
    ├─→ format_for_staff() → Detailed output for staff
    └─→ create_structured_answer() → Both views
```

## Handoff Destinations

| Destination | When Used | Action |
|---|---|---|
| `route_to_cs` | Eligible for approval | Customer Service approves/processes |
| `manual_review` | Needs verification | Specialist reviews evidence |
| `escalate_management` | Safety/policy override | Management handles immediately |
| `no_handoff` | Decision final | No further action needed |

## Usage Examples

### Basic Verification

```python
from shiokmart.tools import EnquiryTools
from shiokmart.refund_verifier import verify_refund_eligibility

# Get refund eligibility check
tools = EnquiryTools()
result = tools.refund_enquiry_tool(order_id=12345)

# Verify and structure the result
verification = verify_refund_eligibility(result)

print(f"Order {verification.order_id}:")
print(f"  Status: {verification.eligibility_status}")
print(f"  Handoff: {verification.handoff_to}")
print(f"  Reason Codes: {verification.reason_codes}")
```

### Client-Facing Output

```python
from shiokmart.refund_verifier import verify_refund_eligibility, format_for_client

verification = verify_refund_eligibility(result)
client_output = format_for_client(verification, result)

# Output structure:
# {
#   "order_id": 12345,
#   "eligibility": "Eligible for Review",
#   "handoff_destination": "route_to_cs",
#   "next_action": "Our customer support team will review your request within 24-48 hours.",
#   "contact": {"email": "support@shiokmart.sg", "phone": "+65 6XXX XXXX", ...}
# }
```

### Staff Internal View

```python
from shiokmart.refund_verifier import verify_refund_eligibility, format_for_staff

verification = verify_refund_eligibility(result)
staff_output = format_for_staff(verification, result)

# Contains:
# - eligibility_status, handoff_to
# - reason_codes: ["WRONG_ITEM", "ALLERGY_ESCALATION", etc.]
# - missing_fields: ["photo_evidence", "delivery_date", ...]
# - data_quality_flags: ["refund_exceeds_order_total", ...]
# - Full policy details and raw answer
```

### Complete Structured Response

```python
from shiokmart.refund_verifier import create_structured_answer

# Customer view
response = create_structured_answer(result, internal_mode=False)
print(response["output"]["next_action"])

# Staff view
response = create_structured_answer(result, internal_mode=True)
print(response["output"]["reason_codes"])
```

## Eligibility Statuses

| Status | Meaning | Handoff |
|---|---|---|
| `eligible` | Meets refund policy requirements | route_to_cs / no_handoff |
| `ineligible` | Does not meet requirements | no_handoff |
| `undetermined` | Needs more information | manual_review / route_to_cs |

## Reason Codes

These codes explain why a decision was made:

- `WRONG_ITEM` - Customer received different product
- `ALLERGY_ESCALATION` - Safety-critical allergy concern
- `COURIER_ISSUE` - Delivery problem (lost, returned, exception)
- `PERISHABLE_DAMAGE` - Damage to perishable item
- `EXPIRY_ISSUE` - Product expiry concern

## Data Quality Flags

Flags indicate potential data issues affecting decision confidence:

- `refund_exceeds_order_total` - Recorded refunds > order amount
- `incomplete_evidence` - Missing photos, dates, or other evidence

## Golden Test Cases

All test cases in `tests/test_refund_verifier.py`:

1. **test_golden_wrong_item_route_to_cs**
   - Wrong item delivered → eligible, route to CS

2. **test_golden_allergy_escalation**
   - Allergy complaint → escalate to management

3. **test_golden_manual_review_missing_evidence**
   - Missing evidence → manual review required

4. **test_golden_already_approved_final**
   - Already approved → no handoff, final

## Backend Integration

In `shiokmart/backend.py`:

```python
from shiokmart.tools import EnquiryTools
from shiokmart.refund_verifier import verify_refund_eligibility, create_structured_answer

def execute_refund_tool(state: ChatState) -> ChatState:
    order_id = state["order_id"]
    tools = EnquiryTools()
    result = tools.refund_enquiry_tool(order_id)
    
    # Verify eligibility
    verification = verify_refund_eligibility(result)
    state["handoff_to"] = verification.handoff_to.value
    
    # Create appropriate output
    internal_mode = internal_review_mode_enabled()
    response = create_structured_answer(result, internal_mode=internal_mode)
    
    state["answer"] = response["output"]
    state["outcome"] = result.outcome
    
    return state
```

## Testing

Run all tests:
```bash
pytest tests/test_refund_verifier.py -v
```

Expected output: **16 passed** (all golden cases + unit tests)

## Future Enhancements

- Policy versioning with audit trail
- SLA monitoring per handoff destination
- Decision analytics dashboard
- Appeal tracking with new evidence
- Automated escalation based on order value/urgency

## Summary

The refund eligibility verifier ensures:
- ✅ Consistent, structured decisions
- ✅ Clear separation (external vs. internal views)
- ✅ Auditable reason codes
- ✅ Flexible handoff routing
- ✅ Data quality flags for edge cases
- ✅ All decisions tested with golden cases
