# Handoff: B10 — Orders vs. Refunds Authoritative Record & Staff Mismatch Note

**Tracker ID:** B10 (`Must`)
**PR:** [#32](https://github.com/fde-sctp-aieng-PT-Cohort1/team5_shiokmart/pull/32) (`feature/orders-courier-refunds-audit` → `main`)
**Date:** 2026-11-17
**Owner:** Christopher

---

## 1. Context & Client Ruling

On 17 Nov 2026 (`data/docs/emails/2026-11-17_founder_brief.txt`, item 4), Jason Ho overruled the earlier `domain_model.md` rule **R8** ("flag the conflict, do not pick one"):

- The `refunds` table is the money and is **authoritative**.
- `orders.status` is set to `REFUNDED` or `PARTIAL_REFUND` when CS raises a request, and finance's decision lands in `refunds` later without updating `orders.status`.
- **Customer view:** Tell the customer the `refunds` record's status (`APPROVED`, `REJECTED`, `PENDING`), amount, and **date** — with **no** conflict warning.
- **Staff view:** Surface every order-versus-refund mismatch **with amounts** in Staff mode (`STAFF_NOTE`) and feed those mismatches into the staff/CFO list (**F10**).

---

## 2. Changes Implemented

### Code (`shiokmart/tools.py`)
- **`_refund_order_conflict(order_status, refunds, order_total=None)`**
  - Prefixed with `STAFF_NOTE` (`"[Staff note] "`) so `hide_staff_notes()` strips it from the External (Client) view while keeping it in Internal (Staff) mode and traces.
  - Includes `order_status`, `order_total` (`SGD`), and each mismatched `REJECTED` / `PENDING` refund's ID, status, and amount (`SGD`).
  - Explicitly notes that the `refunds` table is authoritative and `orders.status` is for staff reconciliation.
- **`order_enquiry_tool()`**
  - Passes `order["order_total"]` to `_refund_order_conflict()`.
  - Returns `outcome="found"` (rather than `"undetermined"`) when only `orders.status` vs. `refunds.status` disagrees.
- **`refund_enquiry_tool()`**
  - Switched `refund_lines(refunds, order["order_total"], dated=True)` so customers receive the refund status, amount, and **date**.
  - Appends `_refund_order_conflict(...)` as a `STAFF_NOTE` without setting `outcome="undetermined"`.

### Documentation
- **`docs/data/source-rules.md` (§2 items 4 & 7):** Marked item 4 resolved per Jason Ho's 17 Nov ruling; updated item 7 to match current `order_enquiry_tool` behaviour.
- **`docs/architecture/domain_model.md` (rule R8):** Updated R8 from "flag the conflict; do not pick one" to "`refunds` is authoritative; customer sees `refunds` status and date; mismatches with amounts go to Staff mode / staff list".

### Tests
- **`tests/test_sources_and_tools.py`:**
  - Updated `test_refund_status_only_shows_status_and_amount`, `test_refund_request_with_refund_record_shows_status_and_amount`, and `test_refund_exceeds_note_is_staff_only` to assert the included refund date.
  - Updated `test_order_refund_status_conflict` and `test_refund_enquiry_order_status_conflict` to assert `outcome == "found"`, `STAFF_NOTE` with amounts in Staff view, and absence of mismatch warnings in `hide_staff_notes()` client view.
- **`tests/golden_cases.json`:**
  - Updated `T018` and `T019` to match the dated `refund_lines` format.
  - Added `T067` (`courier-rts-beats-orders-delivered`) and `T068` (`refund-refunded-rejected-conflict`).

---

## 3. Verification

- `pytest tests/test_sources_and_tools.py -q` (`shiokmart` conda env): **63 passed in 0.68s**.
- `tests/golden_cases.json`: Valid JSON (**64 cases**).
- **Note on MySQL-dependent tests:** `tests/test_golden.py` and `tests/test_refund_eligibility_check.py` require a live MySQL connection configured via `.env` (`Access denied for user 'chris'@'172.19.0.1'` in this shell). Re-run `pytest tests/test_golden.py -v` in an environment with MySQL access before/after merge.

---

## 4. Remaining Downstream Work (Follow-Up)

- **F10 (Lists for Jason and the CFO):** Generate the batch staff report listing all **516** `REFUNDED`/`PARTIAL_REFUND` orders with non-`APPROVED` refunds (`126 REJECTED` + `122 PENDING` under `PARTIAL_REFUND`; `150 REJECTED` + `118 PENDING` under `REFUNDED`) with amounts, alongside the other 3 requested CFO/founder lists.
- **B11 (Auto-qualifying refund rules):** Separate task for orders *without* an existing refund record.
