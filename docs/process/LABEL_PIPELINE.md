# Label pipeline: running stages 1, 2 and 3 by hand

How a person runs the product-label pipeline one stage at a time, and what each stage writes.
Read `docs/process/SETUP.md` first for the environment, `.env` and Docker. Every command runs from the
repository root with the `shiokmart` conda environment.

Client data (`data/`) is never edited and never committed. Derived files go to `outputs/` (git-ignored).
The live store is `db/product_labels.db` (git-ignored).

## Overview

| Stage | What it does | Calls a paid API? | Writes |
|---|---|---|---|
| 1 | Reads each label photo with OCR (Tesseract) and a vision model (gpt-4o-mini, VLM); loads results into the store | OCR no; **VLM yes** | `ocr_scans`, `ocr_lines`, `vlm_scans`, `vlm_problems`, `manifest`; `outputs/` exports |
| 2 | Compares OCR and VLM readings with fixed rules and writes the AI analysis per field | No | `verification`; `outputs/stage2/summary.md` |
| 3 | Human review in a web page: accept or correct each field | No | `manual_checks` (append-only) |

Stage order matters: stage 2 needs stage 1 results, and stage 3 reads stage 2.

## Before any stage

1. Environment is active: `conda activate shiokmart`, or prefix commands with `conda run -n shiokmart`.
2. `data/images/product_labels/` holds the 64 label photos (copied by hand from the team zip).
3. `.env` holds the team key (see SETUP.md). Never commit it or paste it into output.
4. Back up the live store before any run that writes to it:
   ```
   cp db/product_labels.db .ai/archive/stage3/product_labels.$(date +%Y%m%d-%H%M).db
   ```

**Output buffering:** `conda run` holds all output until the command ends, so a long run looks frozen.
Use one of these for live progress:
```
conda run --no-capture-output -n shiokmart python -u scripts/stage1/run.py --vlm --confirm-spend
```
or activate the environment and run `python -u ...` directly.

## Stage 1: OCR and VLM readings into the store

Check first (no calls, no writes):
```
conda run -n shiokmart python scripts/stage1/run.py --dry-run
```

OCR (free, local Tesseract):
```
conda run --no-capture-output -n shiokmart python -u scripts/stage1/run.py --ocr
```

VLM (paid, about US$0.25 for 64 photos; the budget is checked before each call):
```
conda run --no-capture-output -n shiokmart python -u scripts/stage1/run.py --vlm --confirm-spend
```

Each command loads finished results into the store and exports them to `outputs/`.
A photo that already has a finished result for its exact content is never called again.
Add `--retry-failed` to run again only the photos whose earlier attempt failed.

Expected end of a good VLM run: `VLM made: 64 ok, 0 failed` and `loaded into store: ... vlm_ok: 64`.
Check the spend log in `docs/spend/<member>.jsonl` afterwards.

Known finding: `label_SM-1052.jpg` reports `sku does not match file name`. This is a real label
conflict, not a bug.

## Stage 2: AI analysis (rules, no API)

Rules are in `scripts/stage2/rules.py`. Bump `RULE_VERSION` there on every rule change, or the
rerun adds nothing: the table is unique per photo, field, check date and rule version.

```
conda run --no-capture-output -n shiokmart python -u scripts/stage2/verify.py --check-date 2026-11-10
```

- `--check-date` is the reference date for expiry. Use the date of the run, and record it.
- The run writes one row per photo and field to `verification`, then writes
  `outputs/stage2/summary.md` with counts, the review queue and the comparison with manual checks.
- It prints `rows written: N`. Zero means the rule version and check date were already run.

Check the summary:
```
less outputs/stage2/summary.md
```

## Stage 3: human review page

Start the page, bound to this computer only:
```
conda run --no-capture-output -n shiokmart streamlit run scripts/stage3/app.py --server.address 127.0.0.1
```
Open the address it prints (usually `http://127.0.0.1:8501`).

- Enter your name in the sidebar. It is required before any save.
- Choose a photo in the left list. Each row is one field: OCR, VLM, AI analysis, then Human.
- Human cell: type a value to correct the field. An empty cell accepts the AI value only for `pass`
  and `ai_read` fields. Other empty cells stay open. Tick **Unclear** to record that you cannot tell.
- **Save decisions for this photo** writes one row per decision to `manual_checks`. Earlier rows are kept.
- Stop the page with Ctrl+C in the terminal.

Do not publish this page or share its address. It shows client photos and OCR text.

## Manual checks: export and import

Export every manual check to a file outside git (keep the file, it cannot be regenerated):
```
conda run -n shiokmart python scripts/stage1/migrate_checks.py export --db db/product_labels.db --out .ai/archive/manual_checks.json
```

Import a file into a store (for example, a fresh copy):
```
conda run -n shiokmart python scripts/stage1/migrate_checks.py import --src .ai/archive/manual_checks.json --db <store path>
```

## Settings (`.env`)

Set these in `.env` (copy the lines from `.env.example`). Each default is the team setup.

| Setting | Default | What it does |
|---|---|---|
| `LABEL_DB` | `db/product_labels.db` | The store file |
| `LABEL_PHOTO_DIRS` | `data/images/product_labels` | Comma-separated photo folders. Add a folder of test labels here. A file name may appear in one folder only |
| `LABEL_FILE_PATTERN` | `^label_(?P<sku>SMX?-\d{3,4})\.jpg$` | Which file names are label photos, and where the SKU is. Group `sku` is the SKU |
| `SKU_PREFIXES` | `SM,SMX` | SKU prefixes read from the label text |
| `SKU_DIGITS` | `3,4` | Digit count of a SKU |

Changing a setting changes what stage 2 finds. The store records the rule version, not the settings, so re-run
stage 2 by hand after any change (see "Changing a rule or setting").

## Back up before any run that writes

Every run that writes to the store (stage 1 `--ocr` or `--vlm`, stage 2, and saves on the review page) changes
`db/product_labels.db`. Copy it first:
```
cp db/product_labels.db .ai/archive/stage3/product_labels_before_<what>.db
```
Keep the copy outside git. Manual checks cannot be regenerated, so the copy is the only way back.

## Check a run

- **Photos:** 64 label photos in `data/images/product_labels` (or the folders in `LABEL_PHOTO_DIRS`).
- **Same files as the team:** compare each file's SHA-256 with the list the team shares. A different hash is a
  different photo to the store.
- **After stage 2:** 640 rows for the current rule version. Check with:
  `SELECT rule_version, count(*) FROM verification GROUP BY rule_version`
- **Manual checks:** the count goes up after saves and never goes down.

## Changing a rule or setting

1. Back up the store (above).
2. For a rule change, bump `RULE_VERSION` in `scripts/stage2/rules.py`. For a setting change, nothing is bumped,
   so re-run with a new check date or after clearing the old rows only with approval.
3. Run stage 2 `verify.py --check-date 2026-11-10` and check the counts above.
4. Restart the review page (below).

## Restart the review page

The page keeps the code it started with. After any change, stop the old server and start a new one:
```
pkill -f "streamlit run scripts/stage3/app.py"
conda run --no-capture-output -n shiokmart streamlit run scripts/stage3/app.py --server.address 127.0.0.1
```

## Test images

Synthetic labels (invented brands and products) can be added to the photo folders for testing the pipeline and
the review page. Add the folder to `LABEL_PHOTO_DIRS` in `.env`. Use a separate store (`LABEL_DB`) so test
decisions never reach the team store. Do not use real client photos for tests, and do not publish them.

## Tests

Stage 1, 2 and 3 suite (should print `OK`, 234 tests at this writing):
```
conda run -n shiokmart python -m unittest scripts.test_config_hash scripts.test_export_guard scripts.test_label_pipeline scripts.test_label_rerun scripts.test_stage1_split scripts.test_store_constraints scripts.test_review_support scripts.test_provenance scripts.test_stage2 scripts.test_stage2_store scripts.test_migrate_checks tests.test_manual_checks scripts.test_stage3 scripts.test_ocr_meta scripts.test_photo_dirs
```

## How the stages fit together

```mermaid
flowchart LR
  P[Label photos<br/>LABEL_PHOTO_DIRS] --> S1[Stage 1<br/>OCR, VLM]
  S1 --> DB[(product_labels.db)]
  DB --> S2[Stage 2<br/>rules, word checks]
  S2 --> DB
  DB --> S3[Stage 3<br/>review page]
  S3 -->|Save| MC[(manual_checks<br/>append only)]
  MC --> DB
```

## Order to run everything from a fresh store

1. Back up the store (above).
2. Stage 1 `--ocr`.
3. Stage 1 `--vlm --confirm-spend` (paid; only with approval).
4. Stage 2 `verify.py --check-date <date>`.
5. Stage 3 page: review, save, and check the summary again.

## Troubleshooting

- **Command looks frozen:** `conda run` buffers output. Use `--no-capture-output -u` (above).
- **Stage 2 says `rows written: 0`:** rule version and check date are the same as an earlier run. Bump
  `RULE_VERSION` in `rules.py`, or use a different `--check-date`.
- **Review page shows VLM as `missing`:** stage 2 has not been rerun since the VLM results were loaded.
- **Store error about duplicate results:** the store refuses to change. Resolve the duplicates by hand first.
- **Review page lists no photos (shows 0):** the store has no rows at the current rule version. Run stage 2
  (after a backup), then restart the page.
- **Review page shows an old version of a screen:** the server predates the change. Restart it.
- **"is in two photo folders":** the same file name is in two folders in `LABEL_PHOTO_DIRS`. Rename one.
- **Stage 1 counts differ from 64:** check `LABEL_PHOTO_DIRS`, `LABEL_FILE_PATTERN`, and the photo hashes.
