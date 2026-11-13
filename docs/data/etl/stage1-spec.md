# Label extraction, verification and review: specification

Status: Mostly built (10 Nov 2026). Check each section against the code before relying on it.
Scope: product label photos only (`data/images/product_labels/`, 64 files). Reviews, policies,
emails, orders and refunds are out of scope for this spec.
Team copy (promoted from local notes, 10 Nov 2026).

Principles from `ETL-principles.md` that apply here: keep raw data untouched (1), tie every
fact to its source hash (2), make loads idempotent (3), quarantine rather than drop (4), and
treat extracted values as unverified until a person checks them (10).

---

## 1. Goal

Each label photo becomes a record the chatbot can cite. A record says what the label says, how
sure we are, and whether a person has checked the facts that matter.

The chatbot must never answer a safety-critical question (halal, allergens, expiry, storage)
from an unchecked extraction. "Not yet manually verified" is an acceptable answer.

---

## 2. Why the chatbot needs this (source material)

From `data/docs/emails/2026-06-25_founder_brief.txt`: about 60% of CS tickets are "is this halal",
"what's inside", "when expire", "where's my refund". Product information lives on the physical
labels; the website listings are incomplete.

From `data/docs/policies/returns_policy_v3_draft.txt`:
- Item 4: expiry must be at least 30 days on delivery for ambient items, and at least 14 days for
  chilled or frozen. Otherwise the customer is entitled to a full refund. The threshold depends
  on the storage category, so the storage category is safety-critical.
- Item 6: allergy-related complaints go to management the same day. Allergen answers must be right.

Observed in the OCR text of the 64 labels (existing, `ocr_scans`):
- "Store in cool dry place" (ambient): 44 photos
- "Keep frozen -18°C" (frozen): 13 photos
- "Keep refrigerated 0-4°C" (chilled): 6 photos
- Conflicting: SM-1014, product name "Durian Mochi (frozen)" but storage line "Keep refrigerated 0-4°C". 1 photo.

---

## 3. Stage 1: extraction

*Status: implemented (commits 95a3008, ba7e3db, 48d885a, fabbfd8, 72cb0d2).*

### 3.0 Current flow (as built)

*Status: implemented and committed on `feat/stage1-flatfiles`.*

Each photo produces one flat file per step, keyed by its SHA-256. The ingester is the only
writer to the database. The export rebuilds the `outputs/` files from the database.

```mermaid
flowchart LR
    P[("data/images/product_labels/*.jpg<br/>read only")]

    subgraph ORCH["Orchestration"]
        RUN["run_stage1.py<br/>--dry-run / --ocr / --vlm"]
        BATCH["ocr/extract_labels.py<br/>batch runner (pending, SKU order)"]
    end

    subgraph STEP["One photo at a time"]
        OCR["stage1/ocr_one.py<br/>(calls ocr/ocr_labels.py)"]
        VLM["stage1/vlm_one.py<br/>hash check, budget, one call"]
    end

    FO[("outputs/stage1/ocr/&lt;sha256&gt;.json")]
    FV[("outputs/stage1/vlm/&lt;sha256&gt;.json")]
    ING["stage1/ingest.py<br/>only writer of the store"]
    FF["stage1/flatfiles.py<br/>hash-keyed, atomic writes"]
    DB[("db/product_labels.db<br/>SQLite")]
    MC["manual_checks<br/>(append-only, by hash)"]
    EXP["stage1_export.py"]
    OUT[("outputs/label_extract.json<br/>outputs/ocr-tesseract/")]
    SPEND[("docs/spend/&lt;member&gt;.jsonl")]

    RUN --> OCR
    RUN --> BATCH
    BATCH --> VLM
    RUN --> ING
    RUN --> EXP
    P --> OCR --> FO
    P --> VLM --> FV
    VLM --> SPEND
    OCR -. uses .-> FF
    VLM -. uses .-> FF
    FO --> ING
    FV --> ING
    ING --> DB
    MC --> DB
    DB --> EXP --> OUT
```

Rules the diagram encodes:
- Photos are read, never written.
- A step is skipped only when a finished flat file exists for the photo's exact hash.
- `run_stage1.py` runs the export on every run. This is the cause of the empty-file bug (3.8).
- `extract_labels.py` re-exports `produce()` from `vlm_one.py`, so older imports still work.

**Purpose:** produce raw readings of each photo, and store them with provenance. No judgement
happens here.

### 3.1 Inputs

*Status: implemented.*
- Each `*.jpg` in `data/images/product_labels/`, read as bytes. Never written to.

### 3.2 Processed check (idempotence)

*Status: implemented.*
A photo is skipped for a given stage only if the store already holds a result that matches all of:
- the photo's SHA-256 (`file_hash`), not its filename;
- the stage (`ocr` or `vlm`);
- the tool version (Tesseract version and config, or the VLM model name);
- the prompt version (a hash of the VLM prompt text, or the OCR settings).

Any mismatch means the photo is processed again. A photo that changed has a new hash and is
processed as new. A prompt change re-runs every VLM call, and that is deliberate: it is a
new reading and the store keeps both.

### 3.3 Per-step status

*Status: implemented.*
Each stage records its own status: `ok`, `failed` or `pending`. If VLM fails after OCR succeeded,
the rerun redoes only VLM.

Failures are recorded with an error type, not a message that might contain client data. They are
not retried automatically. A retry is run only with `--retry-failed`, because a retry can cost money.

### 3.4 Budget

*Status: implemented (budget check before each paid call).*
Before every VLM call: check the budget (`scripts/spend_log.py`), reserve the estimated cost, and
stop if the budget would be exceeded. After the call, record the actual tokens and cost to
`docs/spend/<member>.jsonl`. A failed call still counts against the budget.

### 3.5 Missing photos

*Status: implemented.*
A photo that is no longer on disk is marked `present = 0`. Its rows are kept. Nothing is deleted.

### 3.6 Storage (proposed tables)

*Status: implemented in `db/product_labels.db`. The split into separate stores is not done.*

```
photos         file_hash PK, filename, first_seen_at, last_seen_at, present
extraction_run id, file_hash FK, stage ('ocr'|'vlm'), tool, tool_version, prompt_hash,
               status ('ok'|'failed'), error_type, started_at, finished_at,
               input_tokens, output_tokens, cost_usd
ocr_line       run_id FK, line_no, text, mean_conf, min_conf
vlm_field      run_id FK, field, value_raw, value_norm, problems
```

The existing `ocr_scans`, `ocr_lines`, `vlm_scans` and `manifest` tables are close to this. Whether
to migrate them or start new is decision D1 in section 8.

### 3.7 Existing code to reuse, and where it lives

*Status: implemented.*

All stage-1 code goes in `scripts/stage1/`. Current locations and the target:

| Module | Now | Target |
|---|---|---|
| OCR per photo (Tesseract, lines, confidence) | `scripts/stage1/ocr_one.py` (calls `scripts/ocr/ocr_labels.py`) | `scripts/stage1/ocr_one.py`. Already there. |
| VLM call and problem checks (`read_label()`, `checks()`, `produce()`) | `scripts/stage1/vlm_one.py` (done, uncommitted; `extract_labels.py` re-exports) | `scripts/stage1/vlm_one.py`. Done. |
| Store connection and append-only triggers (`manual_checks`) | `scripts/label_store.py` | `scripts/stage1/store.py` |
| Flat-file layer (hash-keyed JSON, atomic writes) | `scripts/stage1/flatfiles.py` | `scripts/stage1/flatfiles.py`. Already there. |
| Ingest (flat files to store) | `scripts/stage1/ingest.py` | `scripts/stage1/ingest.py`. Already there. |
| Orchestration and export | `scripts/run_stage1.py`, `scripts/stage1_export.py` | `scripts/stage1/run.py`, `scripts/stage1/export.py` (see 3.8 before moving the export) |

Rules for the move:
- Move in one step, with imports and tests updated together, not piece by piece.
- Keep `scripts/ocr/ocr_labels.py` where it is until the team agrees, because Whale's work
  depends on it. Stage 1 calls it.
- Moving `scripts/ocr/extract_labels.py` changes the command people run. Update
  `docs/process/SETUP.md` and `AGENTS.md` in the same PR.
- Nothing is moved until the spec's decisions in section 8 are agreed.

### 3.8 Known bug in the current export (must be fixed)

*Status: fixed in fabbfd8. Kept as the record.*
`scripts/stage1_export.py` rebuilds `outputs/label_extract.json` from the store on every run. When
the store has no VLM rows it writes `[]`. This happened on 9 Nov and was reverted from backup.
Rule: an export never replaces a non-empty output with an empty one. Or the export stops writing
that file until VLM has run.

---

## 4. Stage 2: verification

*Status: superseded by `stage2-spec.md`, which is implemented.*

**Purpose:** decide, by code and not by a model, which extracted facts can be used, and which need
a human. This stage writes flags. It does not change extracted values.

### 4.1 Field classes

| Class | Fields | Rule |
|---|---|---|
| **Safety-critical** | halal status; allergens (contains and may-contain); ingredients; expiry or best-before; storage category | Never "pass" without a current manual check, whatever the agreement between OCR and VLM |
| **Standard** | product name; net weight; SKU; batch; storage instruction text | Can pass on agreement, if OCR confidence is high enough |

Agreement between OCR and VLM is weak evidence, because both read the same photo and their errors
are correlated. It lowers priority but does not clear a safety-critical field.

### 4.2 Checks, applied per photo and field

1. **Agreement.** OCR and VLM value after normalisation (case, spacing, units, date format) are the
   same. Otherwise: `disagree`.
2. **Confidence.** Any OCR word that holds the field's value is below the threshold: `low_conf`.
   Threshold is provisional, see decision D2.
3. **Missing.** A field has no value in either reading: `missing`.
4. **SKU.** The SKU on the label matches the SKU in the filename. Otherwise: `disagree`.
5. **Net weight.** Compared with the catalogue weight in grams. Keep grams and kilograms separate
   (per `CLIENT_BRIEF.md`). Mismatch: `disagree`, with both values in the reason.
6. **Storage category.** Taken only from the storage statement:
   - "cool dry place" or "store in a cool, dry place" → `ambient`
   - "keep frozen" or "-18" → `frozen`
   - "refrigerated" or "0-4°C" → `chilled`
   Product-name words do not count. Two different categories on one label, or none found: `conflict`
   or `missing`, safety-critical.
7. **Expiry.** A date is parsed only if its format is unambiguous. Otherwise `ambiguous` (safety-critical).
   Example: "12/03/2027" could be 12 March or 3 December.
8. **Halal and allergens.** Taken from the label statement only, not from reviews. Reviews can
   suggest a question, never an answer.

### 4.3 Output
One row per photo and field in a `verification` table:

```
verification  file_hash, field, safety_critical, status, reason, ocr_value, vlm_value,
              ocr_conf, rule_version, checked_at
```

Status values: `pass` (standard field, all checks clear), `needs_review`, `conflict`, `missing`,
`ambiguous`, `low_conf`, `disagree`. A safety-critical field is never `pass` in this table.

`rule_version` is a version string for these rules. A rule change re-runs the checks for every
photo, and the old rows stay.

---

## 5. Stage 3: human review

*Status: superseded by `stage3-spec.md`, which is implemented.*

**Purpose:** a person decides what a flagged field says, and the decision is recorded.

### 5.1 Queue
A photo is in the queue if:
- any of its fields in `verification` is not `pass`, or
- any safety-critical field has no current manual check.

The queue is a query. The review UI does not compute flags.

### 5.2 Decisions
- Recorded in `manual_checks`, append-only (existing triggers), keyed by `file_hash`, field,
  value, reviewer and time.
- A decision is current only for the hash it was made on. If the photo changes, its checks stop
  counting and the photo goes back in the queue.
- The UI writes decisions only. It does not write extracted values or flags.

### 5.3 What the human sees
The photo, the OCR lines with low-confidence words highlighted, the VLM value, the flags with
their reasons, and a form for the verified value.

---

## 6. Migration and safety

*Status: draft. Manual-check migration is implemented (`migrate_checks.py`). Store separation is not.*

- Back up `db/product_labels.db` before any schema change. Keep the backup outside git.
- The 40 existing `manual_checks` rows are the only copy of the human work. Migrate them by
  `file_hash`, and verify the count and values after migration.
- The 64 VLM rows that exist only in `outputs/label_extract.json` are a backup in the scratchpad.
  Import them with the existing `--legacy` path, or regenerate them. Decision D3.
- Nothing under `data/` is written. `outputs/` is derived and may be rebuilt.

---

## 7. Tests (to write before the code)

*Status: partly implemented. See the test list in `docs/process/LABEL_RUNBOOK.md`, section 13.*

- Processed check: same hash skipped; changed photo re-run; prompt change re-run.
- Per-step status: VLM failure after OCR success leaves OCR `ok`.
- Budget: a call that would exceed the budget is not made.
- Storage category: the three phrasings, the SM-1014 conflict, and a product-name-only "frozen".
- Expiry: an ambiguous date is flagged.
- Gate: a safety-critical field with no current check is never `pass`.
- Staleness: a changed photo drops its manual checks from the queue.
- Export: an empty VLM set does not replace a non-empty output.
- Golden tests (`tests/test_golden.py`, `tests/golden_cases.json`) test chatbot answers. They belong to the chatbot stage, not stages 1 to 3, and are not part of this spec's done list (updated 11 Nov 2026).

---

## 8. Decisions needed

| # | Question | Decision |
|---|---|---|
| D1 | Migrate the existing tables, or start new tables and copy the data across? | **Migrate.** Create the new tables, copy existing rows by file hash, keep the old tables read-only until the copy is checked (count and values). |
| D2 | OCR low-confidence threshold | **60, provisional.** Check the word confidences for the 64 photos before relying on it. |
| D3 | Import the 64 legacy VLM rows, or regenerate them? | **Import now with `--legacy`** (no API cost; rows marked `legacy`; prompt and model of the old run not recorded). **Regenerate** with the current prompt when D6 runs (about US$0.25). |
| D4 | The 8 gate-affected golden tests | **Update expected text** to "not yet manually verified" for unchecked facts, so the tests check the gate. Record human checks later, which then allows the label values. The 6 golden tests already failing on `main` (T011, T016–T019, T021) need their own decision. |
| D5 | Is the review page stage 3 of this build, or later? | **Stage 3.** Review is a human step, after stages 1 and 2 pass their tests. |
| D6 | Run VLM on all 64 photos? | **Yes.** Re-run approved. Confirm the key is the course endpoint. Every call is logged to `docs/spend/`. |

---

## 9. Done when

- A rerun over the 64 photos adds no rows.
- A changed photo gets fresh extraction, and its old manual checks drop out of the queue.
- Every safety-critical field for every photo is either backed by a current manual check or in the
  review queue.
- The export cannot empty a non-empty output.
- The tests in section 7 pass. Golden tests are for the chatbot stage and are not part of this list.
- Spend is logged, and the total is within the per-member and team limits.

---

## 10. Out of scope

- Retrieval, the chatbot's answers and the `ToolResult` citations.
- Reviews, returns policy, orders, refunds and emails.
- Changing Whale's `outputs/label_checked.json`.
- Any new model or vendor. The course endpoint only.

### 3.10 Settings and photo set (added 11 Nov 2026)

- The photo folders, the file-name pattern (which names are label photos, and the SKU in the name), and the SKU shape are set in `.env` (see `docs/process/LABEL_RUNBOOK.md`, section 9).
- A file is a label photo only when its name matches `LABEL_FILE_PATTERN`. Other files in the folder are skipped.
- The same file name in two folders is refused.
- The photo set is checked by SHA-256 of each file's bytes. The store keys each photo by that hash.
