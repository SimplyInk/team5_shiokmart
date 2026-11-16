# Refund Eligibility Integration: Complete Package

## Overview

The refund eligibility check in `intent.py` can be enhanced to integrate with **three data sources** to provide intelligent, policy-aware answers:

1. **Refunds Table** (MySQL) — Check if refund already exists
2. **Courier Manifest** (CSV) — Check delivery status for June orders
3. **Orders Table** (MySQL) — Check delivery dates + item details for policy rules

## Documents in This Package

### 1. **REFUND_ELIGIBILITY_INTEGRATION.md**
**Full technical integration guide**
- Architecture & flow diagrams
- Complete code implementation (Step 1-4)
- Helper methods: `_check_existing_refunds()`, `_check_courier_status()`, `_apply_eligibility_rules()`
- 15+ unit tests + integration tests
- Backward compatibility & rollout plan

### 2. **REFUND_ELIGIBILITY_DATA_SOURCES.md**
**Quick reference for data sources**
- Table schemas with examples
- Query patterns for each source
- Decision trees per data layer
- Source citation format
- Guardrails checklist

### 3. **REFUND_ELIGIBILITY_FLOWCHART.txt**
**Visual decision flowchart**
- 3-layer check visualization
- Outcome mapping to backend handoff reasons
- Critical guardrails summary

---

## Key Data Flows

### **Layer 1: Refunds Table Check**
```
Customer asks about order SM-90024

↓

SELECT * FROM refunds WHERE order_id = 90024
→ Found: [{"status": "APPROVED", "refund_amount": 28.95, ...}]

↓

"Your refund of $28.95 has been approved. Processing 5-7 business days."
[End - no further checks needed]
```

### **Layer 2: Courier Manifest Check** (June orders only)
```
Customer asks about order SM-100220

↓

READ courier_manifest_jun2026.csv
MATCH: order_ref = "SM-100220"
→ Found: {"delivery_status": "LOST_CLAIM", ...}

↓

"Your order was marked as lost by the courier. Covered by our guarantee.
CS team will process compensation immediately."
[End - handoff to CS]
```

### **Layer 3: Policy Rules Check**
```
Customer asks: "I want to return my order, changed my mind" (order SM-1001)

↓

Complaint type: "ambient_return"
Delivery time: 5 days ago
Policy: 7-day unopened window

↓

"Unopened ambient items are eligible within 7 days. Your refund appears
eligible. Our customer service team will review and process it."
[End - handoff to CS]
```

---

## Implementation Checklist

**Estimated effort: 400-500 LOC in tools.py + 80-100 LOC in backend.py**

### Phase 1: Foundation (Current)
- [ ] Review REFUND_ELIGIBILITY_INTEGRATION.md for architecture
- [ ] Review REFUND_ELIGIBILITY_DATA_SOURCES.md for data specs
- [ ] Create feature branch: `feature/refund-eligibility-check`

### Phase 2: Implement (Next)
- [ ] Add `_check_existing_refunds()` method to EnquiryTools
- [ ] Add `_check_courier_status()` method to EnquiryTools
- [ ] Update `_apply_eligibility_rules()` with all policy rules
- [ ] Update `refund_eligibility_check()` main method
- [ ] Write unit tests (15+ test cases)

### Phase 3: Integration (After)
- [ ] Add `execute_refund_tool()` node to backend graph
- [ ] Update `route_intent()` conditional routing
- [ ] Write integration tests (3+ E2E scenarios)
- [ ] Test with golden cases from skill definition

### Phase 4: Validation (Before Merge)
- [ ] All tests pass: `pytest tests/ -v`
- [ ] Cost tracking verified (API budget)
- [ ] PR review + approval
- [ ] Backward compatibility checked

---

## Safety Guarantees

✅ **Never auto-approves** — All eligible checks route to backend CS  
✅ **Allergy escalation** — Never via standard refund flow  
✅ **No guessing** — Missing data → `manual_review_required`  
✅ **Full citations** — Every answer cites sources (table, file, version)  
✅ **Honest degradation** — Tool failure → `SourceError`, never silent fails  
✅ **Grounded in data** — All facts from runtime queries, never LLM memory  

---

## Example Responses

### Example 1: Already Approved
```
Q: "Where is my refund for SM-90024?"

A: "Your refund of $28.95 has been approved. Processing and payment 
may take 5-7 business days. You'll receive email confirmation once completed.

Sources: refunds:database"
```

### Example 2: Courier Lost Claim
```
Q: "I never received order SM-100220, consignment SG1655061608"

A: "Your order was marked as lost by NinjaVan courier. This is covered 
by our guarantee. Our customer service team will process compensation immediately.

Sources: courier:data/tabular/courier_manifest_jun2026.csv"
```

### Example 3: Policy-Based Eligibility
```
Q: "Can I return order SM-1001? I changed my mind."

A: "Unopened ambient items are eligible for return within 7 days of delivery. 
Your order was delivered 5 days ago, so your refund appears eligible. Our 
customer service team will review and process it.

Sources: order:database; policy:data/docs/policies/returns_policy_v3_draft.txt"
```

### Example 4: Outside Policy Window
```
Q: "I want to return order SM-1002"

A: "Items can be returned unopened within 7 days of delivery. Your order 
was delivered 12 days ago, so it's outside the return window. Please contact 
our customer service team if you believe there's an exceptional circumstance.

Sources: order:database; policy:data/docs/policies/returns_policy_v3_draft.txt"
```

---

## Next Steps

1. **Read the integration guide** → REFUND_ELIGIBILITY_INTEGRATION.md
2. **Understand the data** → REFUND_ELIGIBILITY_DATA_SOURCES.md
3. **Visualize the flow** → REFUND_ELIGIBILITY_FLOWCHART.txt
4. **Create a task/PR** with implementation checklist above
5. **Code review** using golden test cases from `.cursor/skills/refund-eligibility-first-check/SKILL.md`

---

**All three documents are in this session folder for offline reference.**
