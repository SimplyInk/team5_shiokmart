# Refund Eligibility: Data Sources Integration

## Quick Reference

### **Three-Layer Data Check**

When a customer asks about refund eligibility for order SM-1001:

```
┌─────────────────────────────────────────────────────────────────────────┐
│                    REFUND ELIGIBILITY CHECK FLOW                         │
└─────────────────────────────────────────────────────────────────────────┘

1️⃣ Check Refunds Table (MySQL)
   ├─ SELECT * FROM refunds WHERE order_id = 1001
   ├─ Status: APPROVED | REJECTED | PENDING | (none)
   └─ Outcome: if status exists, return early (don't re-process)

2️⃣ Check Courier Manifest (CSV) — June orders only
   ├─ READ data/tabular/courier_manifest_jun2026.csv
   ├─ Match: order_ref = "SM-1001"
   ├─ Status: DELIVERED | LOST_CLAIM | RTS | EXCEPTION | (not found)
   └─ Outcome: if LOST/RTS/EXCEPTION, route to CS immediately

3️⃣ Apply Policy Rules (deterministic)
   ├─ Classify complaint: wrong_item | expiry_issue | quality_perishable | ...
   ├─ Load policy: returns_policy_v3_draft.txt
   └─ Apply rules: time windows + conditions → eligible | route_to_cs | reject | escalate
```

---

## Data Sources (with examples)

### **1. Refunds Table** (`MySQL: refunds`)

**Schema:**
```sql
refund_id INT PRIMARY KEY
order_id INT
refund_date DATE
refund_amount DECIMAL(8,2)
reason VARCHAR(80)        -- e.g., "allergic", "damaged", "wrong item"
status VARCHAR(10)        -- APPROVED | REJECTED | PENDING
```

**Example data:**
```
refund_id | order_id | refund_date | refund_amount | reason                          | status
7001      | 90017    | 2025-06-07  | 21.87         | allergic - no ingredient list   | REJECTED
7002      | 90024    | 2025-06-07  | 28.95         | expiry too near                 | APPROVED
7010      | 90060    | 2025-06-10  | 29.18         | allergic - no ingredient list   | APPROVED
7005      | 90036    | 2025-06-10  | 27.68         | allergic - no ingredient list   | PENDING
```

**Query (in tools.py):**
```python
existing_refunds = self._repo.refunds(order_id=90024)
# Returns: [{"refund_id": 7002, "status": "APPROVED", "refund_amount": "28.95", ...}]
```

**Decision tree:**
- ✅ Status = APPROVED → "Your refund of $X has been approved; processing 5-7 days"
- ⏳ Status = PENDING → "Your refund is under review; we'll contact you within 48h"
- ❌ Status = REJECTED → "Your refund was declined because: {reason}. Contact CS if you disagree."
- ➜ Status = None → Continue to courier check

---

### **2. Courier Manifest** (`CSV: data/tabular/courier_manifest_jun2026.csv`)

**Schema:**
```
consignment_no    VARCHAR(20)   -- SG tracking number, e.g., "SG1655061608"
order_ref         VARCHAR(20)   -- Order ID, e.g., "SM-100220"
handover_date     DATE          -- Date handed to courier
courier           VARCHAR(20)   -- J&T, SingPost, NinjaVan, GrabExpress
weight_declared_kg DECIMAL(5,2)
cod               VARCHAR(1)    -- Y/N (cash on delivery)
delivery_status   VARCHAR(20)   -- DELIVERED | LOST_CLAIM | RTS | IN_TRANSIT | ...
```

**Example data:**
```
SG1655061608,SM-100220,2026-06-01,NinjaVan,4.0,N,LOST_CLAIM
SG6172171337,SM-100216,2026-06-01,GrabExpress,2.67,N,DELIVERED
SG8175308794,SM-100215,2026-06-01,GrabExpress,0.38,N,RTS
```

**Query (in tools.py):**
```python
courier_records, source = self._local_sources.courier(order_id=100220)
# Returns: [{"consignment_no": "SG1655061608", "delivery_status": "LOST_CLAIM", ...}]
# source: "data/tabular/courier_manifest_jun2026.csv"
```

**Decision tree:**
- 🔴 Status = LOST_CLAIM → "Order lost in transit. Covered by our guarantee; CS processes immediately"
- 📬 Status = RTS → "Order returned to us. We'll investigate and contact you within 24h"
- ⚠️ Status = EXCEPTION/FAILED → "Delivery issue. CS team will contact you."
- ✅ Status = DELIVERED → Continue to policy rules
- ❌ No match → Order not in June manifest; continue to policy rules

---

### **3. Orders Table** (`MySQL: orders`)

**Used for:**
- Delivery timestamp (for time-window checks: 7-day, 14-day, 24-hour)
- Order items + storage type (ambient vs. chilled/frozen)
- Best-before dates on items (for expiry eligibility)

**Example query:**
```python
order = self._repo.order_by_id(order_id=90024)
# Returns: {
#   "id": 90024,
#   "delivery_timestamp": 1717200000,  # Epoch timestamp
#   "items": [
#     {"sku": "SM-1001", "storage_type": "AMBIENT", "best_before_date": "2026-07-15"},
#     {"sku": "SM-2002", "storage_type": "CHILLED", "best_before_date": "2026-07-01"}
#   ]
# }
```

**Used in rules:**
- Expiry: If `best_before_date - delivery_date < 30 days (ambient) or < 14 days (chilled)` → eligible
- Perishable quality: If `now - delivery_timestamp < 86400 seconds (24h) and has_photo_evidence` → eligible
- Ambient return: If `now - delivery_timestamp < 604800 seconds (7 days)` → eligible

---

### **4. Refund Policy** (`TXT: data/docs/policies/returns_policy_v3_draft.txt`)

**Contains:** Policy text with windows and conditions  
**Loaded by:**
```python
policy_data = self._local_sources.policy()
# Returns: {
#   "text": "Returns are accepted within 7 days of delivery...",
#   "version": "abc123def456",  # SHA256 hash for auditing
#   "source": "data/docs/policies/returns_policy_v3_draft.txt"
# }
```

**Cited in response:**
```
Sources: order:database; policy:data/docs/policies/returns_policy_v3_draft.txt; courier:data/tabular/courier_manifest_jun2026.csv
```

---

## Implementation Checklist

### **In `tools.py` → `EnquiryTools` class:**

- [ ] Add `_check_existing_refunds(refund_rows)` → Early exit if already processed
- [ ] Add `_check_courier_status(courier_records, order)` → Check June courier manifest
- [ ] Update `refund_eligibility_check()` to call both checks before policy rules
- [ ] Update `_apply_eligibility_rules()` to use order + courier data for time windows

### **In `backend.py` → Graph routing:**

- [ ] Add `execute_refund_tool()` node
- [ ] Update `route_intent()` to route "refund" intent to new node
- [ ] Map outcomes to handoff reasons (eligible_check_passed, manual_review, escalate, etc.)

### **In `tests/`:**

- [ ] Add 15+ unit tests covering all three data sources
- [ ] Add 3+ integration tests for end-to-end flows
- [ ] Test edge cases: no refund record, no courier data, mixed statuses

---

## Data Dependencies

| Check | Fails If | Outcome |
|-------|----------|---------|
| Refunds table unavailable | MySQL connection fails | Return `SourceError`, no LLM call |
| Courier CSV unavailable | File missing or malformed | Continue (proceed to policy rules) — June-only data |
| Orders table unavailable | MySQL connection fails | Return `SourceError` |
| Policy file unavailable | File missing or empty | Return `SourceError` |

---

## Source Citations in Response

Every response must cite all sources used:

```
✅ GOOD:
"Your refund of $28.95 has been approved (approved on 2025-06-07). 
Processing and payment may take 5-7 business days.
Sources: refunds:database"

✅ GOOD (courier issue):
"Your order (SG1655061608) was marked as lost by NinjaVan courier. 
This is covered by our guarantee. Our customer service team will 
process compensation immediately.
Sources: courier:data/tabular/courier_manifest_jun2026.csv"

✅ GOOD (policy check):
"Your order was delivered 5 days ago. Unopened ambient items are 
eligible for return within 7 days of delivery. Your refund appears 
eligible. Our customer service team will review and process it.
Sources: order:database; policy:data/docs/policies/returns_policy_v3_draft.txt"

❌ BAD:
"Your refund should be processed soon."
(no sources cited; doesn't cite which data was checked)
```

---

## Guardrails Applied

✅ **Never guess:** If data is missing or conflicting, return `manual_review_required`  
✅ **No auto-approval:** All eligible checks route to backend CS for final approval  
✅ **Escalate allergy:** Never process allergy claims via standard refund flow  
✅ **Cite sources:** Every decision names the table/file it came from  
✅ **Honest degradation:** Tool failure → `SourceError`, never crashes or silent fails
