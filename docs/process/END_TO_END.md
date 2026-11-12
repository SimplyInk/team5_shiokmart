# End-to-end run: label photos to the facts database

This guide runs stages 1 to 4 on a fresh copy of the repo: label photo readings, rules, human review, and the published facts in MySQL. Stage 5 (the chatbot reading the facts) is not built yet, so there is nothing to run for it.

Read [SETUP.md](SETUP.md) sections 1 to 5 first. They cover Docker, the Python environment, `.env`, and the MySQL sample data and read-only account. Come back here once MySQL is running and `SELECT COUNT(*) FROM shiokmart.orders;` returns 10931.

Commands run from the project root.

## Before you start

- **Client data:** copy these from the team zip by hand. Never commit them, never edit them.
  - `data/sql/shiokmart_commerce.sql`
  - `data/images/product_labels/` (64 label photos)
  - `data/tabular/` and `data/docs/`
- **Team API key:** handed out in person. It goes in `.env`, never in chat or commits.
- **Stage 1 VLM costs money** (about US$0.25 for 64 photos). Run it only when the dry run shows pending work.

## Step 1: `.env` for the facts database

In `.env`, set:

- `FACTS_MYSQL_USER=verified_facts_writer`
- `FACTS_MYSQL_PASSWORD` = the password you choose for step 2
- `FACTS_MYSQL_DATABASE=verified_facts`

These are already in `.env.example`; you only need to fill in the password. `MYSQL_USER` and `MYSQL_PASSWORD` stay as the read-only app account from SETUP.md section 5b.

Check that `.env` is not tracked by git:

```powershell
git check-ignore -v .env
```

## Step 2: Create the facts database and writer account

Nothing in the repo creates these, so do it by hand once per MySQL instance. Replace `YOUR_PASSWORD` with the value you put in `FACTS_MYSQL_PASSWORD`:

```powershell
docker compose exec -T mysql mysql -uroot -pcapstone -e "CREATE DATABASE IF NOT EXISTS verified_facts; CREATE USER IF NOT EXISTS 'verified_facts_writer'@'%' IDENTIFIED BY 'YOUR_PASSWORD'; GRANT ALL PRIVILEGES ON verified_facts.* TO 'verified_facts_writer'@'%';"
```

The password stays in your shell history. Clear it if that matters to you.

Check that the account exists:

```powershell
docker compose exec -T mysql mysql -uroot -pcapstone -N -e "SELECT user, host FROM mysql.user WHERE user='verified_facts_writer';"
```

## Step 3: Back up the store

Make a backup before any run that writes to `db\product_labels.db`, and before every stage 3 save once reviews exist. Saved decisions cannot be regenerated, so the backup is the only copy.

```powershell
mkdir outputs\backups -Force | Out-Null
Copy-Item db\product_labels.db ("outputs\backups\product_labels_" + (Get-Date -Format "yyyyMMdd-HHmmss") + ".db")
```

There is no documented restore procedure yet. Using a backup needs development work first.

## Step 4: Stage 1 (readings into the store)

Stage 1 creates `db\product_labels.db` on its first run.

```powershell
conda run -n shiokmart python scripts\stage1\run.py --dry-run
conda run --no-capture-output -n shiokmart python -u scripts\stage1\run.py --ocr
conda run --no-capture-output -n shiokmart python -u scripts\stage1\run.py --vlm --confirm-spend
```

Run the last command only if the dry run shows pending VLM work.

Good result: `VLM made: 64 ok, 0 failed`. The photo `label_SM-1052.jpg` has a known SKU mismatch. That is a real finding in the labels, not a bug.

## Step 5: Stage 2 (rules, no API)

```powershell
conda run --no-capture-output -n shiokmart python -u scripts\stage2\verify.py --check-date 2026-11-12
```

Use the date of your run. `rows written: 640` means 64 photos × 10 fields were written. `rows written: 0` means this rule version and date already ran.

Check `outputs\stage2\summary.md`. It lists the review queue.

## Step 6: Stage 3 (human review)

A fresh copy has no human decisions. Stage 4 makes facts only from decisions recorded here.

```powershell
conda run --no-capture-output -n shiokmart streamlit run scripts\stage3\app.py --server.address 127.0.0.1
```

Open `http://127.0.0.1:8501`, and enter your name in the sidebar before saving. Do not share the address; it shows client photos.

Accepting a suggestion makes it a fact in stage 4, with you as the source. Check each item against the label photo before accepting it. In particular, check halal marks (a "CERTIFIED" fact needs the MUIS wording on the label), SKU mismatches, and expired or ambiguous dates.

## Step 7: Stage 4 (facts, publish, checks)

```powershell
conda run --no-capture-output -n shiokmart python scripts\stage4\distil.py
conda run --no-capture-output -n shiokmart python scripts\stage4\publish.py
conda run --no-capture-output -n shiokmart python scripts\stage4\identity_candidates.py
conda run --no-capture-output -n shiokmart python scripts\stage4\verify_provenance.py
```

- `distil.py` rebuilds `db\stage4_build.db` from scratch.
- `publish.py` writes to MySQL `verified_facts`. It builds new tables and swaps them in, so each run replaces what was published before. It needs step 2.
- `identity_candidates.py` and `verify_provenance.py` check the result. `verify_provenance.py` should report `failures: 0`.

The reference counts from the team's original store were 504 facts, 8 gaps and 9 identity candidates. Your counts depend on the decisions you recorded in step 6, so a different count is not automatically a fault. Check the decisions first.

Check the published counts:

```powershell
docker compose exec -T mysql mysql -uroot -pcapstone -e "SELECT COUNT(*) FROM verified_facts.fact; SELECT COUNT(*) FROM verified_facts.gap;"
```

## Step 8: Tests

```powershell
conda run --no-capture-output -n shiokmart python -m unittest scripts.test_stage4 scripts.test_stage3 scripts.test_stage2
```

`test_stage4` uses MySQL, so keep the container running.

## Stage 5

Not built. There is no script to run. The design is in `docs/architecture/data_stores.md`.

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| `conda` not recognised | Miniconda not on PATH | Use the Anaconda Prompt, or add `%USERPROFILE%\miniconda3\Scripts` to your user PATH and open a new window |
| `conda env create` fails in the pip step | Windows security blocks a DLL in the environment | Note the error and the event log, then ask the team. Do not turn off Windows security features to get past it |
| `Access denied` for `verified_facts_writer` | Step 2 not run, or the password differs from `.env` | Re-run step 2 with the same password |
| `Access denied` for `shiokmart_reader` | SETUP.md section 5b not run | Run 5b again |
| `docker compose ps` shows nothing | Container not started | Start Docker Desktop, then `docker compose up -d mysql` |
| OCR can't find tesseract | `TESSERACT_CMD` set wrongly | Leave it blank inside the environment |
