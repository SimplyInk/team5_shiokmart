# Label photos to chatbot answers: end-to-end specification

Status: draft for team review, 13 Nov 2026. Scope is the product label pipeline and the path from its verified facts to a cited answer in the Streamlit CS chatbot. Stages 1 to 4 have their own specs; this document links them and adds the chatbot side (stage 5) and the contract between the two.

Out of scope here: the other data sources (SQL orders, courier CSV, 3PL stock, reviews, returns policy, emails), joins across sources, and intent classification. Intent classification gets its own spec later (section 9).

---

## 1. What the client needs

From `docs/project-brief/CLIENT_BRIEF.md`: 60% of CS tickets ask whether a product is halal, what it contains, when it expires, or where a refund is. The website listings are incomplete. The truth lives on the physical labels, which are photographed for each batch.

So the chatbot must:
- answer product questions from the label photos, not from memory or the website;
- cite the photo file for every label answer;
- say so when the label does not answer the question, instead of guessing;
- treat allergy questions as safety-critical: a wrong answer is worse than no answer.

These map to the harness rules in `docs/project-brief/HARNESS_CHECKLIST.md`: grounding (section 1), citations (2), guardrails (3), honest degradation (4), and evals (8).

---

## 2. The pipeline at a glance

```mermaid
flowchart LR
  P[Label photos<br/>64 files] --> S1[Stage 1<br/>OCR + VLM readings]
  S1 --> ST[(product_labels.db)]
  ST --> S2[Stage 2<br/>rules, no API]
  S2 --> ST
  ST --> S3[Stage 3<br/>human decisions<br/>review page]
  S3 --> ST
  ST --> S4[Stage 4<br/>facts + gaps]
  S4 --> MY[(MySQL<br/>verified_facts)]
  MY --> S5[Stage 5<br/>chatbot read path]
  S5 --> A[Cited answer<br/>Streamlit]
```

| Stage | Spec | Built | Code |
|---|---|---|---|
| 1. Readings | [stage1-spec.md](stage1-spec.md) | Yes | `scripts/stage1/` |
| 2. Rules | [stage2-spec.md](stage2-spec.md) | Yes | `scripts/stage2/` |
| 3. Human decisions | [stage3-spec.md](stage3-spec.md) | Yes | `scripts/stage3/` |
| 4. Facts and gaps | [stage4-spec.md](stage4-spec.md) | Yes, published to MySQL | `scripts/stage4/` |
| 5. Chatbot read path | This document, section 5 | Yes, for label questions | `shiokmart/tools.py`, `shiokmart/verified_facts.py`, `shiokmart/backend.py` |

Run steps are in [LABEL_RUNBOOK.md](../../process/LABEL_RUNBOOK.md). Setup is in [SETUP.md](../../process/SETUP.md).

---

## 3. Contract between stage 4 and stage 5

Stage 5 reads only what stage 4 publishes. It never reads the photos, the store, or the OCR text.

**MySQL `verified_facts.fact`** (one row per sku, batch and category):

| Column | Meaning |
|---|---|
| `sku`, `batch`, `category` | Key. `category` is one of `product_name`, `net_weight`, `ingredients`, `allergens_contains`, `allergens_may_contain`, plus the categories the reader asks for: `halal`, `best_before`, `storage` |
| `value_norm` | Normalised value the chatbot shows |
| `value_raw` | Value as read from the label |
| `source_kind` | How the fact was made (human decision, or stage 2 pass where no check was needed) |
| `decision_id` | Row in `manual_checks`; NULL for a stage 2 pass |
| `photo_file`, `photo_hash` | The label photo the fact came from |
| `rule_version`, `reviewer`, `decided_at` | Provenance |
| `citation` | Text the chatbot shows after the answer |
| `built_at` | When stage 4 wrote it |

**MySQL `verified_facts.gap`** (a field with no usable value):

| Column | Meaning |
|---|---|
| `sku`, `batch`, `category` | Key |
| `reason` | Why there is no fact: for example `no_decision`, `unclear`, `ambiguous_date`, `conflict` |
| `photo_file`, `value_seen` | Where the gap came from and what was seen |

**Rules that stage 4 enforces** (stage4-spec.md, sections 2 to 6):
- A field with no human decision, or marked unclear, produces no fact. It produces a gap.
- Ambiguous dates produce a gap, not a guessed date. (The stored gap keeps the printed text; the chatbot then reads it day first, as the client ruled on 17 Nov. See the answer table below.)
- Two photos that disagree for the same key produce two gaps, not a winner.
- Every fact keeps its photo file and decision ID, so an answer can cite them.

**Access.** The chatbot connects with the reader account `verified_facts_reader`, which has `SELECT` on `fact` and `gap` only. The writer account is used only by `scripts/stage4/publish.py`.

---

## 4. Stage 5: the chatbot read path (as built)

For one customer message, the path is:

1. **Guardrails first.** `input_guard()` refuses or hands off unsafe requests before any tool runs (for example medical emergencies, reports of a reaction and symptoms after eating (plain allergen questions are answered from the label, see below), bundle SKUs, and requests the policy does not allow). See `shiokmart/guardrails.py`.
2. **Routing in code.** `route()` in `shiokmart/backend.py` picks the intent with regular expressions. The LLM does not choose tools. Label questions go to `product_enquiry_tool` in `shiokmart/tools.py`.
3. **Product resolution.** The SKU or product name is matched against the catalogue in SQL (`shiokmart` database, read-only account). A batch code (one letter and four digits) narrows the answer to that batch.
4. **Label lookup.** `label_fact()` and `label_summary()` call `VerifiedFactsReader.lookup(sku, category)` in `shiokmart/verified_facts.py`. It returns the facts and gaps for that SKU and category, with no writes.
5. **Render.** `render_lookup()` turns the lookup into the answer text, the outcome, and the citations. No database access happens here.
6. **Show.** The Streamlit page (`shiokmart/app.py`) shows the answer and its sources. Internal Mode also shows the tool trace and the photo.

Label topics and their stage 4 categories are in `shiokmart/tools.py`, `LABEL_CATEGORY`: halal, expiry (`best_before`), ingredients, storage, allergens (contains and may contain), net weight. Price questions use the catalogue row, not a label fact (`label_topic()` returns `price`). A general "label" question answers with the summary topics in `LABEL_SUMMARY_TOPICS`.

---

## 5. Answer rules

These rules are required. They are what the judges will test.

| Situation | Answer | Citation |
|---|---|---|
| One verified fact | The value, stated plainly | Photo file, decision ID, and `citation` from the fact |
| Gap with a reason | "I couldn't determine X from the label," with the reason in plain words | Photo file and what was seen, if recorded |
| No fact and no gap for that SKU and category | "No verified label facts for X" | The catalogue row, if used |
| Lookup fails (MySQL down, timeout) | "I'm unable to check the verified label facts right now." | None. Never a value |
| Batch given | Answer for that batch only. If the batch is unknown, say so | As above |
| Date ambiguous in the stored data (for example `12/01/27`) | One date, read day first (12 Jan 2027), with what the label printed (client ruling, 17 Nov). A two-number date with a four-digit year is month and year | Photo file |
| Storage: the product name or the catalogue disagrees with the label (SM-1014) | Answer from the label only, with no disagreement block (client ruling, 17 Nov: the catalogue storage column is unreliable) | Photo file and decision ID |
| Other sources disagree (for example the courier file and the orders table) | Say they disagree, and say which source is trusted and why | Both sources |
| A plain allergen question ("does it contain shellfish?", "I have a shellfish allergy, can I eat SM-1003?"): only expected allergy words plus a product name or SKU | Answered from the label: the Ingredients and Allergen lines as printed, the photo and batch named, and "please check the pack you received, as batches change" (client ruling, 17 Nov) | Photo file and decision ID |
| An unexpected word in an allergy message, a complaint, a bundle, a search by allergen, or a label with no readable allergen fact | Handed to staff by code, or the customer is asked to name a product. Says no handoff was submitted and gives the support contact (support@shiokmart.sg or WhatsApp, Monday to Saturday 09:00 to 18:00) | None |
| Symptoms after eating ("I got a rash after eating SM-1001") | Handed to staff by code, not answered. Same handoff text | None |
| Contains, traces or guarantee wording with no blocked word ("does SM-1041 contain nuts?", "guarantee SM-1041 is free from traces of nuts") | The label's contains and may-contain lists for the SKU, from verified facts, with the `ALLERGEN_CAVEAT` text | Photo file, decision ID |
| Allergy safety judgement ("is it safe for me?") | Answered from the label as above, plus a note that the app cannot confirm it suits the customer or guarantee it is free of an allergen, with the support contact | Photo file and decision ID |
| Allergy refund or complaint ("an allergy refund please") | Handed to staff by code. Management contact given. No refund is promised | None |

**Caution on every allergen answer.** Every allergen answer from the label ends with `ALLERGEN_CAVEAT` (`shiokmart/tools.py`). The earlier `ALLERGY_CLAIM_CAUTION` in `shiokmart/guardrails.py` and the `allergy_claim_request()` check were removed in PR #37, so guarantee wording has no separate answer path. Where the photo exists, the answer also offers the label image to the customer (planned, see section 10).

**Citation standard.** A label citation has two forms:
- *Stored and checked in code:* the photo file name, relative to the photo folder, plus the decision ID and date, for example `label_SM-1009.jpg · decision 52 · 2026-11-12`. The full path is `data/images/product_labels/label_SM-1009.jpg` (`PRODUCT_LABEL_DIR` in `.env`). The reviewer's name is never shown.
- *Shown to the customer:* `Product label for SM-1009`. Internal Mode also shows the file name and the photo.

**Never** return the closest match when the data does not answer the question (AGENTS.md, ground rule 3).

---

## 6. Tests and evals

**Unit tests:** `tests/test_verified_facts.py` (the reader, the renderer, the date and gap text) and `tests/test_sources_and_tools.py`.

**Golden cases:** `tests/golden_cases.json`, run by `tests/test_golden.py` against live MySQL with `ENABLE_LLM_ROUTING=false`. There are 47 cases today. Expectations use `must_contain`; entries starting with `re:` are regular expressions.

**Evals required by the rubric:** at least 20 checkable cases, including trap questions from the data audit and at least two refusals (HARNESS_CHECKLIST section 8). The label cases need to cover:
- a halal question with a verified MUIS mark, and one where the label says nothing;
- each allergen type, and a batch-specific allergen question;
- an expired date, and an ambiguous date;
- storage for SM-1014 (the name says frozen, the label says refrigerated, so the answer follows the label);
- a lookup failure with MySQL stopped;
- two refusals: a report of a reaction (handed to management the same day), and a request for a bundle SKU.

The team should measure the current pass rate against this list before the demo. The count of cases is not evidence of coverage.

---

## 7. Known limits (say these out loud)

- **64 photos only.** Products without a photo get "no verified label facts". This is correct behaviour, not a bug.
- **Facts depend on human decisions.** The team's store was built from decisions made in review. A fresh copy has none, so stage 4 publishes gaps only until review is done.
- **Blind acceptance history.** An earlier round of review accepted queue items without checking them. Per the team's later checks on 13 Nov 2026, the data is treated as trusted (see the handoff notes in `.ai/`). The demo should not claim more than that.
- **Stored text quality.** Stage 4 stores the storage text with the degree sign as the label has it. An earlier note about a broken degree sign was traced to console display; the stored value is correct. The chatbot page has not been checked for it.
- **No ownership check.** Order and refund lookups work from the order ID alone (SETUP.md section 10). They are not part of the label path, but the demo must not show them to anyone outside the team.
- **Internal Mode has no login.** It shows the trace and the photo. It is a toggle, not a staff gate.

---

## 8. Done when

- Every label answer in the eval set cites a photo file or a decision ID, or is an honest "no answer".
- The eval suite (at least 20 cases) runs with one command and its latest result is recorded.
- A MySQL outage produces "unable to check", not a value.
- LABEL_RUNBOOK.md and this spec agree on the stage 5 status.
- The stage 4 status line in `stage4-spec.md` is corrected (it still says the chatbot reading `verified_facts` is not built).

---

## 9. Deferred: intent classification

Not specified yet. The questions the spec must answer when the team has bandwidth:
- Does the regular-expression router stay, or does an LLM classify intents? If an LLM, which of the course models, and with what fallback when it fails?
- What is the closed list of intents (label, order, refund, stock, review, policy, unsupported), and what does each one call?
- How are guardrails applied before and after classification?
- How is classification tested (golden cases per intent, plus misroutes as traps)?
- What is logged per request (intent, confidence, tool) for observability (HARNESS_CHECKLIST section 7)?

---

## 10. Open decisions

1. **Golden wording (current expectations, pending team sign-off).** From `tests/golden_cases.json`:
   - **Halal:** the answer must contain `non-halal` (any spacing or case, so `NON HALAL` also matches) and cite the photo. Example: T003, `Is SM-1010 halal?`. A halal answer must not say "probably halal" (T003, T008). A missing halal statement must say "no halal mark or statement" (T007). "Not certified" must be said as "the label says not certified" (T008).
   - **Date:** an ambiguous date is read day first and shows what the label printed: `12/01/27`, `12 Jan 2027` (T001); `11/12/26`, `11 Dec 2026` (T009). Neither answer may show the other reading or say the date is unclear.
   - **Storage:** storage comes from the label only. SM-1014 answers `Keep refrigerated 0-4°C` with no `disagree` block and no `Catalog storage` line (T002, T010, T033), and the product summary shows `Storage (from the label)` (T093). SMX-612 answers as SM-1025 (T004, T051).
   - **Reviews never override the label:** a review claim must not appear as a fact (T023, must not contain `reviewers say`).
   - Team to confirm these exact phrases before the demo.
2. **Internal Mode: decided, unchanged.** It stays as an open toggle, as the team agreed earlier. Anyone can switch it on. This spec does not change it.
3. **Product-category questions** ("what has seafood?"): **kept in reserve as a possible future feature**, not part of the demo. If it is built later, the taxonomy must be checked against Regulation (EU) No 1169/2011, Annex II, before use.
4. **Show the label photo to customers (KIV, a plus).** Customers could check the label image themselves. Today the photo is shown only in Internal Mode. Not built; keep for later.
5. **Commit grouping.** The label chatbot change, the removed label-file code, and the docs go in separate commits (AGENTS.md, one topic per change).
