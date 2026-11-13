# PRD & Technical Specification: Cross-Source Audit of Orders, Courier Manifest, and Refunds

**Branch:** `feature/orders-courier-refunds-audit`  
**Target Base:** `origin/main`  
**Requested By:** Teammate LL (2026-11-11)  
**Scope (Planned Implementation):** `docs/data/source-rules.md`, `shiokmart/tools.py`, `tests/test_sources_and_tools.py`, `tests/golden_cases.json`  
**Requirements Traced:**
- `docs/project-brief/CLIENT_BRIEF.md` (lines 10–13, 41–46): check order/refund status from the database; cite sources; handle cross-source contradictions and missing data gracefully without guessing.
- `docs/project-brief/HARNESS_CHECKLIST.md` (§1 Grounding, §2 Citations): join cross-source data in code; explicitly surface conflicts and state which source is trusted and why.
- `docs/data/source-rules.md` (§2 `shiokmart_commerce.sql`) and `docs/architecture/domain_model.md` (Rule R8).

---

## 1. Product Requirements Document (PRD)

### Problem Statement
An audit across the three order-lifecycle sources — `orders` (10,931 rows in `data/sql/shiokmart_commerce.sql`), `data/tabular/courier_manifest_jun2026.csv` (724 rows), and `refunds` (1,310 rows in `data/sql/shiokmart_commerce.sql`) — uncovered high rates of cross-source disagreement and undocumented conflict gaps in both the application logic (`shiokmart/tools.py`) and source rules (`docs/data/source-rules.md`):

1. **Delivery Status vs Orders Table (418 / 724 courier rows disagree, 57.7%):**
   - `courier_manifest_jun2026.csv` covers 100% (724/724) of June 2026 orders (`SM-100208`–`SM-100931`) and 0 orders outside June 2026 (`90001`–`100207`, 10,207 orders).
   - **311 orders** are marked `DELIVERED` in `orders` while the courier reports `RTS` (163) or `LOST_CLAIM` (148).
   - **21 orders** are marked `CANCELLED` in `orders` while the courier reports `DELIVERED` (13), `LOST_CLAIM` (6), or `RTS` (2).
   - **86 orders** are marked `PARTIAL_REFUND` (46) or `REFUNDED` (40) while the courier reports `DELIVERED`, `RTS`, or `LOST_CLAIM`.
2. **Orders Status vs Refunds Table (516 / 1,310 refund orders non-approved, 39.4%):**
   - Every `REFUNDED` (679) and `PARTIAL_REFUND` (631) order has exactly 1 row in `refunds` (`0` missing).
   - However, **268 `REFUNDED` orders** (`150 REJECTED`, `118 PENDING`) and **248 `PARTIAL_REFUND` orders** (`126 REJECTED`, `122 PENDING`) do **not** have an `APPROVED` refund record.
   - `docs/data/source-rules.md` (§2 item 4) currently documents only the `PARTIAL_REFUND` mismatches (`126 REJECTED`, `122 PENDING`) and omits the `268` `REFUNDED` mismatches.
3. **App Flagging Gaps (`shiokmart/tools.py`):**
   - `EnquiryTools.order_enquiry_tool()` correctly applies courier precedence for delivery status and flags `orders` vs `courier` mismatches, but **does not explicitly flag** when `orders.status` (`REFUNDED` / `PARTIAL_REFUND`) conflicts with `refunds.status` (`REJECTED` / `PENDING`).
   - `EnquiryTools.refund_enquiry_tool()` sets `outcome="undetermined"` for pre-June orders (citing missing courier evidence) or `orders`/`courier` conflicts, without calling out the `orders` vs `refunds` status conflict in the explanation when `refunds.status` is `REJECTED` or `PENDING`.

### Scope & Non-Goals
- **In Scope:**
  - Deterministic detection and explicit customer/reviewer surfacing of `orders` vs `courier` and `orders` vs `refunds` status conflicts in `order_enquiry_tool` and `refund_enquiry_tool`.
  - Complete documentation of all audited mismatch counts in `docs/data/source-rules.md`.
  - Unit and golden test coverage for all mismatch classes.
- **Out of Scope (Non-Goals):**
  - Silently overriding `orders.status` with `refunds.status` (or vice versa) — per `domain_model.md` R8, conflicts must be flagged, not resolved by guessing.
  - Modifying source files under `data/` or altering read-only MySQL guarantees (`DECISIONS.md` ADR-001).
  - Resolving open product-owner policy decisions (e.g., draft policy v3 vs v2, missing requirement 3.6, or whether `REJECTED` refunds on `REFUNDED` orders represent stale DB status vs system bug).

### User Stories & Acceptance Criteria

1. **US-1 — Delivery Status Precedence & Conflict Transparency (Customer & CS Reviewer)**
   - *As a customer or CS reviewer asking about order delivery status*, I want courier CSV status to govern delivery status when present while explicitly seeing any disagreement with `orders.status`, so I am never misled by stale order-table statuses (e.g., `DELIVERED` when courier says `RTS` or `LOST_CLAIM`).
   - **AC-1.1:** Given an order with a matching courier row whose `delivery_status != orders.status` (e.g., `100215`: `orders=DELIVERED`, `courier=RTS`), when `order_enquiry_tool` runs, then the answer states `Delivery status: RTS (courier CSV takes precedence).` and explicitly includes `Conflict: orders reports DELIVERED; matching courier data is trusted for delivery only.`, citing both `shiokmart.orders` and `courier_manifest_jun2026.csv`.
   - **AC-1.2:** Given a pre-June order with no courier row (e.g., `90001`), when `order_enquiry_tool` runs, then it states `No courier match (June-only coverage). Using orders status: <status>.` without fabricating a courier status.

2. **US-2 — Order vs Refund Status Conflict Flagging (CS Reviewer & Auditor)**
   - *As a CS reviewer or auditor checking a `REFUNDED` or `PARTIAL_REFUND` order*, I want the assistant to flag when the `refunds` record is `REJECTED` or `PENDING`, so I never treat an unpaid/rejected refund as settled.
   - **AC-2.1:** Given an order with `orders.status` in `{"REFUND", "REFUNDED", "PARTIAL_REFUND"}` and a `refunds` row with `status` in `{"REJECTED", "PENDING"}` (e.g., `90017`, `90036`, `90045`, `90041`), when `order_enquiry_tool` runs, then it appends an explicit conflict notice stating that `orders` reports `<order_status>` while `shiokmart.refunds` reports `<refund_status>` and manual review is needed (without picking one).
   - **AC-2.2:** Given the same order when `refund_enquiry_tool` runs, then `outcome` remains `"undetermined"` (or `"ineligible"` only when status gating deterministically forbids it and no unresolved conflict overrides) and the `reason` explicitly notes the `orders` vs `refunds` status conflict in addition to any courier coverage/conflict reason.

3. **US-3 — Complete Source-Rules Documentation (Data Engineer & Tech Lead)**
   - *As a team member consulting `docs/data/source-rules.md`*, I want accurate counts for **both** `REFUNDED` and `PARTIAL_REFUND` mismatches and the 418/724 courier mismatches, so team decisions and test fixtures reflect the full dataset.
   - **AC-3.1:** `docs/data/source-rules.md` §2 documents `REFUNDED` with `150 REJECTED` and `118 PENDING` alongside `PARTIAL_REFUND` with `126 REJECTED` and `122 PENDING` (516 total), plus the June 2026 courier mismatch breakdown (418/724).

---

## 2. Baseline Cross-Source Audit Findings (Verified Against `data/`)

### 2.1 `orders.status` vs `courier_manifest_jun2026.csv` (`delivery_status`)
Total `orders`: **10,931** (`DELIVERED`: 9,197 · `REFUNDED`: 679 · `PARTIAL_REFUND`: 631 · `CANCELLED`: 424).  
Total `courier` rows: **724** (`DELIVERED`: 362 · `RTS`: 185 · `LOST_CLAIM`: 177), matching 724/724 June 2026 orders (`100208`–`100931`).

| `orders.status` | `courier.delivery_status` | Count | Sample `order_id`s |
|---|---|---:|---|
| `DELIVERED` | `DELIVERED` | 306 | `100208`, `100209`, `100210` |
| `DELIVERED` | `RTS` | 163 | `100215`, `100228`, `100231` |
| `DELIVERED` | `LOST_CLAIM` | 148 | `100220`, `100221`, `100222` |
| `PARTIAL_REFUND` | `DELIVERED` / `RTS` / `LOST_CLAIM` | 46 (26 / 10 / 10) | `100219`, `100296`, `100335` |
| `REFUNDED` | `DELIVERED` / `LOST_CLAIM` / `RTS` | 40 (17 / 13 / 10) | `100243`, `100265`, `100314` |
| `CANCELLED` | `DELIVERED` / `LOST_CLAIM` / `RTS` | 21 (13 / 6 / 2) | `100304`, `100245`, `100557` |

### 2.2 `orders.status` vs `refunds.status`
Total `refunds`: **1,310** (1:1 with `REFUNDED` + `PARTIAL_REFUND` orders; 0 missing).

| `orders.status` | `refunds.status` | Count | Sample `order_id`s |
|---|---|---:|---|
| `REFUNDED` | `APPROVED` | 411 | `90026`, `90030`, `90064` |
| `REFUNDED` | `REJECTED` | 150 | `90045`, `90052`, `90096` |
| `REFUNDED` | `PENDING` | 118 | `90041`, `90159`, `90255` |
| `PARTIAL_REFUND` | `APPROVED` | 383 | `90024`, `90060`, `90091` |
| `PARTIAL_REFUND` | `REJECTED` | 126 | `90017`, `90117`, `90178` |
| `PARTIAL_REFUND` | `PENDING` | 122 | `90036`, `90048`, `90172` |

### 2.3 Notable 3-Way Conflicts (June 2026)
- `orders=REFUNDED` + `courier=DELIVERED` + `refunds=REJECTED`: **4** (`100244`, `100394`, `100634`, …)
- `orders=REFUNDED` + `courier=RTS` + `refunds=APPROVED`: **6** (`100423`, `100487`, `100618`, …)
- `orders=PARTIAL_REFUND` + `courier=LOST_CLAIM` + `refunds=PENDING`: **1** (`100396`)

---

## 3. Technical Specification

### 3.1 Shared Conflict Helper (`shiokmart/tools.py`)
Extract a single deterministic helper function `_refund_order_conflict(order_status: str, refunds: list[dict[str, Any]]) -> str` reused by both `order_enquiry_tool` and `refund_enquiry_tool`:
- When `order_status in {"REFUND", "REFUNDED", "PARTIAL_REFUND"}` and any row in `refunds` has `row["status"] in {"REJECTED", "PENDING"}`:
  - Return a standardized conflict string, e.g.:
    `Conflict: orders reports {order_status}, whereas refunds records {statuses}; manual review is needed (neither status is silently overridden).`
- Otherwise return `""`.
- In `order_enquiry_tool`: append the non-empty conflict string after `refund_lines(...)` and keep `outcome="undetermined"` if a conflict is present (or document whether `order_enquiry_tool` returns `"undetermined"` vs `"found"` with conflict notice — confirm against existing tests so no regression occurs).
- In `refund_enquiry_tool`: append the non-empty conflict string to `reason` and force `outcome = "undetermined"` when triggered.

### 3.2 Documentation Updates (`docs/data/source-rules.md`)
- Update §2 open item 4 to reflect all **516** non-approved refund orders (`PARTIAL_REFUND`: 126 `REJECTED`, 122 `PENDING`; `REFUNDED`: 150 `REJECTED`, 118 `PENDING`).
- Add a summary note under §2 documenting the 418/724 `orders` vs `courier` mismatches in June 2026 and confirming open escalation to Product Owner / Data Engineer for customer-facing wording.

---

## 4. TDD Traceability Matrix

| Requirement | Test File & Case | Expected Behavior | Status |
|---|---|---|---|
| **AC-1.1** Courier overrides `orders` on delivery & cites conflict | `tests/test_sources_and_tools.py::test_courier_wins_conflict`<br>`tests/golden_cases.json::T016` | Reports courier status + `Conflict: orders reports ...` | ✅ Existing |
| **AC-1.1 (RTS)** `DELIVERED` in `orders` vs `RTS` in courier | `tests/golden_cases.json::T024` *(new)* (`100215`) | Reports `Delivery status: RTS`, flags `Conflict: orders reports DELIVERED` | ⬜ Planned |
| **AC-2.1** `order_enquiry_tool` flags `REFUNDED` + `REJECTED`/`PENDING` | `tests/test_sources_and_tools.py::test_order_refund_status_conflict` *(new)* | Explicitly flags `orders` vs `refunds` status conflict | ⬜ Planned |
| **AC-2.2** `refund_enquiry_tool` flags `orders` vs `refunds` conflict | `tests/test_sources_and_tools.py::test_refund_enquiry_order_status_conflict` *(new)*<br>`tests/golden_cases.json::T025` *(new)* (`90045` or `100244`) | `outcome == "undetermined"`, `reason` cites `orders` vs `refunds` conflict | ⬜ Planned |

### Verification Commands (Run Before Merging Implementation PR)
```bash
python -m unittest discover -s tests -v
ENABLE_LLM_ROUTING=false python -m unittest tests.test_golden -v
```
