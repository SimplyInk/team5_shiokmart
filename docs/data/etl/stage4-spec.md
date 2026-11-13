# Stage 4: distil the finalised metadata for the RAG chatbot

Status: Built for the label facts (`scripts/stage4/distil.py`, writes `db/stage4_build.db`, 504 facts and 8 gaps on the 64 photos: the 8 gaps are the ambiguous day and month dates, not guessed; best before is stored as an ISO date, rule `2026-11-11.6` store). Publish to MySQL is built (`scripts/stage4/publish.py`, database `verified_facts` on the local MySQL, writer user with rights only there; the source `shiokmart` is refused by name and not writable by that user). The chatbot reading `verified_facts` is built (`shiokmart/verified_facts.py`, reader account only; see [label-to-chatbot-spec.md](label-to-chatbot-spec.md)). Not yet built: the tiebreak rules for other sources, and the vector index. The halal codes are confirmed by Shanli; team sign-off is pending. The batch key (§3b) and the store layout (§7) are still proposals until the client confirms the batch practice.
Companion to `stage1-spec.md`, `stage2-spec.md` and `stage3-spec.md`.

## 1. Layers (agreed in outline 10 Nov 2026)

| Layer | What | Store | Writes? |
|---|---|---|---|
| 0. Source (SSOT) | MySQL dump (commerce data), 3PL xlsx, courier CSV, label photos, reviews JSONL, policies, emails | `data/` (zip layout) | Never |
| 1. Raw extract | OCR text and VLM values per photo, one flat file per photo | `outputs/stage1/` flat files, loaded into `db/product_labels.db` | Stage 1 scripts only |
| 2. AI analysis | Rules compare OCR with VLM and flag each field (pass, ai_read, conflict, missing, ...) | `verification` table in `db/product_labels.db` | Stage 2 script only |
| 3. Human verification | A person confirms, corrects or marks unclear each field | `manual_checks` (append-only) in `db/product_labels.db` | Review page only |
| 4. Distil (this stage) | Tiebreak the finalised readings and sources into categorised facts | **New** store for the chatbot (`db/stage4_build.db` for now) | Stage 4 script only, rebuilt from layers 0–3 |
| 5. Serve | RAG chatbot: SQL tools for facts, retrieval for free text | Reads layer 4 (and the SSOT for orders and refunds) | Never |

Layer 4 is rebuilt from scratch each time. It is never edited by hand.

## 2. What stage 4 reads

- Stage 3 decisions only. For each photo and field: the latest `manual_checks` row, or a `pass` from stage 2 where no check is needed. Stage 2 values are not used directly, except where stage 3 accepted them (`source = ai_accepted`).
- Fields with no decision, or marked `unclear`, produce no fact. They appear in a gap report (section 6).
- The SKU alias table and bundle codes from the source data (layer 0), once confirmed.

## 3. Tiebreak rules (who wins when sources disagree)

Each category has one rule. The rule and the winning source are stored with each fact.

| Category | Winning source | Tiebreak |
|---|---|---|
| Allergens (contains, may contain) | Human decision (stage 3) on the label photo | Label photo beats any review or email. Reviews are never a source for allergens. |
| Halal | Human decision on the label photo | An `ai_read` MUIS mark is not a halal fact until a person confirms it. |
| Storage category | Human decision on the storage line | The product name never sets the category (SM-1014 rule). |
| Best before | Human decision | Ambiguous dates are not facts. |
| Ingredients | Human decision on the label photo | As allergens. |
| Net weight | Label photo (human) vs 3PL and catalogue | Units kept separate: label and catalogue in grams; 3PL report in kg. Conflict is a gap, not a guess. |
| SKU (SM- vs SMX-) | Confirmed alias only | Both codes stay until a person confirms. Raw SKU is kept with every fact. |
| Returns policy | v3 draft or v2 on the website | The more generous version wins (client brief). |
| Refunds above order value | Source data | Surfaced as a flag, not capped (CFO request). |

## 3b. Batch key (added 10 Nov 2026)

A SKU can have more than one batch, and the batches can have different expiry dates. A new batch can also reuse the SKU code, by convention or practice. So a label fact is true only for the batch it was read from.

- Every label fact is keyed by `(sku, batch)`, not by SKU alone. This applies to all categories, not only best before: ingredients and allergens can change between batches too.
- The batch comes from the photo's own batch decision (stage 3, the `batch` field on the same photo). A fact whose photo has no decided batch is a gap with reason `batch_unknown`.
- A batch with no photo has no label facts. The gap reason is `no_photo`. The chatbot says so and asks the customer for the batch number, or to check with staff.
- Two photos with the same `(sku, batch)` and different values make a conflict. Stage 4 writes a gap, not a choice.
- A photo is evidence for its own batch only. Stage 4 never copies a fact from one batch to another batch of the same SKU.
- Customer answers cite the batch, for example "expiry 05/2027, batch B9028, from label_SM-1006.jpg".
- Our data has no batch on the order lines, so the chatbot cannot name the customer's batch. It lists the batches we have photographed and says other batches may differ.

## 3a. Halal mapping (four codes confirmed by Shanli, 11 Nov 2026; team sign-off pending)

Stage 3 decides the wording on the label. Stage 4 turns it into one coded value. Only a human decision produces a fact.

| Human decision (stage 3) | Coded value | Notes |
|---|---|---|
| MUIS certification mark, confirmed by a person | `CERTIFIED` | An `ai_read` mark is not a fact until a person confirms it. |
| Statement "NON HALAL" (label says non-halal) | `NON_HALAL` | The ERD (`docs/data/er_diagram.md`) was `NON_HALAL_PORK` on `origin/main`; changed to `NON_HALAL` on 11 Nov 2026 because the label does not say pork, and `origin/main`'s old OCR check (since removed) already used `NON_HALAL`. The remote ERD still says `NON_HALAL_PORK`, so the team must update it on the remote. |
| Statement "NOT CERTIFIED HALAL" | `NOT_CERTIFIED` | Answer cites the label's wording. It is not a halal finding. |
| No halal statement on the label, confirmed by a person | `NONE` | Answer: "no halal information on the label; please ask our staff". Never "halal" or "not halal". |
| Unclear, or unresolved | no fact | Gap. |

Rules:
- Only `CERTIFIED` may be answered as halal, and only with the photo file cited.
- `NONE` must never be turned into `NOT_CERTIFIED` or `NON_HALAL` (the two are different facts).
- The wording shown to the customer comes from the label statement, not from the coded value.

## 4. Output tables (draft)

**Planned change (11 Nov 2026, proposal):** `gap` gets a `domain` column (label, catalogue, 3PL, review, policy, email) and a SKU-level row for links across domains, for example a catalogue SKU with no label photo (reason `no_photo`). Facts stay per category, each with its `source_kind`.

```
fact           fact_id, sku, batch, category, value_norm, value_raw, source_kind,   -- source_kind: human_typed | ai_accepted | policy | catalogue
               decision_id, photo_file, photo_hash, line_id, rule_version, built_at
allergen_list  name            -- fixed vocabulary, e.g. nuts, sesame, gluten, shellfish, milk, egg, soy, wheat, fish
storage_category  name         -- ambient | chilled | frozen
gap            sku, batch, category, reason -- where no fact exists (unclear, missing, unresolved, conflict, batch_unknown, no_photo)
sku_alias      sku_a, sku_b, status, evidence
build_log      built_at, rule_version, counts_json
```

Allergen and halal answers are built from the `fact` rows for the category. Never from the raw review text.

## 5. Vector index (free text only)

**Status (11 Nov 2026): tentatively excluded.** The team has not reviewed the vector work (Chris's PR 28, open), and no use case for it has been agreed. Nothing here is built, and layer 4 does not depend on it. Revisit after team review.

- Reviews (2,200), policies and emails only. Not label facts, not prices, not stock (ETL principle 5).
- Each vector set stores the embedding model name and version with it. A model change means re-embedding everything (ETL principle 8).
- Vectors live in a separate index, built from the same rebuild step. Whether that index is a file, an extension in the database, or a separate service is open (section 7).

## 6. Gap report

Every category with no fact for a SKU is listed with its reason. The chatbot says "not on our records" for these, never a guess. The gap list is also what the team reviews next.

## 7. Open decisions

1. **Storage for layer 4.** SQLite for the demo, as now. Postgres only if the team decides to move (the architecture doc lists this as a scale-up option, not a decision). Needs a team yes.
2. **Vector index.** None for the demo, or a local index for reviews and policies. Recorded as ADR-007 (proposal); the workflow in DECISIONS.md says it is deferred to post-demo unless the team decides otherwise.
3. **Allergen vocabulary.** Fixed list (section 4) agreed with the team. Anything outside it goes to a gap, not a guess.
4. **Rebuild or incremental.** Proposal: full rebuild each run (cheap, always consistent).
5. **Who signs off a stage 4 build.** Proposal: the stage 3 reviewer runs it; a second team member checks the gap report.

## 8. Done when (draft)

- Stage 4 rebuilds layer 4 from layers 0–3 with no API calls.
- Every label fact has a batch, or is a gap with reason `batch_unknown`.
- Every fact has a source kind, a decision ID or policy ID, and a rule version.
- No allergen or halal fact exists without a human decision on a label photo.
- The gap report lists every unresolved category.
- Tests: tiebreak rules (section 3), gap rule, a rebuild gives the same rows, no fact from an `ai_read` halal mark.
