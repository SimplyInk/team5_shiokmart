# Stage 3: review UI for label readings

Status: Approved 10 Nov 2026 and built (`scripts/stage3/`). Revisiting decisions added after approval.
Companion to `stage1-spec.md` and `stage2-spec.md`.

Stage 3 is where a person decides what each label field says. The AI analysis (stage 2) compares the OCR and VLM readings and flags them. The human column has the final say. Stage 3 never computes flags of its own, and it never writes to `data/`.

---

## 1. Purpose

*Status: implemented (`scripts/stage3/app.py`, `scripts/stage3/decide.py`). Approved 10 Nov 2026.*

Distil the readings for each photo into one reviewed value per field, with a record of who decided and what the label said. The AI analysis is the main value added: it shows where the two readings agree and where they do not.

## 2. Inputs (read only, from the store)

| Column | Source |
|---|---|
| OCR | `ocr_scans` (status, mean and lowest word confidence), `ocr_lines` (lines in photo order) |
| VLM | `vlm_scans` (one value per field, model, config hash), `vlm_problems` |
| AI analysis | `verification` (status, class, reason per photo and field) |
| Human | `manual_checks` (append-only; latest row per photo and field counts) |

Photo: `data/images/product_labels/<filename>`, read only, shown beside the columns.

## 3. Screen

One photo at a time. Layout:

- **Top:** the photo, the filename, SKU, file hash (short), and queue position (`n of N`).
- **Columns, left to right, one row per field:**
  1. **OCR:** the evidence line's words. Words under the threshold (60) are highlighted and show their exact confidence on hover. Under the words: the line's lowest word confidence, its mean, and how many words are under 60.
  2. **VLM:** the model's value for the field. Blank if no VLM row exists yet.
  3. **AI analysis:** the status (chip), the class (safety or standard) and the reason in one line, for example "label says non-halal" or "readings differ". Shows whether OCR and VLM agree.
  4. **Human:** an editable cell. Pre-filled with the suggestion (section 5b) where one exists; otherwise blank.
  5. **Confirm:** a tick that records the suggestion in the Human cell. Shown only where a suggestion exists and the field is not halal or best before.
  6. **Unclear:** a tick that records the field as unclear.
- **Fields (10):** halal, allergens_contains, allergens_may_contain, ingredients, best_before, storage, product_name, net_weight, batch, sku.
- **Navigation:** previous and next photo; a filter for "only photos with an unresolved field" (default on).

No accept-all button. Each field is decided on its own.

## 4. Queue

- A photo is in the queue when at least one of its fields is not `pass` and has no current human decision.
- Order: by filename (changed 10 Nov 2026 so a photo is easy to find). Severity still decides which fields are open and what the Open filter shows, but not the list order.
- A photo leaves the queue when every field is either `pass`, or has a current human decision.
- The queue is a query over `verification` and `manual_checks`. Stage 3 computes no flags of its own.

## 5b. Pre-fill and Confirm (added 11 Nov 2026)

- A field is pre-filled only when all of these hold: stage 2 marks the readings as agreeing (`clean`); the lowest word confidence of the value's line is **80 or more** (provisional); the field is not halal or best before; and the field is not `pass` (a passed field needs nothing).
- The pre-filled value is the VLM value with a leading label word removed (for example `BEST BEFORE:`, `Contains:`, `Storage:`). The label words are listed per field in the code. A label word is removed only at the start of the value, and the longest label is tried first, so `May contain:` is never read as `Contains:`.
- Agreement is decided by stage 2. Stage 3 does not do fuzzy matching. A near match that isn't exact is a conflict, not a suggestion.
- Pre-fill never changes the stored status. A pre-filled value is recorded only when the reviewer types it, ticks Confirm, or saves an untouched standard field.
- Pre-filled values are shown with the hint "pre-filled from the readings: keep, edit, or tick Confirm".

## 5. Human column rules

Human has the veto. Each cell does one of four things:

| Human cell | AI status of the field | Recorded as |
|---|---|---|
| Typed value | any | `corrected` if it differs from the AI value, `confirmed` if it matches; value stored |
| Typed value equal to the suggestion | safety field | Nothing recorded unless **Confirm** is ticked. Then `confirmed`, source `human_confirmed_suggestion` |
| Typed value equal to the suggestion | standard field | `confirmed`, source `human_confirmed_suggestion` |
| Empty | standard field, `pass` or `ai_read` | `confirmed`, with the AI value stored; source `ai_accepted` |
| Empty | standard field, `unchecked` where OCR and VLM agreed | `confirmed`, with the AI value stored; source `ai_accepted` |
| Empty | any safety field, with no tick | **Unresolved.** Nothing is recorded. Safety fields are never accepted by an empty cell (changed 11 Nov 2026). |
| Empty, **Confirm** ticked, a suggestion exists | any field except halal and best before | `confirmed`, with the suggestion stored; source `human_confirmed_suggestion` |
| Empty | `conflict`, `ambiguous`, `missing`, `expired`, `low_conf`, or any other status without a suggestion | **Unresolved.** Nothing is recorded. The photo stays in the queue. |
| "Unclear" marked | any | `unclear`; no value |

Notes:
- Halal is typed only (or marked unclear). An empty halal cell is never accepted, even when the status is `ai_read`, and it gets no Confirm tick. The chatbot does not answer "halal" from an `ai_read` mark until a person types the confirmed value. (Changed 11 Nov 2026 to match the handoff; it was accepted by an empty cell before.)
- A human value on any field is final for that photo until the photo changes (section 7).
- **Revisiting (approved 10 Nov 2026):** a decision can be revised. Each save adds a new row, and the latest row is the current decision. Earlier rows stay. The page lets you open decided photos again ("Show: Decided"), shows the last decision (reviewer, time, value), and pre-fills the Human cell with it. An empty cell on a decided field keeps the last decision. Typing the same value as the last decision records nothing.
- The AI value stored with an accepted field is the value shown in the AI analysis column at decision time, not the current one.

## 5a. Batch and expiry (added 10 Nov 2026)

- A label photo shows one batch. The decisions for `best_before` and the other label fields are for the batch on that photo. So the photo's `batch` field must be decided too.
- `manual_checks` does not store the batch again. Stage 4 takes it from the photo's batch decision.
- A new batch of an existing SKU needs its own photo before its label facts exist. The old photo does not cover it.
- Proposed: when the batch is unclear, the person marks `batch` unclear, and the other fields on that photo stay open until the batch is known. This needs team sign-off.

## 6. Storage

Decisions are written to `manual_checks`, which is append-only. One row per photo and field decision.

Schema change (needs a migration with a backup first, see section 9):

| Column | Change |
|---|---|
| `field` | Widen the allowed values to all 10 fields (the current comment says `halal | expiry | ingredients`; no CHECK is in place). |
| `verdict` | Keep `confirmed`, `corrected`, `unclear`. |
| `corrected_value` | Holds the human value. For `ai_accepted` rows, holds the accepted AI value. |
| `source` | New, nullable. `human_typed`, `ai_accepted`, or `human_confirmed_suggestion` (a Confirm tick, or an untouched pre-filled standard field). Existing rows stay NULL. |
| `reviewer`, `decided_at` | As now. |
| `note` | Optional free text. |

Latest row per photo and field is the current decision. Earlier rows are kept.

Stage 3 does not update or delete rows.

## 7. Photo changes

- A decision counts only when its `file_hash` equals the current hash of the photo.
- A changed photo returns to the queue, with all its earlier decisions marked stale on screen. Old rows are kept.

## 8. Rule-version changes

- When `RULE_VERSION` changes, the AI analysis is re-run and `verification` gets new rows.
- A photo returns to the queue only if one of its fields has a new AI status that differs from the status recorded when it was last decided. Other photos stay as they are.
- Decisions are not overwritten.

## 9. Reviewer, backup and safety

- **Reviewer:** typed once per session, stored in the browser session only, and written with each decision. Required before the first save.
- **Backup:** `db/product_labels.db` is copied to a backup folder outside git before the migration and before the first real review session.
- **Bind:** the page listens on 127.0.0.1 only.
- **No publishing:** the page is not published as an artifact or shared, because it shows client photos and OCR text.
- **PII:** customer data is not on this screen. Client text stays on screen only; it is never logged or printed to the console.
- **Writes:** only `manual_checks` (plus the migration). Nothing under `data/` or `outputs/` is changed by the page.

## 10. Tests (write before the code)

*Status: implemented (`scripts/test_stage3.py`).*

- Human cell rules, one test per row of the table in section 5.
- Pre-fill and Confirm (section 5b): threshold 80; halal and best before never pre-filled; label words stripped; `May contain` not read as `Contains`; an untouched safety pre-fill records nothing; a Confirm tick records `human_confirmed_suggestion`; an empty halal cell is never accepted; passed fields are not pre-filled.
- Empty cell on `conflict` stays in the queue; empty cell on `pass` or `ai_read` is recorded as `ai_accepted` with the AI value.
- A corrected value is recorded as `corrected` and differs from the AI value; a matching typed value is `confirmed`.
- Latest row per photo and field is the current decision; no update or delete is possible.
- Queue: a photo with an unresolved safety field is in the queue; a photo with all fields decided is out; sort order as in section 4.
- Photo hash change: old decisions stop counting, photo returns to the queue.
- Rule-version change: only photos with a changed AI status return.
- Migration: existing 40 rows are unchanged; new column is NULL on them; the append-only triggers still fire.
- The page binds to 127.0.0.1.

## 11. Done when

*Status: partly met. A live review of all 64 photos is pending.*

- All 64 photos can be opened and decided one at a time.
- No safety field is recorded as passed unless a person decided it (typed, or accepted through an `ai_read` or `pass` status).
- The 7 expired photos and the SM-1014 conflict stay in the queue until a person decides them.
- All tests in section 10 pass; the existing stage 1 and 2 suite still passes (158 tests).

## 12. Open items

*Status: open.*

- Confirm the status names used in `scripts/stage2/rules.py`. The code uses `clean` for allergen fields where this spec says `pass`. Map or rename before building the queue.
- The `verification` table is created the first time the new code opens the store. The live store does not have it yet.
- Team sign-off on the 10 fields and on the `ai_accepted` rule.
