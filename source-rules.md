# Source rules: ShiokMart

Owner: ngys9919 (git user; full name not stated). Last reviewed: 2026-11-08.

How to read this file:

- **Governing source**: the source the app must answer from for that kind of fact.
- **Needs review**: an open conflict. It names the sources that disagree and who should confirm the decision.
- **Not stated**: the project documents do not record this. Nothing here is guessed.
- Team role holders are listed as "[Name TBD]" in `docs/process/TEAM_CHARTER.md`. Below, they are named by role only. Under the charter, the Data Engineer owns data quality and data-model decisions, the Tech Lead owns `DECISIONS.md` and architecture, and the Product Owner owns feature scope.

---

## 1. label-checked.json

File: `data/images/product_labels/.vlm-gpt-4o-mini/label_checked.json` (64 rows, one per `SM-` label photo).

### Governing source

- **Ingredients, allergens, halal status, best-before, batch, storage:** the physical label photo `data/images/product_labels/label_<SKU>.jpg` is the source of truth. `label_checked.json` is the team's transcription of that photo, and it is the only label source the app reads (`shiokmart/data.py`, `label()`). The app accepts a row only if `verified` is `true`.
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
   - `scripts/ocr/verify_labels.py` states that a label with no flags is "consistent… not verified".
   - Until each row is checked against its photo, halal and allergen answers from this file are not safe.
   - Confirm: Whale (producer) and the Data Engineer.
2. **Needs review: wrong file path in config.** `.env` and `.env.example` set `LABEL_CHECKED_JSON=outputs/label_checked.json`, but that file does not exist. `outputs/` holds only `label_extract.json`. As configured, every label lookup fails with "Verified label data is not available". `PRODUCT_LABEL_DIR=data/docs/images` and `ARCHITECTURE.md` (`data/docs/images/`) also disagree with the actual folder, `data/images/product_labels/`. Confirm: Tech Lead.
3. **Needs review: wrong non-halal count.** `er_diagram.md` calls SM-1003, SM-1005 and SM-1010 "the three non-halal ones". `label_checked.json` has 11 SKUs that are NON HALAL or NOT CERTIFIED HALAL: SM-1003, 1005, 1010, 1012, 1018, 1023, 1028, 1032, 1033, 1041 and 1060. `data_quality_report.md` lists a different set of six. Confirm: Data Engineer.
4. **No halal value for 8 SKUs.** SM-1006, 1019, 1030, 1035, 1039, 1051, 1056 and 1062 have `halal_status` null. The rule in `er_diagram.md` is that "No halal information on the label" must never be answered as halal. This is settled; the app must keep following it.
5. **The label contradicts itself (SM-1014).** The name says "frozen", but the storage line says "Keep refrigerated 0-4°C". The rule in `data_quality_report.md` is to show both and cite the label. Settled.
6. **Needs review: no labels for `SMX-` SKUs.** The 6 `SMX-` SKUs have no label photo. `data_quality_report.md` says to use the `SM-` twin's label "(Team to confirm)". `domain_model.md` and `er_diagram.md` say the `SMX-` to `SM-` mapping is on hold until the client confirms it. Example: the catalogue lists SMX-612 as ambient, while its twin's label (SM-1025) says "Keep frozen -18°C". Confirm: Jason Ho (client) for the mapping, then the Data Engineer.
7. **Ambiguous best-before dates.** SM-1005 shows `12/01/27` and SM-1041 shows `11/12/26`. The team rule is to read them as DD/MM (Singapore) and record the assumption (`data_quality_report.md`). Who approved this rule: Not stated.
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
   - The CFO needs one agreed definition and one figure. Confirm: Data Engineer, with Jason Ho / CFO on which definition to use.
2. **Needs review: `SMX-` duplicate products.** The six `SMX-`/`SM-` pairs are matched by name only. They have different prices, and every `SMX-` row has a NULL weight. Sources disagree on the rule: `solution_architecture_design.md` says "refer to `SM-` (`SMX-` is the old product)", while `domain_model.md` says the mapping is on hold until the client confirms it. Confirm: Jason Ho (client).
3. **Needs review: bundle SKUs.** `BND-*` SKUs appear on 429 order lines but not in `catalog`. Their contents are unknown, and the dump says they "live in the old system only". Whether to route bundle questions to a person is TBC (`solution_architecture_design.md`). Confirm: Jason Ho for the contents, the Product Owner for the routing.
4. **Needs review: PARTIAL_REFUND orders with unpaid refunds.** All 631 `PARTIAL_REFUND` orders have a refund row, but 126 of those refunds are REJECTED and 122 are PENDING. The rule is to flag the conflict and not pick one (`domain_model.md` R8). What the customer should be told: Not stated. Confirm: Product Owner.
5. **Status names.** `shiokmart/tools.py` also accepts `REFUND`, but the dump only uses `REFUNDED`. This is documented as harmless in `solution_architecture_design.md`.
6. **Needs review: refund requirement 3.6 is incomplete.** The source text stops mid-sentence ("same order id can on…"), so the rules for multiple or partial refunds are unknown (`solution_architecture_design.md` §12). Confirm: Product Owner, with the client.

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
| Return window, ambient items | 7 days, unopened only | 14 days, "everything" | **14 days** (v2) |
| Return window, chilled/frozen items | Report within 24h of delivery, with photo | 14 days, "everything" | **14 days** (v2) |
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

1. **Needs review: v2's conditions are unknown.** We only know v2's 14-day window. We do not know whether v2 also required items to be unopened, a photo, or a report within a set time. Until someone confirms the full v2 text, the app should not apply v3's "unopened only", "photo evidence" or "within 24h" conditions to refuse a return that falls inside 14 days. Those cases go to a person. Confirm: Jason Ho, with ShiokMart legal (contact not named), from the v2 page on the website.
2. **Needs review: the architecture doc gives the wrong rule.** `ARCHITECTURE.md` says "Policies are versioned; system uses latest". That contradicts the client brief and the v3 note. `domain_model.md` ("Pick the more generous rule") is correct. Confirm: Tech Lead (owner of ARCHITECTURE.md).
3. **Needs review: the app does not apply the 14-day window.** `shiokmart/tools.py` sees that the policy mentions both 7 and 14 days and says "the more generous window must be honoured". It still never gives a positive eligibility answer, because the policy is a draft and requirement 3.6 is incomplete (`README.md`). The client brief asks the app to "apply our returns policy correctly". Confirm: Product Owner (scope) and Agent Developer (workflow logic).
4. **Stale document.** `solution_architecture_design.md` §5 says the "policy content and versioning are not supplied". This was written before the policy file was reviewed and is now out of date.
5. **Paths match.** `REFUND_POLICY_FILE` in `.env` points to the correct file.

---

## 4. docs/reviews

File: `data/docs/reviews/product_reviews.jsonl`. It has 2,200 reviews (IDs 60000–62199), dated 2025-06-01 to 2026-06-30.

### Governing source

- **This file governs only what customers said** about a product, such as sentiment, complaints and themes. It is never the source for a product fact.
- **Why:** reviews are customer opinions. The client brief says allergy questions are safety-critical ("wrong answer is worse than no answer"). `review_data_audit.md` and `data_quality_report.md` say halal, allergen and weight mentions in reviews are claims, not facts. Precedence: Database > Labels > Reviews (ARCHITECTURE.md).
- **Rules for using reviews:**
  - Cite the `review_id`.
  - Call it a customer review.
  - Remove duplicates using text + channel + date + SKU.
  - Treat generic repeated text as low-information.
  - Never quote reviewer names.
  - Keep `SMX-` reviews under their own SKU until the mapping is confirmed.

### Decided or approved by

Not stated. The rules come from `review_data_audit.md`, which has no named author or approver.

### Decision date

- Review audit: 5 Nov 2026 (`review_data_audit.md`).
- Approval: Not stated.

### Conflicts and open items

1. **Needs review: a review contradicts a label (SM-1046).** Review 60018 says the customer found prawn in the packet. The label (`label_SM-1046.jpg`) lists gluten and milk, and its may-contain line names nuts, sesame and gluten, but no shellfish. The rule is to give the label text, say a customer report disagrees, and refer the customer to a person. The human photo check has no record, because `.review/manual_flags.json` does not exist. Confirm: Data Engineer.
2. **Needs review: whether reviews may appear in product introductions.** Using positive reviews is TBC (`solution_architecture_design.md` §12). Confirm: Product Owner.
3. **Needs review: wrong file references.**
   - ARCHITECTURE.md gives the path as `data/docs/reviews.jsonl`.
   - `solution_architecture_design.md` describes a `shiokmart_product_reviews.sql` file, which is not in the package.
   - The actual file is `data/docs/reviews/product_reviews.jsonl`.
   - Confirm: Tech Lead.
4. **Repeated-text count.** `domain_model.md` says "87 repeated texts (not re-checked)". `review_data_audit.md` (5 Nov) re-counted from a full read: 87 repeated texts across 2,061 rows. The audit is the later and fuller check, so it governs. Settled.
5. **Weight claims in grams.** 191 reviews quote weights in grams. Compare them with the catalogue's `net_weight_g`, never with the 3PL weights in kg. Settled (`data_quality_report.md`).
