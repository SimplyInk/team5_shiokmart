# Stage 2: verification of label readings

Status: Built and run (rules in `scripts/stage2/rules.py`, version in `RULE_VERSION`). Sections 3, 4 and 8 describe the rules in force.
Companion to `stage1-spec.md` (stage 1, sections 3 and 4).

Stage 2 decides, by code and not by a model, what each extracted fact is worth. It writes flags. It never changes an extracted value, and it never marks a safety-critical fact as passed without a current human check.

---

## 1. Inputs

*Status: implemented (`scripts/stage2/verify.py`, `scripts/stage2/rules.py`).*

| Input | Where | Notes |
|---|---|---|
| OCR text, lines, word confidences | `ocr_scans`, `ocr_lines` (store) | Tesseract 5.5.3, psm 6, eng |
| VLM fields, draft flag, problems | `vlm_scans`, `vlm_problems` (store) | Only rows with the current config hash are used |
| Manual checks | `manual_checks` (store, append-only) | Matched by photo hash and field |
| Photo list and hashes | `data/images/product_labels/` | Read only |

Stage 2 reads the store. It does not call any API.

---

## 2. Fields and their class

| Field | Class | Why |
|---|---|---|
| halal status | **safety** | Customers ask "is this halal". A wrong yes is a religious and safety harm. |
| allergens: contains | **safety** | Allergy complaints escalate the same day (returns policy item 6). |
| allergens: may contain | **safety** | Same complaints; "may contain" is the line people miss. |
| ingredients | **safety** | "What's inside" is a top ticket, and it carries allergens. |
| best before (expiry) | **safety** | Refund entitlement depends on it (policy item 4). |
| storage category | **safety** | Sets the expiry threshold (ambient 30 days, chilled or frozen 14 days). |
| product name | standard | Customers see it, but a wrong name is low harm and easy to spot. |
| net weight | standard | Checked against the catalogue later (not in stage 2 v1). |
| SKU | standard | Checked against the filename (VLM check) and against the SKU printed in the OCR text. A different OCR SKU is a conflict. Catalogue alias check later. |
| batch | standard | The value printed after the BATCH label in the OCR text, compared with the VLM value. Used on the review page; not yet used for any answer. |

---

## 3. Status values

Each row in the verification table has one of these statuses:

| Status | Meaning | Who clears it |
|---|---|---|
| `pass` | Standard field, readings agree, confidence clear | No one needed |
| `ai_read` | A machine read a mark or statement on the label. Not a human check. | A person confirms (`human_confirmed`) in the review UI |
| `unchecked` | Safety field with no current manual check | A person (stage 3) |
| `conflict` | Two readings disagree, or the label contradicts itself | A person |
| `missing` | Empty in both readings and no text found | A person |
| `ambiguous` | Date or wording could mean more than one thing | A person |
| `expired` | Date is before the check date | A person confirms, and the chatbot refuses to say "in date" |
| `low_conf` | A word that carries the value is below the threshold | A person |

Rule: a safety-critical field can only be `pass` if it has a current manual check. Otherwise its best status is `unchecked`, however well the readings agree. Agreement lowers the priority of the review; it does not clear the field.

---

## 4. Field rules

### 4.1 Halal status

Evidence on the label, found in the OCR text (case-insensitive):

| Evidence on label | Reading | Status |
|---|---|---|
| "Certified — MUIS" (also en dash, hyphen or arrow variants) | MUIS halal certification mark printed | `ai_read` (new status). Not a human check. |
| "NON HALAL" | label says non-halal | Answer may cite the label: "label says non-halal". Still recorded as `ai_read` until a human confirms. |
| "NOT CERTIFIED HALAL" | label says not certified | Answer may cite the label: "label says not certified". Recorded as `ai_read`. |
| No halal evidence | unknown | `missing`. Answer: "not on the label; please ask our staff." |

Rules:
- `ai_read` means a machine read the label. It is never shown as verified. The review UI can promote it to `human_confirmed`, and only the review UI sets that, with reviewer and date.
- The chatbot may answer "halal" only from a `human_confirmed` MUIS mark. An `ai_read` MUIS mark gives "the label shows MUIS certification, pending staff confirmation".
- A missing mark is never read as "not halal".
- The VLM's `halal_status` is compared with the OCR evidence. Disagreement is `conflict`.
- Whale's `verified` flag in `outputs/label_checked.json` is not used as a human check until its meaning is confirmed with him.

### 4.2 Allergens

- **Contains:** find the "Contains" or "ALLERGEN INFO" line. The list is compared with the VLM value after normalising case, spacing and punctuation.
  - "Contains none" is a valid reading, but it is still `unchecked`.
  - No "Contains" line found: `missing`.
- **May contain:** find the "May contain" line. Its absence is `missing`, not "no risk".
- Any disagreement between the two readings is `conflict`.
- A word in the allergen line with OCR confidence below the threshold is `low_conf`.

### 4.3 Best before (expiry)

Three formats seen on the 64 labels:

| Format | Example | Rule |
|---|---|---|
| dd Mon yyyy | 04 Jul 2027 | Unambiguous. Parsed. |
| mm/yyyy | 08/2026 | Unambiguous. Parsed as the last day of that month. |
| dd/mm/yy | 22/08/27 | Read as day-first only when the first part is above 12 (it cannot be a month). When both parts are 12 or less (12/01/27), mark `ambiguous`. Never assume a convention. |

Other rules:
- A parsed date before the check date is `expired`, whatever the readings say.
- A missing date is `missing`.
- Seven photos show a month-year before November 2026 (SM-1003, SM-1009, SM-1037, SM-1049, SM-1050, SM-1060, SM-1063). These are `expired`.
- The check date is passed in, not read from the system clock inside the rule, so tests are repeatable.

### 4.4 Storage category

From the storage statement only, never from the product name:

| Statement | Category |
|---|---|
| "cool dry place" | ambient |
| "keep frozen", "-18" | frozen |
| "keep refrigerated", "0-4" | chilled |

- Two different categories on one label: `conflict`. Example: SM-1014 has "frozen" in its name and "Keep refrigerated 0-4°C" on the label. The name does not count.
- No statement found: `missing`.
- The VLM value is compared with the statement; disagreement is `conflict`.

### 4.5 Ingredients

Compared between OCR and VLM after normalising. Disagreement is `conflict`. Low-confidence words in the ingredients line are `low_conf`. Only a person can pass it.

### 4.6 Standard fields

- **Product name, batch:** pass if the two readings agree after normalising, and no word is below the threshold. Otherwise `conflict` or `low_conf`.
- **SKU:** `pass` when the SKU read from the OCR text matches the filename SKU, or when the VLM check says the label SKU matches the filename. A different SKU in the OCR text is `conflict`, and so is a label that prints two different SKUs. SM-1052 is the current example.
- **Batch (added 11 Nov 2026):** the value after the `BATCH` label is the OCR reading. It must contain a digit, so the word `BATCH` is never a value. It is compared with the VLM value: agreement is `clean`, a difference is `conflict` (for example OCR `01624`, model `D1624`), a low-confidence line is `low_conf`. A label with two different batch codes is `conflict`. If the label has no `BATCH` label, the older presence check is used.
- **Extraction (added 11 Nov 2026):** `scripts/stage2/ocr_meta.py` picks the SKU and batch out of the OCR lines. The SKU pattern is `SM-NNNN` or `SMX-NNN`, with or without the word `SKU`; curly quotes count as spaces.
- **Net weight:** stage 2 v1 only checks that the two readings agree. The catalogue check comes later.

---

## 5. Confidence threshold

- Word-level threshold: 60 (Tesseract scale 0-100). **Provisional.** Decision needed (section 8).
- A field is `low_conf` if any word that carries its value is below the threshold.
- Each row records the lowest confidence found, so the threshold can be changed later without rerunning OCR.

---

## 6. Manual checks

- A check counts only if its photo hash equals the current hash of the photo and it covers that field.
- A changed photo has a new hash, so its checks stop counting, and the photo goes back to the queue.
- Stage 2 reads the checks; it never writes them. Recording a check is stage 3.
- The 40 existing checks are the only human work so far. Stage 2 must report, for each one, whether it agrees with the stage 2 reading. Disagreements are reported, not overwritten.

---

## 7. Outputs

### 7.1 Verification table (new, in the store)

```
verification  file_hash, filename, field, class ('safety'|'standard'),
              status, reason, ocr_value, vlm_value, lowest_conf,
              check_date, rule_version, checked_at
```

- One row per photo and field.
- `reason` is a short text naming the rule that fired, for example "label says non-halal" or "date 08/2026 is before check date".
- `rule_version` is a string for these rules. A rule change re-runs stage 2 for every photo; old rows are kept.

### 7.2 Review queue (stage 3 input)

A photo is in the queue when any of its fields is not `pass`. The queue is a query over the verification table, not a separate list. Stage 3 never computes its own flags.

### 7.3 Summary

A short report written with each run: counts per field and status, the number of photos in the queue, and the decisions whose readings have changed since they were made (they reopen). The 40 legacy checks with no value are excluded (see stage 3 §5). The label data quality findings go in `docs/data/data_quality_report.md`, and are counted from the store.

---

## 8. Decisions needed

*Status: decided (table below), and implemented.*

Decided (9 Nov 2026):

| # | Decision |
|---|---|
| S1 | MUIS mark is an `ai_read`, not a check. A person confirms it in the review UI (`human_confirmed`). Only then may the chatbot answer "halal". |
| S2 | "NOT CERTIFIED HALAL" means not certified. It is cited as the label's statement, never as a halal finding. |
| S3 | Ambiguous dates are `ambiguous`. The chatbot says it cannot tell from the label. No convention is assumed. |
| S4 | The reference date is passed into the rule, and stored with every result. Expiry is one comparison: best-before date against that date. |
| S5 | `expired` means the best-before date is before the reference date. The chatbot must not say an expired product is in date. Near-expiry against the policy thresholds uses the delivery date from the order data, applied in the chatbot. |
| S6 | Word threshold stays 60, provisional, pending a look at the word-confidence distribution. |
| S7 | Label categories in scope: halal, allergens, ingredients, best before, storage category. Order, refund and SKU-alias facts come from other sources. |
| D1 | `ai_read` status, as above. |
| D2 | "Check" means a person records what the label says for a field in the review UI. |
| D3 | Expiry is a comparison of the best-before date with a reference date. |
| D4 | SKU aliases can be confirmed in the review UI by our team or the client, never by customers. Each alias is stored with its evidence. Until confirmed, both codes stay separate. |
| S8 | (11 Nov 2026) Rule version `2026-11-11.1`: SKU and batch are read from the OCR text after their labels (`scripts/stage2/ocr_meta.py`), and compared as described in section 4. Every rule change bumps `RULE_VERSION` and re-runs stage 2; the store was re-verified on that date (backup first). |
| S9 | (11 Nov 2026) Word checks (`scripts/stage2/vocab.py`) flag, never decide. Sources are cited in `vocab.SOURCES`: the Wikipedia "List of allergens" (allergen check, closed list), the Warren Nash A-Z ingredient index (generic food words, brands removed), and a team seed. Each flag is a probable misread (conflict) or an unrecognised word (low_conf). Pending, read but not yet in use: the SFA Record of Views (9 Sep 2025) and the SFA additives list (31 May 2024). Neither is a labelling allergen list. |

---

## 9. Tests (to write before the code)

*Status: implemented (`scripts/test_stage2.py`, `scripts/test_stage2_store.py`).*

- Halal: each phrase in section 4.1 gives the status listed; no phrase gives `missing`; a claim is never `pass`.
- Allergens: "Contains none" is `unchecked`; a missing "May contain" line is `missing`.
- Dates: each format parses; `08/2026` is `expired` on 9 Nov 2026; `12/01/27` is `ambiguous`; `22/08/27` is read day-first.
- Storage: the SM-1014 conflict is `conflict`; the product name never sets the category.
- Gate: no safety field is `pass` without a current check, including when both readings agree.
- Staleness: a changed photo's checks stop counting.
- Repeatable: a rerun with the same inputs gives the same rows.
- Manual checks: every manual check in the store is compared, and any disagreement is listed.

---

## 10. Done when

*Status: partly met. One shared store: stages 1 to 3 use `db/product_labels.db`, and the separate databases are dropped (11 Nov 2026).*

- Stage 2 runs on the 64 photos from the store, with no API calls.
- Every safety field has a status and a reason.
- No safety field is `pass` without a current manual check.
- The 7 expired labels and the SM-1014 conflict are flagged.
- The data quality report records the label traps, with counts taken from the store (updated 11 Nov 2026; the comparison with the 40 legacy checks is no longer needed because they are excluded).
- Tests in section 9 pass.

## 11. Current rules (11 Nov 2026)

Rule version `2026-11-11.6` (see `RULE_VERSION` in `scripts/stage2/rules.py`). Settings are in `.env`
(`LABEL_FILE_PATTERN`, `SKU_PREFIXES`, `SKU_DIGITS`); changing one needs a stage 2 re-run.

### 11.1 Word checks (flags only, `scripts/stage2/vocab.py`)

- **Allergen words** are checked against a controlled taxonomy, `scripts/stage2/taxonomy/allergens.yaml` (added 11 Nov 2026). Each category cites its source. A category can list child categories: `seafood` covers `fish`, `crustaceans` and `molluscs`, so a new seafood is added under the right category in the file, without changing code. Halal words on the same line are ignored.
- The EU categories in the taxonomy are from memory and must be checked against Regulation (EU) No 1169/2011, Annex II. The Singapore labelling list is not yet in the file.
- **Ingredient words** are checked against an open vocabulary: the base list (food seed, generic food index, allergen words) plus the words of the model's ingredient and product-name values in the store.
- An unknown word that is a probable misread (close in spelling to a known word, or one OCR confusion away, such as `rn` for `m`) is a `conflict`, and the reason names the cause. An unknown word with no close match is `low_conf`. Nothing is corrected.
- Sources are cited in `vocab.SOURCES`.

### 11.2 SKU and batch from the OCR text (`scripts/stage2/ocr_meta.py`)

- The SKU and batch are read after their labels. A value is compared with the model's value.
- A SKU-shaped token that is not valid (for example `SM-190B`) is a `conflict`, even when the model passes.
- Batch confidence and ingredients confidence are read from the value's own words, not from a label word beside them.

### 11.3 Flow

```mermaid
flowchart TD
  L[OCR lines and model values] --> A{Label line found?}
  A -- no --> M[missing]
  A -- yes --> B{Readings agree?}
  B -- no --> C[conflict]
  B -- yes --> W{Word checks}
  W -- probable misread --> C
  W -- unknown word --> LC[low_conf]
  W -- none --> F{Low word on the value?}
  F -- yes --> LC
  F -- no --> D{Date or safety rule}
  D -- expired --> E[expired]
  D -- standard field --> P[pass]
  D -- safety field --> U[unchecked, needs a person]
```
