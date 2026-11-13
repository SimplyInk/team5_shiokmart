# Chat Export — Label Expander History & Cross-Source Audit (team5_shiokmart)

- **Conversation ID:** `73fb3e61-81d8-4fef-823e-94c0b2cc2dbf`
- **Exported At:** `2026-11-11 09:58 +08:00`
- **Repository:** `team5_shiokmart`
- **Scope:** Tracing implementation history of `"Source product label photo (not safety certification)"`, auditing `orders` vs `courier_manifest_jun2026.csv` vs `refunds`, and producing the PRD for cross-source conflict handling.

---

## Turn 1 — User (2026-11-11 09:41:12 +08:00)

when was the 'Source product label photo (not safety certification)' implemented? by who and which commit or branch?

*(Attached screenshot showing Streamlit CS Assist UI with `"Source product label photo (not safety certification)"` expander for `SM-1004`.)*

---

### Assistant (2026-11-11 09:42:45 +08:00)

The `"Source product label photo (not safety certification)"` expander (currently at `shiokmart/app.py#L378-L385`) was originally implemented as follows:

- **When:** `2026-11-07 14:36:22 +0800` (Sat Nov 7, 2026)
- **By whom:** `lingling-001 <t20000201ds@gmail.com>`
- **Commit:** `0d2a837c197cc18bbbb1fcbe5aeb7a2e0cf6cbc9` (`"branch sandbox-with-mysql"`), originally in `streamlit_rag_frontend.py` (later moved to `shiokmart/app.py` in `3da18da`)
- **Branch / Merge:** Developed on branch `sandbox-with-mysql` and merged into `main` via PR #11 (`759f99b93fe99065c6d833e79ad8577bef7e6c8f`, merged by `whale397` on `2026-11-08 10:46:08 +0800`).

#### Subsequent Gate Update
- On `2026-11-09 00:08:24 +0800`, `lingling-001` added the `INTERNAL_REVIEW_MODE` check (`if INTERNAL_REVIEW_MODE and result.get("image_sku"):`) in commit `8c35347d67638184406932077d138cc237d76998` (`"branch-internal review mode"`), merged to `main` via PR #16 (`c7b32120635c5865ccdb0706ca6e2ddb09244fff` from `create-internal-review-mode` on `2026-11-09 14:45:28 +0800`).

---

## Turn 2 — User (2026-11-11 09:44:29 +08:00)

teammate LL requested to check Delivery Status vs Orders table and Courier CSV mismatch and Refund status

---

### Assistant (2026-11-11 09:46:42 +08:00)

Here is the cross-source audit of `orders`, `courier_manifest_jun2026.csv`, and `refunds` from `data/sql/shiokmart_commerce.sql` and `data/tabular/courier_manifest_jun2026.csv`, alongside how `shiokmart/tools.py` and `docs/data/source-rules.md` currently handle them.

---

#### 1. Delivery Status (`courier_manifest_jun2026.csv`) vs `orders` Table

- **Coverage:** `orders` has **10,931** rows (`90001`–`100931`). The courier CSV has **724** rows (`SM-100208`–`SM-100931`), covering **100% (724/724)** of June 2026 orders and **0** orders outside June 2026 (`90001`–`100207`).
- **Mismatches:** Across the 724 courier-covered orders, only **306 (42.3%)** match (`DELIVERED` / `DELIVERED`). The remaining **418 (57.7%)** disagree:

| `orders.status` | `courier.delivery_status` | Count | Sample `order_id`s |
|---|---|---:|---|
| `DELIVERED` | `DELIVERED` | 306 | `100208`, `100209`, `100210` |
| `DELIVERED` | `RTS` | 163 | `100215`, `100228`, `100231` |
| `DELIVERED` | `LOST_CLAIM` | 148 | `100220`, `100221`, `100222` |
| `PARTIAL_REFUND` | `DELIVERED` / `RTS` / `LOST_CLAIM` | 46 (26 / 10 / 10) | `100219`, `100296`, `100335` |
| `REFUNDED` | `DELIVERED` / `LOST_CLAIM` / `RTS` | 40 (17 / 13 / 10) | `100243`, `100265`, `100314` |
| `CANCELLED` | `DELIVERED` / `LOST_CLAIM` / `RTS` | 21 (13 / 6 / 2) | `100304`, `100245`, `100557` |

- **Key operational traps:**
  - **311 orders** say `DELIVERED` in `orders` while the courier reports `RTS` (163) or `LOST_CLAIM` (148).
  - **21 orders** say `CANCELLED` in `orders` while the courier reports `DELIVERED` (13), `LOST_CLAIM` (6), or `RTS` (2).

---

#### 2. Refund Status (`refunds` vs `orders` and `courier`)

- **Cardinality:** All **1,310** `REFUNDED` (679) and `PARTIAL_REFUND` (631) orders have **1** matching row in `refunds` (`0` missing). No `DELIVERED` or `CANCELLED` orders have a row in `refunds`.
- **`orders` vs `refunds` mismatches:** **516 of 1,310 (39.4%)** orders marked `REFUNDED` or `PARTIAL_REFUND` do **not** have an `APPROVED` refund record:

| `orders.status` | `refunds.status` | Count | Sample `order_id`s |
|---|---|---:|---|
| `REFUNDED` | `APPROVED` | 411 | `90026`, `90030`, `90064` |
| `REFUNDED` | `REJECTED` | 150 | `90045`, `90052`, `90096` |
| `REFUNDED` | `PENDING` | 118 | `90041`, `90159`, `90255` |
| `PARTIAL_REFUND` | `APPROVED` | 383 | `90024`, `90060`, `90091` |
| `PARTIAL_REFUND` | `REJECTED` | 126 | `90017`, `90117`, `90178` |
| `PARTIAL_REFUND` | `PENDING` | 122 | `90036`, `90048`, `90172` |

- **3-way conflicts (June 2026 orders with courier + refund rows):** e.g. `orders=REFUNDED` + `courier=DELIVERED` + `refunds=REJECTED` (4 orders: `100244`, `100394`, `100634`, …), `orders=REFUNDED` + `courier=RTS` + `refunds=APPROVED` (6 orders: `100423`, …), and `orders=PARTIAL_REFUND` + `courier=LOST_CLAIM` + `refunds=PENDING` (`100396`).

---

#### 3. How the App Currently Handles This (and Gaps Found)

1. **Order / Delivery enquiries (`EnquiryTools.order_enquiry_tool`, `shiokmart/tools.py#L351-L394`):**
   - **Precedence works:** If a courier CSV row matches, it reports `Delivery status: <courier_status> (courier CSV takes precedence).` and emits `Conflict: orders reports <orders_status>; matching courier data is trusted for delivery only.` when `courier[0]["delivery_status"] != order["status"]`. If no courier row exists, it falls back to `orders.status` noting June-only coverage.
   - **Refund lookup gap:** When `orders.status` is `REFUNDED` or `PARTIAL_REFUND`, it prints the `refunds` row, but **does not flag a conflict** when `orders.status` is `REFUNDED`/`PARTIAL_REFUND` and `refunds.status` is `REJECTED` or `PENDING` (whereas `docs/data/source-rules.md` and `docs/architecture/domain_model.md` state to flag the conflict).
2. **Refund enquiries (`EnquiryTools.refund_enquiry_tool`, `shiokmart/tools.py#L396-L456`):**
   - Uses `refunds` for refund status and checks both `orders.status` and `courier.delivery_status` for eligibility (`DELIVERED` in `orders` and `DELIVERED` or `LOST_CLAIM` in `courier`), returning `undetermined` whenever courier evidence is missing (`90001`–`100207`) or statuses conflict (`DELIVERED` + `RTS`, `CANCELLED` + `DELIVERED`, etc.).
   - **Doc gap in `docs/data/source-rules.md`:** Item 4 under `shiokmart_commerce.sql` documents `PARTIAL_REFUND` orders with `REJECTED` (126) and `PENDING` (122) refunds, but omits `REFUNDED` orders with `REJECTED` (150) and `PENDING` (118) refunds.
   - **Code gap in `EnquiryTools.refund_enquiry_tool`:** For `REFUNDED` / `PARTIAL_REFUND` orders with `REJECTED` or `PENDING` refunds (such as golden test `T018` on `90036` in `tests/golden_cases.json`), it prints both statuses and returns `undetermined`, but the `reason` string only cites missing courier evidence (if pre-June) rather than explicitly calling out the `orders` vs `refunds` status conflict.

---

## Turn 3 — User (2026-11-11 09:57:37 +08:00)

Create feature branch and post a PRD for Cross-source audit of orders, courier_manifest_jun2026.csv, and refunds

export transcript as markdown and 
save in docs/review folder 
in feature/monitoring-decimal-sum branch
With filename the same filename as the PRD with '-chat' appended.

---

### Assistant Actions (2026-11-11 09:58 +08:00)

1. Exported this chat transcript to `docs/review/PRD_orders_courier_refunds_audit-chat.md` on branch `feature/monitoring-decimal-sum`.
2. Created branch `feature/orders-courier-refunds-audit` from `origin/main`, added the PRD in `docs/review/PRD_orders_courier_refunds_audit.md`, and registered it in `docs/INDEX.md`.
