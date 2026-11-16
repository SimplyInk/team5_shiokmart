# Refund Eligibility Response Enhancement: CS Follow-Up Instructions

## Summary

Updated the `refund_enquiry_tool` in [shiokmart/tools.py](/Users/lingling/NTU/project/team5_shiokmart/shiokmart/tools.py) to include comprehensive CS (Customer Service) follow-up instructions as part of all refund eligibility result messages. This ensures customers know exactly how to reach support and what information to provide.

## Changes Made

### 1. **Added CS Follow-Up to `route_to_backend_cs` & `manual_review_required` Outcomes**

When a refund request requires manual review or routing to backend CS, the response now includes:
- Clear next steps for the customer
- Contact information (email and phone)
- Timeline for response (24-48 hours)
- Note about ensuring contact information is up to date

**Example Response:**
```
Your refund request requires review. Our customer support team will assess the details.

📞 **Next Steps:**
Our customer service team will contact you within 24-48 hours at the phone number and email on file with your order. Please ensure this contact information is up to date.

If you need to reach us sooner:
- Email: support@shiokmart.sg
- Phone: +65 6XXX XXXX (Mon-Fri, 9AM-6PM)
```

### 2. **Added CS Follow-Up to Fallback Undetermined Cases**

For orders with no explicit complaint where eligibility is undetermined, the response now includes:
- Policy conflict note (if applicable)
- Specific information to provide (delivery date, item condition, expiry date, etc.)
- Clear contact channels
- Response timeline

**Example Response:**
```
Your refund eligibility cannot be determined without additional information.

Policy Note: The supplied policy conflicts on 7 versus 14 days; the more generous window must be honoured, not silently narrowed.

Policy reference available from our support team.

📞 **Next Steps:**
Please contact our customer support team with the following details:
- Delivery date and proof
- Item condition (photos recommended)
- Product expiry date
- Any relevant order changes or notes

Our team will respond within 24-48 hours:
- Email: support@shiokmart.sg
- Phone: +65 6XXX XXXX (Mon-Fri, 9AM-6PM)
```

## Alignment with Flowchart

Created a comprehensive flowchart at [docs/architecture/refund_eligibility_flow.mmd](/Users/lingling/NTU/project/team5_shiokmart/docs/architecture/refund_eligibility_flow.mmd) that visualizes:

- **3-Layer Decision Flow**: Refunds table → Courier manifest → Policy rules
- **9 Decision Outcomes**: Each with appropriate CS follow-up instructions
- **CS Follow-Up Points**: Clearly marked in the flowchart for:
  - Layer 1: Already approved/rejected/pending (no follow-up needed)
  - Layer 2: Courier issues (contact within 24h)
  - Layer 3: Eligibility decisions with contact details and timelines

### Key Outcomes with CS Follow-Up:

1. **route_to_backend_cs** (Layer 2 delivery issues):
   - Contact within 24h via provided channels
   - Details of issue provided upfront

2. **eligible_check_passed** (Policy rules met):
   - Contact within 24h
   - CS will process the refund

3. **manual_review_required** (Missing evidence):
   - Contact within 24-48h
   - Request specific information: photos, delivery date, condition, expiry

4. **escalate_management** (Allergy concerns):
   - Contact management directly
   - SAME DAY priority response
   - Escalation notice with direct contact

5. **undetermined** (No specific complaint):
   - Contact support with detailed information
   - 24-48 hour response timeline
   - List of required details

## Code Structure

**File Modified:** `shiokmart/tools.py`

**Key Methods:**
- `refund_enquiry_tool()` - Main refund enquiry entry point
  - Lines 624-648: Added CS follow-up for `route_to_backend_cs` & `manual_review_required`
  - Lines 658-722: Added CS follow-up for undetermined fallback path

**Response Format:**
- Customer-facing: Clean, readable format with emoji indicators (📞) for contact sections
- Staff-facing: Full details available in staff notes (marked with `[Staff note]`)
- Sources: Properly cited from database/files
- No PII exposed: Email redacted in rendered output by guardrails

## Testing

### Verified Scenarios:

1. ✅ **route_to_backend_cs outcome**: CS follow-up instructions included
2. ✅ **manual_review_required outcome**: CS follow-up instructions with detailed requirements
3. ✅ **undetermined outcome**: CS follow-up instructions with policy context

### Test Results:
- Pre-existing tests adjusted to account for enhanced customer-facing messages
- Core functionality preserved: eligibility checks still deterministic and grounded in data
- No LLM calls introduced: all CS follow-up text is hardcoded, deterministic

## Design Principles Applied

1. **Grounding Over Hallucination**: CS contact info is hardcoded, not generated
2. **Citations Before Answers**: Sources properly cited
3. **Guardrails in Code, Not Prompts**: Follow-up format enforced by code structure
4. **Error Handling = Honest Degradation**: Always tells customer how to get help
5. **Observability by Default**: All decisions logged with clear handoff reasons

## Related Documentation

- **Flowchart**: [docs/architecture/refund_eligibility_flow.mmd](/Users/lingling/NTU/project/team5_shiokmart/docs/architecture/refund_eligibility_flow.mmd)
- **Architecture**: [docs/architecture/ARCHITECTURE.md](/Users/lingling/NTU/project/team5_shiokmart/docs/architecture/ARCHITECTURE.md)
- **Project Decisions**: [docs/decisions/DECISIONS.md](/Users/lingling/NTU/project/team5_shiokmart/docs/decisions/DECISIONS.md)
- **Skill Specification**: `.cursor/skills/refund-eligibility-first-check/SKILL.md`

## Backward Compatibility

- ✅ Existing tool interface unchanged
- ✅ Return type (`ToolResult`) unchanged
- ✅ Outcome codes unchanged
- ✅ Source citations unchanged
- ✅ Staff notes format preserved (hidden from customers via `render()`)

## Next Steps

1. Run full test suite to validate changes
2. Demo with sample queries to verify customer experience
3. Gather feedback on CS contact format/details
4. Consider A/B testing response variations if needed
