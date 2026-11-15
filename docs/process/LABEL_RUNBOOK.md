# Runbook: run the label pipeline and the app

For operators. This page covers running things, after setup is complete. Setup (environment, `.env`, MySQL, data files, facts accounts) is in [SETUP.md](SETUP.md). Check its section 10 first.

What each stage is designed to do, the rules, and the open decisions are in `docs/data/etl/` (linked per stage below). This page says how to run and check each stage.

**Conventions**
- Run from the repo root. Commands use `conda run -n shiokmart`, so no activation is needed.
- `--no-capture-output -u` shows live output. Without them, `conda run` holds all output until the command ends and a long run looks frozen.
- **[PAID]** marks a step that calls the API and costs money. Run it only with approval.
- Where Windows PowerShell and macOS/Linux differ, both are given.

---

## 1. Stages at a glance

| Stage | Does | Paid? | Writes | Design |
|---|---|---|---|---|
| 1 | OCR (Tesseract) and VLM (gpt-4o-mini) readings of each label photo | OCR no; **VLM [PAID]** | `ocr_scans`, `ocr_lines`, `vlm_scans`, `vlm_problems`, `manifest` in `db/product_labels.db` | [stage1-spec.md](../data/etl/stage1-spec.md) |
| 2 | Rules compare OCR and VLM readings, per photo and field | No | `verification`; `outputs/stage2/summary.md` | [stage2-spec.md](../data/etl/stage2-spec.md) |
| 3 | Human review in a web page: accept or correct each field | No | `manual_checks` (append only) | [stage3-spec.md](../data/etl/stage3-spec.md) |
| 4 | Facts from the decisions, published to MySQL `verified_facts` | No | `db/stage4_build.db`; MySQL `verified_facts` | [stage4-spec.md](../data/etl/stage4-spec.md) |
| 5 | Chatbot reads the facts at question time (`shiokmart/tools.py`, `shiokmart/verified_facts.py`) | — | Read only | `docs/architecture/data_stores.md` (the vector layer there is planned, not built) |

Order: stage 2 needs stage 1; stage 3 reads stage 2; stage 4 publishes only what stage 3 decided.

```mermaid
flowchart LR
  P[Label photos<br/>LABEL_PHOTO_DIRS] --> S1[Stage 1<br/>OCR, VLM]
  S1 --> DB[(product_labels.db)]
  DB --> S2[Stage 2<br/>rules]
  S2 --> DB
  DB --> S3[Stage 3<br/>review page]
  S3 -->|Save| MC[(manual_checks<br/>append only)]
  MC --> DB
  DB --> S4[Stage 4<br/>facts]
  S4 --> MY[(MySQL<br/>verified_facts)]
```

---

## 2. Before any run

1. Setup is complete ([SETUP.md](SETUP.md), section 10).
2. **Back up the store before any run that writes to it.** A run writes when it is stage 1 `--ocr` or `--vlm`, stage 2, or a save on the review page. Keep the copy in `outputs/` (git-ignored). Once the review page has saved decisions they cannot be regenerated, so the copy is the only way back. There is no documented restore procedure yet.

   bash / macOS / Linux:
   ```bash
   mkdir -p outputs/backups
   cp db/product_labels.db outputs/backups/product_labels_before_<what>.db
   ```

   PowerShell, with a timestamp:
   ```powershell
   mkdir outputs/backups -Force | Out-Null
   Copy-Item db/product_labels.db ("outputs/backups/product_labels_" + (Get-Date -Format "yyyyMMdd-HHmmss") + ".db")
   ```

   Skip the backup on the first build, when `db/product_labels.db` does not exist yet.

---

## 3. First build (once per MySQL instance)

This builds the label store from the 64 photos and publishes the verified facts. If the team's reviewed store is available instead, use [LOAD_STORE.md](LOAD_STORE.md). Do not do both on the same store.

**Step 1: Stage 1 readings.** Dry run first. It shows the pending work and makes no calls and no writes.

```bash
conda run -n shiokmart python scripts/stage1/run.py --dry-run
conda run --no-capture-output -n shiokmart python -u scripts/stage1/run.py --ocr
conda run --no-capture-output -n shiokmart python -u scripts/stage1/run.py --vlm --confirm-spend   # [PAID]
```

Run the VLM command only if the dry run shows pending VLM work. Good result: `VLM made: 64 ok, 0 failed`. The photo `label_SM-1052.jpg` has a known SKU mismatch. That is a real finding in the labels, not a bug.

**Step 2: Stage 2 rules.** Use the date of your run, and record it.

```bash
conda run --no-capture-output -n shiokmart python -u scripts/stage2/verify.py --check-date <date>
```

`rows written: 640` means 64 photos × 10 fields were written. `rows written: 0` means this rule version and check date already ran. Check `outputs/stage2/summary.md`, which lists the review queue.

**Step 3: Stage 3 human review.** A fresh copy has no human decisions, so stage 4 has nothing to publish until you record them here. Start the page (section 6 below), review each photo, and save.

**Step 4: Stage 4 facts and checks.**

```bash
conda run --no-capture-output -n shiokmart python scripts/stage4/distil.py
conda run --no-capture-output -n shiokmart python scripts/stage4/publish.py
conda run --no-capture-output -n shiokmart python scripts/stage4/identity_candidates.py
conda run --no-capture-output -n shiokmart python scripts/stage4/verify_provenance.py
```

- `distil.py` rebuilds `db/stage4_build.db` from scratch.
- `publish.py` writes to MySQL `verified_facts`. It builds new tables and swaps them in, so each run replaces what was published before. It needs the writer account from SETUP.md section 5c.
- `verify_provenance.py` should report `failures: 0`.

Check the published counts:

```bash
docker compose exec -T mysql mysql -uroot -pcapstone -e "SELECT COUNT(*) FROM verified_facts.fact; SELECT COUNT(*) FROM verified_facts.gap;"
```

The team's original store gave 504 facts, 8 gaps and 9 identity candidates. Your counts depend on the decisions you recorded in step 3, so a different count is not automatically a fault. Check the decisions first. The reader account should now return the facts count (SETUP.md section 5d, with `SELECT COUNT(*) FROM fact` in place of `SELECT 1`).

---

## 4. Stage 1 readings (after the first build)

- **Dry run first**, as in the first build. It shows what is pending.
- **OCR** is free and local. **VLM** is [PAID], about US$0.25 for 64 photos. The budget is checked before each call.
- A photo that already has a finished result for its exact content is never called again. `--retry-failed` runs again only the photos whose earlier attempt failed.
- A good VLM run ends with `VLM made: 64 ok, 0 failed` and `loaded into store: ... vlm_ok: 64`.
- Record each paid run in your spend log, `docs/spend/<member>.jsonl` (see SETUP.md section 9).

---

## 5. Stage 2 rules (after the first build)

- Re-run stage 2 whenever stage 1 results change, or after a rule or setting change (section 9).
- The check date is the reference date for expiry. Use the date of the run and record it.
- Zero rows written means the rule version and check date already ran. Bump `RULE_VERSION` in `scripts/stage2/rules.py` for a rule change, or use a new check date.

---

## 6. Stage 3 review page

Start the page, bound to this computer only:

```bash
conda run --no-capture-output -n shiokmart streamlit run scripts/stage3/app.py --server.address 127.0.0.1
```

Start it with `python scripts/run_ui.py review` (port `REVIEW_UI_PORT` in `.env`, default 8502), then open `http://127.0.0.1:8502`, or the address it prints.

- Enter your name in the sidebar. It is required before any save.
- Choose a photo in the left list. Each row is one field: OCR, VLM, AI analysis, then Human. The full rules for the Human column are in [stage3-spec.md](../data/etl/stage3-spec.md), section 5.
- Human cell: type a value to correct the field. An empty cell accepts the AI value only for `pass` and `ai_read` fields. Other empty cells stay open. Tick **Unclear** to record that you cannot tell.
- Check each item against the label photo before accepting it. In particular check halal marks (a "CERTIFIED" fact needs the MUIS wording on the label), SKU mismatches, and expired or ambiguous dates.
- **Save decisions for this photo** writes one row per decision to `manual_checks`. Earlier rows are kept.
- Stop the page with Ctrl+C in its terminal.
- Do not share the address or publish the page. It shows client photos and OCR text.

---

## 7. Stage 4 publish (after the first build)

Run the four commands in section 3, step 4, after any change to the decisions. Check the counts with the query there. A count change is expected after new decisions. A provenance failure is not: stop and check the decisions first.

---

## 8. Start the app

The chatbot app is set up and started in [SETUP.md](SETUP.md), section 10. This runbook covers the label pipeline only.

---

## 9. Changing a rule or a setting

1. Back up the store (section 2).
2. For a rule change, bump `RULE_VERSION` in `scripts/stage2/rules.py`. For a setting change, nothing is bumped, so re-run stage 2 with a new check date, or clear the old rows only with approval.
3. Re-run stage 2 (section 5) and check the counts (section 10).
4. Restart the review page (section 11), and re-run stage 4 if the decisions changed.

Settings that change what stage 2 reads are set in `.env` (see `.env.example`):

| Setting | Default | What it does |
|---|---|---|
| `LABEL_DB` | `db/product_labels.db` | The store file |
| `LABEL_PHOTO_DIRS` | `data/images/product_labels` | Comma-separated photo folders. A file name may appear in one folder only |
| `LABEL_FILE_PATTERN` | `^label_(?P<sku>SMX?-\d{3,4})\.jpg$` | Which file names are label photos, and where the SKU is. Group `sku` is the SKU |
| `SKU_PREFIXES` | `SM,SMX` | SKU prefixes read from the label text |
| `SKU_DIGITS` | `3,4` | Digit count of a SKU |

The store records the rule version, not the settings. A changed setting is therefore invisible to stage 2 until you re-run it.

---

## 10. Checks after a run

- **Photos:** 64 label photos in `data/images/product_labels` (or the folders in `LABEL_PHOTO_DIRS`). Each file's SHA-256 should match the list the team shares. A different hash is a different photo to the store.
- **After stage 2:** 640 rows for the current rule version:
  ```sql
  SELECT rule_version, count(*) FROM verification GROUP BY rule_version
  ```
- **Manual checks:** the count goes up after saves and never goes down.
- **After stage 4:** the facts and gaps counts (section 3, step 4), and `failures: 0` from the provenance check.

---

## 11. Restart after a change

The review page and the app keep the code they started with. After any change, stop the old server and start a new one.

- Stop: Ctrl+C in its terminal. On macOS or Linux, `pkill -f "streamlit run scripts/stage3/app.py"` (review page) or `pkill -f "streamlit run shiokmart/app.py"` (app) also works.
- Start: the commands in sections 6 and 8.

---

## 12. Test images

Synthetic labels (invented brands and products) can be added to a photo folder for testing the pipeline and the review page. Add the folder to `LABEL_PHOTO_DIRS` in `.env`, and use a separate store (`LABEL_DB`) so test decisions never reach the team store. Do not use real client photos for tests, and do not publish them.

---

## 13. Tests

Stage 1 to 3 suite (should print `OK`):

```bash
conda run -n shiokmart python -m unittest scripts.test_config_hash scripts.test_export_guard scripts.test_label_pipeline scripts.test_label_rerun scripts.test_stage1_split scripts.test_store_constraints scripts.test_provenance scripts.test_stage2 scripts.test_stage2_store scripts.test_migrate_checks tests.test_verified_facts scripts.test_stage3 scripts.test_ocr_meta scripts.test_photo_dirs
```

Stage 4, which uses MySQL, so keep the container running:

```bash
conda run -n shiokmart python -m unittest scripts.test_stage4
```

Store loading and checks (used with [LOAD_STORE.md](LOAD_STORE.md)):

```bash
conda run -n shiokmart python -m unittest scripts.test_store_io scripts.test_stage3 scripts.test_stage2
```

**Known on Windows (as of 2026-11-13):** the stage 1 to 3 suite gives 1 failure and 2 errors on Windows. Two are file locks on temporary files in `test_label_pipeline`, and one expects a `/tmp` path in `test_photo_dirs`. They are Windows-specific and do not reflect the data. Fix or mark them before relying on the suite on Windows.

---

## 14. Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| Command looks frozen | `conda run` buffers output | Add `--no-capture-output -u` |
| Stage 2 says `rows written: 0` | Rule version and check date match an earlier run | Bump `RULE_VERSION` in `rules.py`, or use a different `--check-date` |
| Review page shows VLM as `missing` | Stage 2 not re-run since the VLM results were loaded | Back up, re-run stage 2, restart the page |
| Review page lists no photos (shows 0) | Store has no rows at the current rule version | Back up, run stage 2, restart the page |
| Review page shows an old version of a screen | Server predates the change | Restart it (section 11) |
| Store error about duplicate results | The store refuses to change | Resolve the duplicates by hand first |
| `refusing to overwrite` | A file already exists at the target name | Choose a new name. Never overwrite the store you are using |
| Photos listed as missing, or a hash differs | Photo folder or file names differ from the team zip, or the file was re-saved | Get the original from the zip |
| `is in two photo folders` | The same file name is in two folders in `LABEL_PHOTO_DIRS` | Rename one |
| Stage 1 counts differ from 64 | `LABEL_PHOTO_DIRS`, `LABEL_FILE_PATTERN`, or photo hashes | Check the settings and hashes (section 10) |
| Chatbot answers say the facts are not available | Stage 4 not published, or reader account wrong | Re-run stage 4 (section 3, step 4), then SETUP.md sections 5c and 5d |


---

**Related:** [SETUP.md](SETUP.md) (one-time setup) · [LOAD_STORE.md](LOAD_STORE.md) (loading the team's label store) · [docs/data/etl/](../data/etl/README.md) (stage specs) · [docs/INDEX.md](../INDEX.md)
