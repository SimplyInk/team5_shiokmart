# Stage 3: review UI for label readings

Status: Built (`scripts/stage3/`). Decided by Shanli, 10 and 11 Nov 2026. Team sign-off is pending (section 12).
Companion to `stage1-spec.md` and `stage2-spec.md`.

Stage 3 is where a person decides what each label field says. The AI analysis (stage 2) compares the OCR and VLM readings and flags them. The human column has the final say. Stage 3 never computes flags of its own, and it never writes to `data/`.

---

## 1. Purpose

*Status: implemented (`scripts/stage3/app.py`, `scripts/stage3/decide.py`). Decided by Shanli 10 Nov 2026; team sign-off pending.*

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
- **Columns, left to right, one row per field** (updated 11 Nov 2026: five columns, no checkboxes):
  1. **Field:** the field name, its class (safety or standard) and its state (open, decided or passed).
  2. **OCR:** the evidence line's words, and for ingredients the lines under the header. Words under 60 are highlighted and show their exact confidence on hover. Under the words: the lowest word confidence, the mean, the words under 60 and the words from 60 to 79, each with its confidence.
  3. **VLM:** the model's value for the field. Blank if no VLM row exists yet.
  4. **AI analysis:** one plain status word (for example "Agrees, needs check", "Conflict", "Machine read", "Low confidence", "Passed"), then the state, then the reason in small text. The last saved decision is shown here too.
  5. **Human (empty = unclear):** an editable cell, pre-filled with the best value (section 5b). Under it, up to three earlier decisions (section 5c).
- **Photo header:** the filename, the SKU, and the full SHA-256 of the file's bytes, labelled as such.
- **Needs review (added 11 Nov 2026):** a field that is open and has a status needing a person (`conflict`, `ambiguous`, `expired`, `low_conf`, `missing`, `ai_read`), or whose readings differ, has an amber bar, a tint and a "Needs review" tag. In the VLM column, each word that the OCR line does not contain is highlighted, so the difference is visible without reading both cells.
- **Fields (10), in label order** (from the SM-1004 photo, 11 Nov 2026): product_name, net_weight, ingredients, allergens_contains, allergens_may_contain, halal, best_before, batch, sku, storage. Other labels may print them in a different order; the page follows this order.
- **Navigation:** a Show filter (Open fields, Decided, All photos) and previous and next buttons. Save moves on as described in section 5d.

Save commits the whole photo at once. There is no accept-all button and no per-field tick.

## 4. Queue

- A photo is in the queue when at least one of its fields is not `pass` and has no current human decision. An `unclear` decision does not count as a decision, so the photo stays in the queue (added 11 Nov 2026).
- Order: by filename (changed 10 Nov 2026 so a photo is easy to find). Severity still decides which fields are open and what the Open filter shows, but not the list order.
- A photo leaves the queue when every field is either `pass`, or has a current decision that is not `unclear`.
- The queue is a query over `verification` and `manual_checks`. Stage 3 computes no flags of its own.

## 5b. Pre-fill (updated 11 Nov 2026)

- **Every field is pre-filled, best effort:** the VLM's wording with a leading label word removed (for example `BEST BEFORE:`, `Contains:`, `Storage:`). Halal and best before are included. Passed fields show their value too.
- **Halal with no mark read:** when neither OCR nor the model reads a halal mark, the cell is pre-filled `No halal certification on label`, with a note to check the photo for a MUIS mark. It is never exact.
- Label words are removed only at the start of the value, longest first, and matching ignores case and any run of spaces, line breaks, hyphens, dots or underscores. `May contain:` is never read as `Contains:`. `batch no.` and `batch number` are batch labels.
- **Exact** means stage 2 found the readings in agreement, every word of the value is on the OCR evidence line, and the lowest word confidence is 80 or more (provisional).
- **Label words are not differences.** Words that name the field are removed from both readings before comparing. Spacing is ignored for single values (`350 g` and `350g` agree).
- **Lists** (ingredients, allergens) keep the bigger set. An item only the OCR line has is added to the pre-fill and listed as a difference, so `egg` is never dropped. A near-spelling of a model item (`sesarne` for `sesame`) is listed as a misread and is never added to the pre-fill.
- **Single values** keep the model's wording. Only a model word missing from the OCR line is a difference.
- The differences are listed beside the cell as "readings differ on: …".
- An intersection is not used, because it would drop a word one reading has (for example `egg`).

## 5. Human column rules (updated 11 Nov 2026)

There is one Human cell per field and no checkboxes. **Save commits the whole photo at once.** Each cell is read as it is on screen.

| Human cell on Save | Field state | Recorded as |
|---|---|---|
| A value equal to the pre-fill | open | `confirmed`, source `human_confirmed_suggestion`, value stored |
| Any other value | open or decided | `confirmed` if it matches the AI value, else `corrected`; source `human_typed` |
| Empty | open | `unclear`. The field stays open and the photo stays in the queue |
| Empty | decided (the cell shows the last saved value, then is cleared) | `unclear`, a new row |
| Empty | passed (`pass`) | nothing |
| A value equal to the latest decision | decided | nothing (no new row) |
| A value equal to the latest decision, or still unclear and empty | any | nothing |

Notes:
- A passed field is recorded only when it is edited to a different value.
- A value can't be both a value and unclear. Unclear is an empty cell.
- Halal and best before are typed or pre-filled like every other field. An untouched pre-fill is recorded on Save, because Save is the decision. The reviewer must look at the photo before saving, and the page shows "readings differ on" where they differ.
- The AI value stored with a decision is the value shown in the AI analysis column at decision time, not the current one.
- Each save adds a new row. The latest row is the current decision, and earlier rows stay (see 5c).

## 5c. Earlier decisions (added 11 Nov 2026)

- Under each Human cell, the page shows up to three earlier decisions for that field, newest first: the value (or "unclear"), the reviewer, and the time.
- The history comes from `manual_checks`, which is append-only.

## 5d. After a save (added 11 Nov 2026)

- A green line says how many decisions were saved for the photo, with the time and reviewer. The line stays on screen while the page moves on. A save that changed nothing says so.
- If the photo still has an open field (an unclear one, for example), the page stays on it.
- If the photo has no open fields left, the page moves to the next open photo in the list. If none is left, the page is blank with "All photos in this list are reviewed".
- A new Show filter starts from the top of its list.
- "Open fields" lists every photo with at least one open field, including partly decided photos. "Decided" lists only photos with every field decided or passed.

## 5e. One save, step by step

```mermaid
sequenceDiagram
  actor R as Reviewer
  participant P as Review page
  participant D as decide.py
  participant DB as product_labels.db
  R->>P: Enter name in sidebar, choose a photo
  P->>DB: Read verification (current rule version) and latest manual checks
  P-->>R: Show OCR, VLM, AI analysis, Human (pre-filled)
  R->>P: Keep, edit or clear each Human cell; press Save
  P->>D: save_photo(view, reviewer, cells)
  D->>D: Refuse if the photo changed on disk
  loop each field
    D->>D: Skip passed fields, decided fields with the same value, and still-unclear empty cells
    D->>DB: Append manual_checks row (never update or delete)
  end
  D-->>P: Row ids
  P-->>R: Green line: saved N decisions; move to next open photo
```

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
| `source` | New, nullable. `human_typed` (a value typed or edited), `ai_accepted` (older rows only), or `human_confirmed_suggestion` (an untouched pre-fill saved on Save). Existing rows stay NULL. |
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
- Pre-fill (section 5b) and the Human rules (section 5): best-effort pre-fill for every field; exact threshold 80; label words stripped; `May contain` not read as `Contains`; an empty cell is unclear; Save commits the photo; passed fields record nothing unless edited; the halal no-mark wording is never exact; a misread list item is never added to the pre-fill.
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

- **Resolved (11 Nov 2026): `clean` vs `pass`.** Stage 2 gives a reading `clean` when the readings agree. That is a flag (`verification.clean`), not a status. The stored status is then `unchecked` for a safety field (a person still decides it) and `pass` for a standard field. The spec's "pass" for an allergen means the reading agrees, not that a person has passed it.
- The `verification` table exists in the live store (rule versions `2026-11-10.3` to `2026-11-11.6`).
- Team sign-off on the 10 fields and on the rules in section 5 is **not yet given**. The rules were decided by Shanli alone (11 Nov 2026) and need the team's review before they are treated as approved.
- Single store: stage 3 writes to the same store as stages 1 and 2 (`db/product_labels.db`). The separate stage 3 database is dropped.
