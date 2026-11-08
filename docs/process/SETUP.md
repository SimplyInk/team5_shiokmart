# Developer setup

One guide for people and AI agents (Claude, Copilot, others). Follow it in order. Every command runs from the repo root.

**Time:** about 15 minutes the first time, about 5 minutes after that.

**Rules for everyone, including agents**
- Use the `shiokmart` conda environment for every command. Never use the system Python.
- `conda-env.yml` is the only list of dependencies. Do not `pip install` or `conda install` by hand inside `shiokmart`.
- Your `.env`, `data/` and your code are never changed by these steps. `.env` and `data/` are git-ignored; never commit them.
- Paid calls are marked **[PAID]**. Only run them when a person asks, and check the budget first (section 9).

---

## 1. Prerequisites

- Git
- Miniconda (or Anaconda), once per machine: https://www.anaconda.com/docs/getting-started/miniconda/install
- Docker Desktop (runs MySQL for you; the only supported database setup)
- The team API key from the briefing (only for the API check and the app) to be put into your local copy of `.env`

---

## 2. Clone and create the environment

```bash
git clone https://github.com/fde-sctp-aieng-PT-Cohort1/team5_shiokmart.git
cd team5_shiokmart
conda env create -f conda-env.yml     # once per machine; takes several minutes
conda activate shiokmart
```

Check that the right interpreter is active. The printed path must contain `shiokmart`:

```bash
python -c "import sys; print(sys.executable)"
```

Any terminal works, as long as `conda activate` is recognised. If it is not, run `conda init` once for your shell (for example `conda init bash`, `conda init zsh` or `conda init powershell`), then open a new terminal.

**For agents:** run commands without activating, using `conda run -n shiokmart <command>`, so the interpreter is always the same one.

---

## 3. Configure `.env`

```bash
python -c "import shutil, os; shutil.copyfile('.env.example', '.env') if not os.path.exists('.env') else print('.env already exists; not overwritten')"
```

This works the same on every OS. It never overwrites an existing `.env`, which holds your key and your settings. If it prints that the file exists, edit `.env` by hand instead.

Edit `.env` and set:

| Setting | What to put |
|---|---|
| `OPENAI_API_KEY` | The team key, as plain text (see Troubleshooting) |
| `API_BUDGET_USD` | Your share of the team budget. Default `4.00`. Maximum `8.00`. Changing it needs team agreement. |
| `SPEND_MEMBER` | Optional. Your name for spend records, for example your GitHub handle. Defaults to your git name. |
| `MYSQL_PORT` | `3307`. Docker publishes MySQL on this host port. |
| `MYSQL_USER` / `MYSQL_PASSWORD` | `shiokmart_reader` / `shiokmart_reader_password`. These are the read-only app account from section 5b. Do not use root here. |

Never paste the key into chat, commits or screenshots.

---

## 4. Start MySQL

Start Docker first (Docker Desktop on Windows and macOS), then from the repo root:

```bash
docker compose up -d            # MySQL 8, host port 3307, root password "capstone"
docker compose ps               # wait until the mysql service shows "healthy" or "running"
```

Check that nothing else is using port 3306, which a local MySQL would use. This works on every OS:

```bash
python -c "import socket; s=socket.socket(); print('3306 busy: a local MySQL may be answering' if s.connect_ex(('127.0.0.1', 3306)) == 0 else '3306 free')"
```

Do not install MySQL on your machine. A local MySQL on port 3306 can answer the app instead of Docker, and then errors are hard to trace. If `docker compose ps` shows nothing, see Troubleshooting.

---

## 5. Load the database

Two steps, in this order. Both run as root, using the Docker root password from `docker-compose.yml` (`capstone`). Root is used only for setup; the app never uses it.

**5a. Load the sample data dump.** The dump is client data, so it stays local in `data/sql/` and is never committed. Copy `shiokmart_commerce.sql` there by hand from the team zip, then:

```bash
docker compose cp data/sql/shiokmart_commerce.sql mysql:/tmp/dump.sql
docker compose exec mysql sh -c "mysql -uroot -pcapstone < /tmp/dump.sql"
```

The line `mysql: [Warning] Using a password...` is expected.

**5b. Create the read-only app account.** `scripts/setup/mysql_schema.sql` creates `shiokmart_reader` with column-level `SELECT` only. It must run after 5a, because the grants refer to the loaded tables.

```bash
docker compose cp scripts/setup/mysql_schema.sql mysql:/tmp/schema.sql
docker compose exec mysql sh -c "mysql -uroot -pcapstone < /tmp/schema.sql"
```

note: The application account would use a read only account, with no access to `customer_name`, `customer_phone` or `refunds.reason`.

**Check it loaded:**

```bash
docker compose exec -T mysql mysql -uroot -pcapstone -e "SELECT COUNT(*) FROM shiokmart.orders;"
```

The count should be 10931, based on the original MySQL data dump.

---

## 6. Check the source data

The package from the team zip goes into `data/` exactly as it comes: `data/images/product_labels/`, `data/tabular/`, `data/docs/` and `data/sql/`. Nothing is copied or renamed. Check that the files are where the app expects them:

```bash
python -c "from pathlib import Path; r=Path('data'); print('labels:', len(list((r/'images/product_labels').glob('label_*.jpg'))), '(expect 64)'); print('courier CSV:', (r/'tabular/courier_manifest_jun2026.csv').is_file()); print('reviews:', (r/'docs/reviews/product_reviews.jsonl').is_file()); print('SQL dump:', (r/'sql/shiokmart_commerce.sql').is_file())"
```

Every line should read `True` (or 64 for the labels). If one is missing, re-copy that file from the zip; do not rename it.

## 7. Check the environment

Run these with `shiokmart` active. Repeat them after every `conda env create` or `conda env update`.

**Imports** (free):

```bash
python -c "import langgraph, langchain, langchain_openai, openai, dotenv, pandas, openpyxl, pytesseract, PIL, streamlit, pymysql; print('imports ok')"
```

**Tesseract** (free):

```bash
tesseract --version
```

Expected: `tesseract 5.x`. If you see `command not found`, the environment is not active.

**Config check:** `python -c "from shiokmart.config import settings; print('config ok')"`

**API key** (**[PAID]**, a few tokens; needs a budget check first):

```bash
python scripts/monitoring/check_api.py
```

Expected: a `reply:` line and a `tokens:` line.

---

## 8. Run the tests

**Free tests** (fakes and mocks, no API calls, no spend). Run these as often as you like:

```bash
python -m unittest scripts/test_label_pipeline.py
python -m unittest tests.integration.test_ocr_verify
pytest tests/ -v               # MySQL tests are opt-in and skip by default
```

For agents: `conda run -n shiokmart python -m unittest scripts/test_label_pipeline.py`, and the same pattern for the others.

**Opt-in MySQL tests:** these start their own isolated MySQL container, so Docker must be running. They are skipped by the normal test commands. Run them with the script, which works the same on every OS:

```bash
python scripts/run_mysql_tests.py
```

Expected result: 4 tests pass. The containers are removed afterwards.

---

## 9. Budget before any paid call

Paid calls use the team key. Each person's share is `API_BUDGET_USD` in `.env` (default US$4.00, team maximum US$8.00). The team total is US$40 for building; US$10 is held for the demo.

- **Until the label-store branch is merged** (`feat/label-store`), the budget file and spend-tracking script are not on `main`. Keep to your share by agreement, and log each paid run in `docs/monitoring/spend_log.md`.
- **After it is merged:** `budget.yaml` holds the team limits, `scripts/spend_log.py` refuses calls over your share or the pool, and each run is written to `docs/spend/<name>.jsonl`. Regenerate the totals with `python scripts/spend_log.py`.
- Do not raise your share in `.env` without team agreement.

---

## 10. Start the app

```bash
python -m streamlit run shiokmart/app.py
```

Open http://localhost:8501. Use `python -m streamlit`, not plain `streamlit`, so the `shiokmart` package is found. To use another port, add `--server.port 8502`.

**Smoke test (2 minutes).** Ask these three questions in the chat, in order. Each one exercises a different tool, so together they show the app is wired to the database and the label files:

1. `Tell me about SM-1001` (product lookup: the catalogue row for the Laksa noodles, with its price and weight)
2. `Where is order 90001?` (order lookup from the MySQL reader account)
3. `Has order 90001 been refunded?` (refund lookup)

Expected: each answer names its source (the table or file it came from). If an answer has no source, or says "not available", stop and check section 5b and the `.env` settings.

> **Note:** order and refund lookups currently work from the order ID alone. That is a known gap: the ownership check (order ID, phone and name) is planned and not built yet, so do not show these answers to anyone outside the team.

**Checklist**
- [ ] `conda env list` shows `shiokmart` with a `*`
- [ ] `.env` has `OPENAI_API_KEY`, `API_BUDGET_USD` and the right `MYSQL_PORT`
- [ ] MySQL is running and the orders count is above zero
- [ ] Section 7 checks pass
- [ ] Section 8 free tests pass
- [ ] The app opens at http://localhost:8501

---

## 11. Updating your environment

After you pull changes to `conda-env.yml`:

```bash
conda activate shiokmart
conda env update -f conda-env.yml --prune
```

Then run the section 7 checks.

If you installed packages by hand inside `shiokmart`, or the update does not fix a problem, rebuild the environment. `--prune` does not remove pip-installed extras.

```bash
conda deactivate
conda env remove -n shiokmart   # deletes only this environment
conda env create -f conda-env.yml
conda activate shiokmart
```

**Coming from an older setup**
- **`venv` or `.venv`, or a `shiokmartenv` environment:** deactivate it (`deactivate`), then create `shiokmart` as in section 2. You may later remove the old folder or environment with `conda env remove -n shiokmartenv`. Nothing else needs changing.
- **`requirements.txt`:** this file was removed. Dependencies are only in `conda-env.yml`.

---

## 12. Managing dependencies

`conda-env.yml` has two parts:
- **Active** packages (the top of the `pip:` section) are installed now.
- **Commented-out** packages (`# - name`) are course dependencies not yet installed. Uncomment one when a lesson or your code first needs it.

To add a dependency:
1. Add the line to `conda-env.yml` in the right section, with a comment on what it is for.
2. Run `conda env update -f conda-env.yml --prune`.
3. Run the section 7 checks.
4. Commit `conda-env.yml` and say in the commit message that teammates need to run the update.

Check installed versions with `python -m pip show langgraph langchain openai streamlit pytesseract`, or search `conda list` for the names.

---

## 13. Troubleshooting

| Symptom | Fix |
|---|---|
| `ModuleNotFoundError: No module named 'shiokmart'` | Run from the repo root with `shiokmart` active. Start the app with `python -m streamlit`. |
| `UnicodeEncodeError: 'ascii' codec` from the API check | The key in `.env` has a non-ASCII character, often from copying a PDF (for example a "fl" ligature). Retype the key by hand in `.env`. |
| `Can't connect to MySQL` or `MySQL server has gone away` | Check `docker compose ps` shows mysql running, and `MYSQL_PORT=3307` in `.env`. |
| The chatbot says it cannot reach the customer database, but Docker is running | Something else may be on port 3306 (often a local MySQL). Run the port check in section 4. If 3306 is busy, stop the local MySQL service, then restart the app. |
| `Access denied` for `shiokmart_reader` | Run step 5b again, after 5a. The account exists only once the grants script has run. |
| `tesseract` not found | Check `tesseract --version` in the same terminal. If it is installed but not found, install it into the `shiokmart` env with conda, not by hand. |
| `conda env list` shows no `*` next to `shiokmart` | The environment is not active. Run `conda activate shiokmart`. |
| `Address already in use` on port 8501 | Another app is using the port. Either start on another port (`python -m streamlit run shiokmart/app.py --server.port 8502`), or stop the process holding 8501 (commands below). |

**Finding and stopping the process on port 8501:**
- Linux: `ss -ltnp | grep :8501` shows the process ID after `pid=`. Stop it with `kill <pid>`; use `kill -9 <pid>` only if it doesn't stop.
- macOS: `lsof -i :8501` shows the process ID in the second column. Stop it with `kill <pid>`.
- Windows: `netstat -ano | findstr :8501` shows the process ID in the last column. Stop it with `taskkill /PID <pid> /F`.
| A command fails after pulling changes | Run section 11, then the section 7 checks. |

---

**Related:** [AGENTS.md](../../AGENTS.md) (team standards) · [ARCHITECTURE.md](../architecture/ARCHITECTURE.md) · [FILE_ORGANIZATION.md](FILE_ORGANIZATION.md) · [docker-compose.yml](../../docker-compose.yml)

**Owner:** Team 5 development team · **Last reviewed:** 2026-11-08
