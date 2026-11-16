# 🚀 Refund Eligibility Integration — START HERE

**Status:** Complete. Ready for implementation.  
**Date:** 2026-11-14  
**Scope:** Integrate refund eligibility check with three data sources (Refunds table, Courier CSV, Policy rules)

---

## What's Inside (5 Documents)

This folder contains everything needed to implement refund eligibility checking in ShiokMart's chatbot.

### **Reading Order**

#### 1️⃣ **Start Here** (You're reading this)
   - Overview of what's included
   - Quick architecture summary

#### 2️⃣ **SUMMARY.md** (5 min read)
   - High-level overview
   - 4-phase implementation plan
   - Example responses
   - Next steps

#### 3️⃣ **QUICK_REFERENCE.txt** (10 min read)
   - Developer cheat sheet
   - 9 decision outcomes
   - Code structure template
   - Testing checklist (15+ cases)

#### 4️⃣ **REFUND_ELIGIBILITY_FLOWCHART.txt** (5 min)
   - Visual 3-layer decision flow
   - Early exit conditions
   - Outcome mapping
   - Critical guardrails

#### 5️⃣ **REFUND_ELIGIBILITY_DATA_SOURCES.md** (15 min read)
   - Detailed data schemas
   - Query patterns
   - Decision trees per layer
   - Source citation format

#### 6️⃣ **REFUND_ELIGIBILITY_INTEGRATION.md** (30-45 min read)
   - **FULL TECHNICAL SPEC**
   - Step-by-step implementation
   - 50+ code examples
   - 20+ test cases
   - Rollout plan

---

## Quick Summary

### The Problem
When a customer asks about refund eligibility, the system needs to check:
1. **Has a refund already been processed?** (Refunds table)
2. **Was the order lost/returned in transit?** (Courier CSV for June)
3. **Does the complaint fit the refund policy?** (Policy rules)

### The Solution
Implement `refund_eligibility_check()` in `tools.py` that:
- ✅ Queries 3 data sources in sequence
- ✅ Returns 9 possible outcomes
- ✅ Cites all sources
- ✅ Routes appropriately (end/handoff to CS/escalate)
- ✅ Never auto-approves (human-in-the-loop)

### The Three Layers

```
┌─────────────────────────────────────────────────────────┐
│ Layer 1: Refunds Table (MySQL)                          │
│ Check if refund already exists → APPROVED | REJECTED    │
│ Early exit if found                                     │
└─────────────────────────────────────────────────────────┘
                        │
                        ▼
                     (if none)
                        │
                        ▼
┌─────────────────────────────────────────────────────────┐
│ Layer 2: Courier Manifest (CSV) — June orders only     │
│ Check delivery status → LOST | RTS | EXCEPTION         │
│ Route to CS immediately if problematic                 │
└─────────────────────────────────────────────────────────┘
                        │
                        ▼
                     (if delivered)
                        │
                        ▼
┌─────────────────────────────────────────────────────────┐
│ Layer 3: Policy Rules (deterministic)                   │
│ Apply eligibility rules → ELIGIBLE | REJECT | ESCALATE │
│ Check time windows, conditions, evidence               │
└─────────────────────────────────────────────────────────┘
```

### 9 Possible Outcomes

| Outcome | Meaning | Action |
|---------|---------|--------|
| `already_approved` | Refund already processed | End (no action needed) |
| `already_rejected` | Refund was declined | End (no action needed) |
| `pending_review` | Refund under review | End (no action needed) |
| `eligible_check_passed` | Passes eligibility rules | Route to CS for final approval |
| `route_to_backend_cs` | Courier issue (lost/rts) | Route to CS immediately |
| `manual_review_required` | Missing data or edge case | Route to specialist |
| `escalate_management` | Allergy or urgent | Route to management |
| `reject_with_reason` | Outside policy windows | End (explain why) |
| `error` | Tool failure (DB down) | Error message |

---

## Example: One Request Through All 3 Layers

**Customer:** "I never received my order SM-100220"

```
↓
Layer 1: Check refunds table for order 100220
  → No refund record found
  → Continue
↓
Layer 2: Check courier manifest for SM-100220
  → Found: SG1655061608, status=LOST_CLAIM by NinjaVan
  → EARLY EXIT
↓
Response: "Your order was marked as lost by the courier. This is 
covered by our guarantee. Our customer service team will process 
compensation immediately.

Sources: courier:data/tabular/courier_manifest_jun2026.csv"
↓
Outcome: route_to_backend_cs
```

---

## Implementation Path

### Phase 1: Foundation (TODAY)
- [ ] Read SUMMARY.md
- [ ] Review QUICK_REFERENCE.txt
- [ ] Understand 3-layer architecture

### Phase 2: Implement (TOMORROW)
- [ ] Add 3 helper methods to `tools.py`
- [ ] Add main `refund_eligibility_check()` method
- [ ] Follow code examples in REFUND_ELIGIBILITY_INTEGRATION.md
- [ ] Estimated: 2-3 hours

### Phase 3: Integrate (NEXT DAY)
- [ ] Add new node to backend graph
- [ ] Update routing in `route_intent()`
- [ ] Wire up handoff reasons
- [ ] Estimated: 2-3 hours

### Phase 4: Test & Validate (BEFORE MERGE)
- [ ] Add 15+ unit tests
- [ ] Add 3+ integration tests
- [ ] Run full test suite: `pytest tests/ -v`
- [ ] Verify cost tracking
- [ ] Estimated: 2-3 hours

**Total Effort:** 7-11 hours

---

## Key Features

✅ **Seamless Integration** — No changes to `intent.py`, works with existing parser  
✅ **Zero LLM Calls** — Fully deterministic, no token spend  
✅ **Smart Early Exit** — Checks stop when answer is found  
✅ **Full Citations** — Every answer cites its data sources  
✅ **No Auto-Approval** — Routes eligible checks to backend CS  
✅ **Allergy Escalation** — Always escalates allergy complaints  
✅ **Honest Degradation** — Tool failure → SourceError, not silent fails  

---

## Safety Guarantees

All decisions enforce these rules:

1. **Never auto-approve** — All eligible checks route to CS for final approval
2. **Allergy escalation** — Never via standard refund flow; always to management
3. **No guessing** — Missing data → manual_review_required (never assumes)
4. **Full citations** — Every answer names the table/file it came from
5. **Honest errors** — Database down → SourceError (never silent failures)
6. **Grounded data** — All facts from runtime queries, never LLM memory

---

## Data Sources

### 1. Refunds Table (`orders.refunds`)
```sql
SELECT refund_id, status, refund_amount FROM refunds 
WHERE order_id = ?
```
**Statuses:** APPROVED | REJECTED | PENDING

### 2. Courier Manifest (`data/tabular/courier_manifest_jun2026.csv`)
```
order_ref,delivery_status
SM-100220,LOST_CLAIM
SM-100215,RTS
SM-100216,DELIVERED
```
**Statuses:** DELIVERED | LOST_CLAIM | RTS | EXCEPTION | IN_TRANSIT

### 3. Orders Table (`orders.orders`)
```sql
SELECT delivery_timestamp, items FROM orders WHERE id = ?
```
**Used for:** Delivery date (time windows), item details (expiry, storage type)

### 4. Refund Policy (`data/docs/policies/returns_policy_v3_draft.txt`)
**Used for:** Policy rules, time windows (7-day, 24-hour, 14-day), conditions

---

## Next Steps

1. **Read:** SUMMARY.md (5 min)
2. **Understand:** QUICK_REFERENCE.txt (10 min)
3. **Visualize:** REFUND_ELIGIBILITY_FLOWCHART.txt (5 min)
4. **Implement:** Follow Phase 2 in REFUND_ELIGIBILITY_INTEGRATION.md
5. **Test:** Use checklist in QUICK_REFERENCE.txt
6. **Review:** Reference .cursor/skills/refund-eligibility-first-check/SKILL.md

---

## Document Relationships

```
00-START-HERE.md (this file)
  │
  ├─ SUMMARY.md
  │   └─ Overview + phases
  │
  ├─ QUICK_REFERENCE.txt
  │   └─ Developer cheat sheet
  │
  ├─ REFUND_ELIGIBILITY_FLOWCHART.txt
  │   └─ Visual architecture
  │
  ├─ REFUND_ELIGIBILITY_DATA_SOURCES.md
  │   └─ Data schemas + queries
  │
  └─ REFUND_ELIGIBILITY_INTEGRATION.md
      └─ FULL TECHNICAL SPEC (read for implementation)
```

---

## Quick Sanity Check

Before diving in, verify these prerequisites:

- [ ] You have access to `shiokmart/tools.py`
- [ ] You understand the existing `EnquiryTools` class
- [ ] You can access MySQL (shiokmart database)
- [ ] You can read the courier CSV at `data/tabular/courier_manifest_jun2026.csv`
- [ ] You can read the refund policy at `data/docs/policies/returns_policy_v3_draft.txt`
- [ ] You've seen `.cursor/skills/refund-eligibility-first-check/SKILL.md`

If yes to all, you're ready to proceed! 🚀

---

**Questions?** Refer to the appropriate document:
- "How does it work?" → REFUND_ELIGIBILITY_FLOWCHART.txt
- "What's the implementation?" → REFUND_ELIGIBILITY_INTEGRATION.md
- "What data do I need?" → REFUND_ELIGIBILITY_DATA_SOURCES.md
- "Quick code reference?" → QUICK_REFERENCE.txt
- "High-level overview?" → SUMMARY.md
