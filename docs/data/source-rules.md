# Source rules: ShiokMart

Owner: ngys9919 (git user; full name not stated). Last reviewed: 2026-11-08. Updated 2026-11-18 for the client rulings of 17 Nov.

Paths in backticks are relative to the repository root. Links below are relative to this document.

**The client's rulings of 17 Nov 2026 are recorded in [client_rulings_17nov.md](client_rulings_17nov.md). Where an item below says Resolved, that ruling closes it; where an older rule disagrees with it, the rulings page wins.**

Related documentation: [Client brief](../project-brief/CLIENT_BRIEF.md), [architecture](../architecture/ARCHITECTURE.md), [domain model](../architecture/domain_model.md), [data quality report](data_quality_report.md), [review data audit](review_data_audit.md), and [architecture decisions](../decisions/DECISIONS.md).

How to read this file:

- **Governing source**: the source the app must answer from for that kind of fact.
- **Needs review**: an open conflict. It names the sources that disagree and who should confirm the decision.
- **Not stated**: the project documents do not record this. Nothing here is guessed.
- Team role holders are listed as "[Name TBD]" in `docs/process/TEAM_CHARTER.md`. Below, they are named by role only. Under the charter, the Data Engineer owns data quality and data-model decisions, the Tech Lead owns `DECISIONS.md` and architecture, and the Product Owner owns feature scope.

---

## 1. label-checked.json

**Retired since PR #37.** The app no longer reads this file. Label facts come from MySQL `verified_facts` (see [label-to-chatbot-spec.md](etl/label-to-chatbot-spec.md)). The rules below are the record of how this JSON source was checked, kept for reference.

File: `data/images/product_labels/.vlm-gpt-4o-mini/label_checked.json` (64 rows, one per `SM-` label photo).

### Governing source

- **Ingredients, allergens, halal status, best-before, batch, storage:** the physical label photo `data/images/product_labels/label_<SKU>.jpg` is the source of truth. `label_checked.json` is the team's transcription of that photo, and it was the only label source the app read before PR #37 (`shiokmart/data.py`, `label()`). The app accepts a row only if `verified` is `true`.
- **Why it takes precedence:** the client says the facts about ingredients, allergens, halal and expiry are on the physical labels, and the website listings are incomplete (`docs/project-brief/CLIENT_BRIEF.md`; `data/docs/emails/2026-06-25_founder_brief.txt`). `docs/architecture/ARCHITECTURE.md` (Conflict Resolution) sets "Halal status: Labels (scanned image) > Database". The data reports say halal and allergen answers come from the label only, never from reviews (`docs/data/data_quality_report.md`; `docs/data/review_data_audit.md`).
- **Not governed by this file:** product name and price. The catalogue governs these (see section 2).
- **Raw readings** (`.vlm-gpt-4o-mini/label_extract.json`, `.ocr-tesseract/`) are inputs to checking only. The app never answers from them.

### Decided or approved by

- Labels as the source of truth: Jason Ho, Founder (client brief).
- File produced by: "saved by Whale" (`docs/data/er_diagram.md`), using `scripts/extract_labels.py` with gpt-4o-mini. Whale's role is not stated.
- Approval of the `verified` flags: **Not stated.**

### Decision date

- Client brief: Not stated. The founder email is dated 25 Jun 2026.
- `label_checked.json`: Not stated in the docs. The file timestamp is 2026-11-06.
- Review queue (`.review/review_queue.json`): generated 2026-11-08.

### Conflicts and open items

1. **Needs review: the `verified` flag is not backed by checks.**
   - All 64 rows are `verified: true`, including 21 whose own `problems` field says "best_before is missing or in an unknown format".
   - `docs/data/er_diagram.md` and `docs/architecture/domain_model.md` say only SM-1003, SM-1005 and SM-1010 were spot-checked against the image, and that SM-1001 "and the rest" are not yet checked.
   - `review_queue.json` (2026-11-08) flags 36 of 64 labels for human review, 28 of them on halal. It includes SM-1001, SM-1017 and SM-1021, where the extraction says CERTIFIED and OCR finds no halal text.
   - The old OCR check (`verify_labels.py`, removed) stated that a label with no flags is "consistent… not verified".
   - Before PR #37, until each row was checked against its photo, halal and allergen answers from this file were not safe. Today's halal and allergen answers come from verified facts.
   - Confirm: Whale (producer) and the Data Engineer.
2. **Needs review: wrong file path in config.** `.env` and `.env.example` set `LABEL_CHECKED_JSON=outputs/label_checked.json`, but that file does not exist. `outputs/` holds only `label_extract.json`. As configured, every label lookup fails with "Verified label data is not available". `PRODUCT_LABEL_DIR=data/docs/images` and `ARCHITECTURE.md` (`data/docs/images/`) also disagree with the actual folder, `data/images/product_labels/`. Confirm: Tech Lead.
3. **Needs review: wrong non-halal count.** `er_diagram.md` calls SM-1003, SM-1005 and SM-1010 "the three non-halal ones". `label_checked.json` has 11 SKUs that are NON HALAL or NOT CERTIFIED HALAL: SM-1003, 1005, 1010, 1012, 1018, 1023, 1028, 1032, 1033, 1041 and 1060. `data_quality_report.md` lists a different set of six. Confirm: Data Engineer.
4. **No halal value for 8 SKUs.** SM-1006, 1019, 1030, 1035, 1039, 1051, 1056 and 1062 have `halal_status` null. The rule in `er_diagram.md` is that "No halal information on the label" must never be answered as halal. This is settled; the app must keep following it.
5. **Resolved (Jason Ho, 17 Nov): the label contradicts itself (SM-1014).** The name says "frozen", the catalogue says chilled, and the label says "Keep refrigerated 0-4°C". The client ruled that the catalogue storage column is unreliable and the label is right, so storage answers come from the label only, with no "sources disagree" block. This replaces the earlier "show both" rule. See ruling 9.
6. **Resolved (Jason Ho, 17 Nov): no labels for `SMX-` SKUs.** The 6 `SMX-` SKUs have no label photo. The client ruled that an `SMX-` code is the same product as its `SM-` twin, so label questions are answered from the `SM-` label and the `SM-` price applies (the catalogue lists SMX-612 as ambient at SGD 11.74; its twin SM-1025 is frozen at SGD 13.04, and the label says "Keep frozen -18°C"). See ruling 6.
7. **Resolved (Jason Ho, 17 Nov): ambiguous best-before dates.** SM-1005 shows `12/01/27` and SM-1041 shows `11/12/26`. The client ruled that dates are day first, so these are 12 January 2027 and 11 December 2026, and a two-number date with a four-digit year (08/2026) is month and year. See ruling 7.
8. **Needs review: review flag file missing.** `review_data_audit.md` says the SM-1046 prawn report is flagged in `.review/manual_flags.json`, but that file does not exist. Confirm: Data Engineer.

---

## 2. shiokmart_commerce.sql

File: `data/sql/shiokmart_commerce.sql`. MySQL dump with 4 tables: `catalog` (70 rows), `orders` (10,931), `order_items` (20,834) and `refunds` (1,310).

### Governing source

| Fact | Governing source | Why |
|---|---|---|
| Product name, brand, price, storage type, active status | `catalog` | ARCHITECTURE.md: "Product name: Database > Labels > Reviews"; "Price: Database > Labels" |
| Order status, order total, shipping, channel, order lines | `orders`, `order_items` | Client brief: "checks order/refund status from the database" |
| Refund status and amount | `refunds` | `solution_architecture_design.md`: "Refund status comes from the refunds table" |
| Delivery status | Courier CSV when a matching row exists, otherwise `orders` | `solution_architecture_design.md` §1 |
| Halal, allergens, ingredients, expiry | **Not this file.** Use the label (section 1). | ARCHITECTURE.md: "Labels > Database" for halal |

- **Why it takes precedence:** it is the client's only export of the order system, and the client brief names it as the source for order and refund status. The dump is read-only for the app (ADR-001, `docs/decisions/DECISIONS.md`).
- **Customer data:** `customer_name` and `customer_phone` on `orders` are personal data. They must never reach prompts or answers (`domain_model.md` R6; ADR-006).

### Decided or approved by

- Database as the order and refund source: Jason Ho, Founder (client brief).
- Read-only use: Team5, full team (ADR-001).
- Surfacing refunds above the order value: requested by Jason Ho for the CFO (client brief).
- Who approved the source precedence rules in ARCHITECTURE.md: Not stated.

### Decision date

- Dump export date: Not stated. The header says only "Post-replatforming export".
- ADR-001: 2026-11-05.
- Data checks: `domain_model.md`, 4 Nov 2026.
- Precedence table in ARCHITECTURE.md: Not stated.

### Conflicts and open items

1. **Needs review: three different counts of refunds that exceed the order.**
   - `domain_model.md` R4 says 29, compared with `order_total + shipping_fee`.
   - `refund_exceeds_order_report.md` says 26, compared with `order_total` only and excluding REJECTED refunds. It notes 22 if shipping counts and 36 if rejected refunds are included.
   - `docs/process/RISK_LOG.md` says 3.
   - **Definition now ruled (Jason Ho, 17 Nov):** a refund is at most the order total. Shipping is refunded on top only when the fault is ours (wrong item, damaged, missing), and only the fee charged. Anything above order total plus shipping, or above the order total on a free-shipping order, has no legitimate reason. The staff-only finding still compares with the order total; applying the shipping rule and producing the single agreed figure is open (B12, F10). See ruling 4.
2. **Resolved (Jason Ho, 17 Nov): `SMX-` duplicate products.** The six `SMX-`/`SM-` pairs are the same product in the same pack. The `SMX-` codes came from the platform import and the lower `SMX-` price is a stale promotion. The `SM-` price and label are correct, and an `SMX-` code is an alias of its `SM-` twin. This settles the disagreement between `solution_architecture_design.md` ("`SMX-` is the old product") and `domain_model.md` (mapping on hold). The client also wants a list of the twins with both prices (open: F10). See ruling 6.
3. **Partly resolved (Jason Ho, 17 Nov): bundle SKUs.** `BND-*` SKUs appear on 429 order lines but not in `catalog`. They are real gift bundles (BND-CNY-01, BND-NDP-08, BND-RAYA-03) set up in the old system and packed to order; the client will send the pack lists. Until then the contents are unknown, so "what's inside", halal and allergen questions about a bundle go to a person. The Raya bundle is halal. An order line with a bundle code already shows the code, quantity and total plus "Bundle details require manual review"; naming the bundle and the pack lists are not built (open: C7). See ruling 1.
4. **Resolved (Jason Ho, 17 Nov): `REFUNDED` and `PARTIAL_REFUND` orders with non-approved refunds.** All 1,310 refund-status orders (`679 REFUNDED` + `631 PARTIAL_REFUND`) have exactly 1 row in `refunds`, but **516 (39.4%)** are not `APPROVED`: `PARTIAL_REFUND` has `126 REJECTED` and `122 PENDING` (248/631), and `REFUNDED` has `150 REJECTED` and `118 PENDING` (268/679). **Rule:** `refunds` is authoritative ("the money"); `orders.status` is set when CS raises a request and is never corrected. Customers see the `refunds` status (`APPROVED`, `REJECTED`, `PENDING`), amount, and date without a conflict warning. Order-against-refund mismatches with amounts are surfaced in Staff mode only (`STAFF_NOTE` via `_refund_order_conflict` in `shiokmart/tools.py`) and logged for the founder/CFO staff list (supersedes `domain_model.md` R8's earlier "flag and do not pick one" rule).
5. **Status names.** `shiokmart/tools.py` also accepts `REFUND`, but the dump only uses `REFUNDED`. This is documented as harmless in `solution_architecture_design.md`.
6. **Needs review: refund requirement 3.6 is incomplete.** The source text stops mid-sentence ("same order id can on…"), so the rules for multiple or partial refunds are unknown (`solution_architecture_design.md` §12). Confirm: Product Owner, with the client.
7. **Needs review: June 2026 `orders` vs `courier_manifest_jun2026.csv` mismatches.** All 724 courier rows match June 2026 orders (`100208`–`100931`), and 0 rows exist for the 10,207 pre-June orders (`90001`–`100207`). Of those 724 rows, only **306 (42.3%)** match (`DELIVERED` / `DELIVERED`); **418 (57.7%)** disagree: `orders=DELIVERED` vs `courier=RTS` (163) or `LOST_CLAIM` (148), `orders=CANCELLED` vs `courier=DELIVERED` (13) / `LOST_CLAIM` (6) / `RTS` (2), `orders=PARTIAL_REFUND` (46: 26 `DELIVERED`, 10 `RTS`, 10 `LOST_CLAIM`), and `orders=REFUNDED` (40: 17 `DELIVERED`, 13 `LOST_CLAIM`, 10 `RTS`). The app trusts the courier file over `orders` for delivery status (`order_enquiry_tool`). **Ruling (Jason Ho, 17 Nov):** the courier file is the handover (the day the parcel left the 3PL), not proof of delivery, and the client holds no delivery data for any month, so a delivery date is an estimate: handover date plus 2 working days, else order date plus 3 working days. The estimate itself is not built (open: B5). See ruling 3.
8. **Needs review: `CANCELLED` orders and return eligibility.** `returns_policy_v3_draft.txt` does not mention cancelled orders, so this rule relies only on `orders.status == "CANCELLED"`. **Rule:** a `CANCELLED` order whose courier status is empty or `CANCELLED` has no delivered item to return, so the refund answer is `ineligible` ("Eligibility: cancelled, so not eligible"), not `undetermined`. The answer still points the customer to support@shiokmart.sg or WhatsApp if they believe the status is wrong. A `CANCELLED` order with a contradicting courier status is not decided: `DELIVERED` returns `undetermined` (statuses conflict), and `RTS`, `LOST_CLAIM` or `EXCEPTION` route to customer support (`refund_enquiry_tool` in `shiokmart/tools.py`; golden case T092, PR #63). Agreed in the team review of PR #63 on 2026-11-18; the approver's name is not stated. Confirm: Product Owner, with Jason Ho (client) for sign-off.

---

## 3. docs/policies

File: `data/docs/policies/returns_policy_v3_draft.txt`. This is the only policy file in the package. The v2 policy is not in the package, and the website that shows it was not available for this review.

### Governing source

**Rule: for each case, apply whichever of v2 and v3 is more generous to the customer.** This holds until the website is updated.

- **Why it takes precedence:** two sources say the same thing. The client brief says "v3 draft vs v2 still on the website — honour the more generous one", and the internal note in the v3 file says "legal says honour whichever is more generous until website updated". v3 is a draft "pending legal review", so it cannot replace v2 by itself.
- **What we know about v2:** only what the note in the v3 file says, a "14-day return window for everything". We have no other v2 text.

How the rule applies to each case:

| Case | v3 draft | v2 (from the v3 note only) | What to apply |
|---|---|---|---|
| Return window, ambient items | 7 days, unopened only | 14 days, "everything" | **14 days, unopened** (v2 window, v3 condition; client ruling 17 Nov) |
| Return window, chilled/frozen items | Report within 24h of delivery, with photo | 14 days, "everything" | **24h with a photo** qualifies straight away. A change of mind on a perishable goes to a person. Chilled and frozen are both perishable (client ruling 17 Nov). |
| Wrong item sent | Full refund + redelivery, no return needed | Not known | v3 (only source) |
| Short expiry on delivery (ambient < 30 days, chilled/frozen < 14 days) | Full refund | Not known | v3 (only source) |
| Refund method and timing | Original payment mode in 5–7 working days. Shopee/Lazada follow platform SLA. | Not known | v3 (only source) |
| Allergy complaint | Escalate to management **the same day**. Do not settle through the standard refund flow. | Not known | **Always escalate.** This is a safety procedure, not a question of generosity, so the more-generous rule does not remove it. |

Even when the policy is clear, the app does not approve refunds. It explains whether a case looks eligible and passes it to customer support (ADR-001).

### Decided or approved by

- "Honour the more generous one": Jason Ho, Founder (client brief). The v3 note says legal advised the same thing; the legal contact is not named.
- v3 policy: a draft, not approved ("pending legal review").
- Who approved the v2 policy: Not stated.

### Decision date

- v3 draft: Mar 2026.
- The more-generous rule: Not stated.
- v2 policy: Not stated.
- ADR-001 (read-only refunds): 2026-11-05.

### Conflicts and open items

1. **Resolved (Jason Ho, 17 Nov): v2's conditions.** The client ruled that "more generous" is decided clause by clause: ambient items inside 14 days, unopened (v2 window with v3's condition); chilled and frozen items are perishable, so the 24-hour-with-photo rule applies and a change of mind goes to a person; v3's expiry and wrong-item rules apply because v2 has none. The app qualifies the clear cases and sends the rest to a person. See rulings 2 and 3.
2. **Needs review: the architecture doc gives the wrong rule.** `ARCHITECTURE.md` says "Policies are versioned; system uses latest". That contradicts the client brief and the v3 note. `domain_model.md` ("Pick the more generous rule") is correct. Confirm: Tech Lead (owner of ARCHITECTURE.md).
3. **Partly resolved: the app now applies the policy, with one limit.** Per the client ruling, `shiokmart/tools.py` answers clear cases with "this qualifies under clause X of our returns policy; CS will process it to your original payment method within 5 to 7 working days" (never "approved"), asks once for a missing photo or date, and sends everything else to a person. A general policy question gets a clause-by-clause summary. Limit: with an order ID, a refund can qualify only when the courier file marks the order DELIVERED or LOST_CLAIM, which is June 2026 only, so other orders stay "undetermined" (open: B5, ruling 3). Built in #50 (B11), #63, #66, #67 and #68; requirement 3.6 (multiple or partial refunds) is still incomplete (`README.md`).
   - Refund enquiries without an order ID now retrieve and cite the policy, explain that eligibility is undetermined, and request the missing order and evidence. They do not query order records or invent a pending refund.
   - With an order ID, complaint wording does not bypass delivery checks. Existing refund statuses remain sourced from `refunds`; missing records are explicitly reported.
   - Draft policy clauses and excess-refund reconciliation notes remain in the staff answer. The customer view removes these staff-only blocks. Allergy complaints retain SAME DAY management escalation guidance; no handoff is submitted by the read-only app.
4. **Stale document.** `solution_architecture_design.md` §5 says the "policy content and versioning are not supplied". This was written before the policy file was reviewed and is now out of date.
5. **Paths match.** `REFUND_POLICY_FILE` in `.env` points to the correct file.

