# Developer setup

One-time setup for people and AI agents (Claude, Copilot, others). Follow it in order. Every command runs from the repo root.

Setup covers the machine, the environment, the database containers and the data files. Running the label pipeline is in [LABEL_RUNBOOK.md](LABEL_RUNBOOK.md). Starting the app is in section 10.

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

Any terminal works, as long as `conda activate` is recognised. If it is not, either open the Anaconda Prompt, or skip activation and use `conda run -n shiokmart <command>` (see the agent note below). Avoid `conda init powershell`: it makes every new PowerShell window load conda at startup, which may slow it down even when you do not need the environment. To use activation in one PowerShell window only, run `conda shell.powershell hook | Out-String | Invoke-Expression` in that window first.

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
| `MYSQL_PORT` | `3307` for the main copy. Docker publishes MySQL on this host port. Each copy of the repo sets its own port here and in `docker-compose.yml`'s default. |
| `MYSQL_USER` / `MYSQL_PASSWORD` | `shiokmart_reader` / `shiokmart_reader_password`. These are the read-only app account from section 5b. Do not use root here. |
| `FACTS_MYSQL_WRITER_PASSWORD` | A password you choose. Used by the stage 4 publish scripts only. Set it again in section 5c. |
| `FACTS_MYSQL_READER_PASSWORD` | A password you choose. Used by the chatbot for the verified facts. Set it again in section 5c. |

The other `FACTS_MYSQL_*` settings are already in `.env.example`. Check that `.env` is not tracked by git:

```bash
git check-ignore -v .env
```

Never paste the key or any password into chat, commits or screenshots.

---

## 4. Start MySQL

Start Docker first (Docker Desktop on Windows and macOS), then from the repo root:

```bash
docker compose up -d            # MySQL 8, host port from MYSQL_PORT (3307 by default), root password "capstone"
docker compose ps               # wait until the mysql service shows "healthy" or "running"
```

Check that nothing else is using port 3306, which a local MySQL would use. This works on every OS:

```bash
python -c "import socket; s=socket.socket(); print('3306 busy: a local MySQL may be answering' if s.connect_ex(('127.0.0.1', 3306)) == 0 else '3306 free')"
```

Do not install MySQL on your machine. A local MySQL on port 3306 can answer the app instead of Docker, and then errors are hard to trace. If `docker compose ps` shows nothing, see Troubleshooting.

**Check MySQL is ready before loading the dump.** Both checks must pass:

```bash
docker compose ps                                        # STATUS must include "(healthy)"
docker compose exec -T mysql mysqladmin ping -uroot -pcapstone   # must print "mysqld is alive"
```

The `mysql: [Warning] Using a password...` line is expected. If `ping` fails, wait 30 seconds and try again. If it still fails, see Troubleshooting before loading anything.

---

## 5. Load the databases

Do section 6 first: the source data must be in `data/` before any of these steps. Then run these once per MySQL instance, in this order. Steps 5a to 5c use the Docker root password from `docker-compose.yml` (`capstone`). Root is used only for setup; the app never uses it.

**5a. Load the sample data dump.** The dump is client data, so it stays local in `data/sql/` and is never committed. It is installed there by section 6, then:

```bash
docker compose cp data/sql/shiokmart_commerce.sql mysql:/tmp/dump.sql
docker compose exec -T mysql sh -c "mysql -uroot -pcapstone < /tmp/dump.sql"
```

The line `mysql: [Warning] Using a password...` is expected.

The dump drops and recreates `catalog`, `orders`, `order_items` and `refunds` in the `shiokmart` database, so a second load replaces any rows already there. Check the counts after loading. They should match `docs/data/source-rules.md`:

```bash
docker compose exec -T mysql mysql -uroot -pcapstone -N -e "SELECT 'catalog', COUNT(*) FROM shiokmart.catalog UNION ALL SELECT 'orders', COUNT(*) FROM shiokmart.orders UNION ALL SELECT 'order_items', COUNT(*) FROM shiokmart.order_items UNION ALL SELECT 'refunds', COUNT(*) FROM shiokmart.refunds;"
```

Expected: catalog 70, orders 10931, order_items 20834, refunds 1310.

**5b. Create the read-only app account.** `scripts/setup/mysql_schema.sql` creates `shiokmart_reader` with column-level `SELECT` only. It must run after 5a, because the grants refer to the loaded tables. The app account has no access to `customer_name`, `customer_phone` or `refunds.reason`.

```bash
docker compose cp scripts/setup/mysql_schema.sql mysql:/tmp/schema.sql
docker compose exec -T mysql sh -c "mysql -uroot -pcapstone < /tmp/schema.sql"
```

Check it loaded:

```bash
docker compose exec -T mysql mysql -uroot -pcapstone -e "SELECT COUNT(*) FROM shiokmart.orders;"
```

The count should be 10931.

**5c. Create the verified facts database and its two accounts.** Stage 4 publishes the verified facts here, and the chatbot reads them through the reader account. Nothing in the repo creates these, so do it by hand. The commands read the passwords you set in `.env` (section 3), so the passwords stay out of your shell history. PowerShell:

```powershell
$writerPw = (Select-String -Path .env -Pattern '^FACTS_MYSQL_WRITER_PASSWORD=').Line.Split('=', 2)[1]
$readerPw = (Select-String -Path .env -Pattern '^FACTS_MYSQL_READER_PASSWORD=').Line.Split('=', 2)[1]
docker compose exec -T mysql mysql -uroot -pcapstone -e "CREATE DATABASE IF NOT EXISTS verified_facts; CREATE USER IF NOT EXISTS 'verified_facts_writer'@'%' IDENTIFIED BY '$writerPw'; ALTER USER 'verified_facts_writer'@'%' IDENTIFIED BY '$writerPw'; GRANT ALL PRIVILEGES ON verified_facts.* TO 'verified_facts_writer'@'%'; CREATE USER IF NOT EXISTS 'verified_facts_reader'@'%' IDENTIFIED BY '$readerPw'; ALTER USER 'verified_facts_reader'@'%' IDENTIFIED BY '$readerPw';"
```

- The `ALTER USER` lines set the password even if the account already exists. Without them, an old password stays and you get "Access denied".
- The reader can read only `fact` and `gap`. It cannot read the publish tables or anything else. The writer is used only by the stage 4 publish scripts. Never give the chatbot the writer account.
- The reader's table grants are not in this step. MySQL cannot grant on a table that does not exist yet, so they are added in section 5d, after the first publish.

Check that both accounts exist:

```powershell
docker compose exec -T mysql mysql -uroot -pcapstone -N -e "SELECT user, host FROM mysql.user WHERE user IN ('verified_facts_writer','verified_facts_reader');"
```

Check the reader can log in to the database:

```powershell
conda run -n shiokmart python -c "import os, pymysql; from dotenv import load_dotenv; load_dotenv('.env'); c=pymysql.connect(host='127.0.0.1', port=int(os.getenv('MYSQL_PORT', '3307')), user=os.getenv('FACTS_MYSQL_READER_USER'), password=os.getenv('FACTS_MYSQL_READER_PASSWORD'), database='verified_facts'); print(c.cursor().execute('SELECT 1'))"
```

It prints `1`. Any "Access denied" means the password in `.env` and in MySQL differ; re-run this step. Login works before the facts tables exist, but the reader cannot read them until section 5d.

**5d. Grant the reader the facts tables (after the first publish).** Stage 4 creates `fact` and `gap` when it publishes (see [LABEL_RUNBOOK.md](LABEL_RUNBOOK.md), section 3, step 4). Run this step only after that publish has succeeded. PowerShell, from the repo root:

```powershell
docker compose exec -T mysql mysql -uroot -pcapstone -e "GRANT SELECT ON verified_facts.fact TO 'verified_facts_reader'@'%'; GRANT SELECT ON verified_facts.gap TO 'verified_facts_reader'@'%';"
docker compose exec -T mysql mysql -uroot -pcapstone -N -e "SHOW GRANTS FOR 'verified_facts_reader'@'%';"
```

The second command should list `SELECT` on `verified_facts.fact` and `verified_facts.gap`. Then check the reader can count the published facts:

```powershell
conda run -n shiokmart python -c "import os, pymysql; from dotenv import load_dotenv; load_dotenv('.env'); c=pymysql.connect(host='127.0.0.1', port=int(os.getenv('MYSQL_PORT', '3307')), user=os.getenv('FACTS_MYSQL_READER_USER'), password=os.getenv('FACTS_MYSQL_READER_PASSWORD'), database='verified_facts'); cur=c.cursor(); cur.execute('SELECT COUNT(*) FROM fact'); print('facts:', cur.fetchone()[0])"
```

The count must match the stage 4 publish output (504 for the team's reviewed store; other builds depend on their decisions).

---

## 6. Check the source data

The team package is distributed through a separate channel, not through git. It arrives as `Capstone Files/` (git-ignored) containing `team5_shiokmart_package.zip`, `manifest.csv`, and `install_package.py`. Put the `Capstone Files/` folder in the repo root, then, from the repo root:

```bash
conda run -n shiokmart python "Capstone Files/install_package.py"
```

The installer checks each file's sha256 against `manifest.csv` before writing anything, then extracts the zip into `data/` exactly as delivered: `data/images/product_labels/`, `data/tabular/`, `data/docs/` and `data/sql/`. Nothing is copied or renamed. It refuses to run if `data/` holds anything other than `README.md`; move those files aside yourself, then run it again. Do not extract the zip by hand.

Then check that the files are where the app expects them:

```bash
python -c "from pathlib import Path; r=Path('data'); print('labels:', len(list((r/'images/product_labels').glob('label_*.jpg'))), '(expect 64)'); print('courier CSV:', (r/'tabular/courier_manifest_jun2026.csv').is_file()); print('reviews:', (r/'docs/reviews/product_reviews.jsonl').is_file()); print('SQL dump:', (r/'sql/shiokmart_commerce.sql').is_file())"
```

Every line should read `True` (or 64 for the labels). If one is missing, re-copy that file from the zip; do not rename it.

The label store is built from these photos in the first build. That is in [LABEL_RUNBOOK.md](LABEL_RUNBOOK.md). Alternatively the team's reviewed store can be loaded: see [LOAD_STORE.md](LOAD_STORE.md).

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
pytest tests/ -v               # MySQL tests are opt-in and skip by default
```

The stage-by-stage test suites are in [LABEL_RUNBOOK.md](LABEL_RUNBOOK.md).

**CI (GitHub Actions):** [.github/workflows/ci.yml](../../.github/workflows/ci.yml) runs on every PR and push to `main`, with no API key (US$0). CI has no `data/` folder and no MySQL, so it skips the tests listed in `tests/ci_offline.args`; run those locally before merging. Reproduce the CI run:

```bash
pytest tests @tests/ci_offline.args
```

If you add a test that needs `data/` or MySQL, add it to `tests/ci_offline.args`.

**Opt-in MySQL tests:** these start their own isolated MySQL container, so Docker must be running. They are skipped by the normal test commands. Run them with the script, which works the same on every OS:

```bash
python scripts/run_mysql_tests.py
```

Expected result: 4 tests pass. The containers are removed afterwards.

---

## 9. Budget before any paid call

Paid calls use the team key. Each person's share is `API_BUDGET_USD` in `.env` (default US$4.00, team maximum US$8.00). The team total is US$40 for building; US$10 is held for the demo.

- **Until the label branch is merged** (`feat/label-facts-chatbot`), the budget file and spend-tracking script are not on `main`. Keep to your share by agreement, and log each paid run in `docs/spend_log.md`.
- **After it is merged:** `budget.yaml` holds the team limits, `scripts/spend_log.py` refuses calls over your share or the pool, and each run is written to `docs/spend/<name>.jsonl`. Regenerate the totals with `python scripts/spend_log.py`.
- Do not raise your share in `.env` without team agreement.

---

## 10. Start the app and the setup checklist

```bash
python -m streamlit run shiokmart/app.py --server.address 127.0.0.1
```

Start the chatbot with `python scripts/run_ui.py chatbot` and open http://127.0.0.1:8501. Start the review page with `python scripts/run_ui.py review` and open http://127.0.0.1:8502. The ports are set by `CHATBOT_UI_PORT` and `REVIEW_UI_PORT` in `.env`. The launcher binds to 127.0.0.1 only and runs Streamlit with `python -m streamlit`, so the `shiokmart` package is found. Both pages can run at once. Plain `streamlit run` ignores the `.env` ports, so use the launcher.

**Start and stop scripts (optional, no typing needed).** The scripts in `scripts/ui/` start and stop each page in the background, and read the port from `.env`. They do the same as the commands above.

| Page | Windows (PowerShell, from the repo root) | macOS or Linux (Terminal, from the repo root) |
|---|---|---|
| Start chatbot | `.\scripts\ui\start-chatbot.ps1` | `bash scripts/ui/start-chatbot.sh` |
| Stop chatbot | `.\scripts\ui\stop-chatbot.ps1` | `bash scripts/ui/stop-chatbot.sh` |
| Start review page | `.\scripts\ui\start-review.ps1` | `bash scripts/ui/start-review.sh` |
| Stop review page | `.\scripts\ui\stop-review.ps1` | `bash scripts/ui/stop-review.sh` |

Logs go to `outputs\ui-<page>.log` and `outputs\ui-<page>.err.log` on Windows, or `outputs/ui-<page>.log` on macOS and Linux. The scripts need `conda` on the PATH and the `shiokmart` environment. If a page does not start, read its error log.

**Tested status:** the Windows scripts were tested on Windows PowerShell 5.1. **The macOS and Linux scripts have not been tested yet.** If they fail, use the commands above.

The app starts without the stage 4 facts, but label answers need them (see [LABEL_RUNBOOK.md](LABEL_RUNBOOK.md)).

**Smoke test (2 minutes).** Ask these three questions in the chat, in order. Each one exercises a different tool, so together they show the app is wired to the database and the label files:

1. `Tell me about SM-1001` (product lookup: the catalogue row for the Laksa noodles, with its price and weight)
2. `Where is order 90001?` (order lookup from the MySQL reader account)
3. `Has order 90001 been refunded?` (refund lookup)

Expected: each answer names its source (the table or file it came from). If an answer has no source, or says "not available", stop and check section 5b and the `.env` settings.

> **Note:** order and refund lookups currently work from the order ID alone. That is a known gap: the ownership check (order ID, phone and name) is planned and not built yet, so do not show these answers to anyone outside the team.

**Setup checklist.** Setup is complete when every line below is true. Then go to [LABEL_RUNBOOK.md](LABEL_RUNBOOK.md) to build the label store and start the app.

- [ ] `conda env list` shows `shiokmart` with a `*`
- [ ] `.env` has `OPENAI_API_KEY`, `API_BUDGET_USD`, `MYSQL_PORT` (3307 for the main copy) and the `FACTS_MYSQL_*` passwords
- [ ] `docker compose ps` shows the mysql service `(healthy)`, and `mysqladmin ping` says `mysqld is alive`
- [ ] Section 5a counts match: orders 10931
- [ ] Section 5b: `shiokmart_reader` exists (its check in 5b passes)
- [ ] Section 5c: both facts accounts exist and the reader login prints `1`
- [ ] Section 5d, after the first publish: the reader can count `fact` and the count matches the publish output
- [ ] Section 6 checks all read `True` (labels 64)
- [ ] Section 7 checks pass
- [ ] Section 8 free tests pass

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
| `Can't connect to MySQL` or `MySQL server has gone away` | Check `docker compose ps` shows mysql running, and `MYSQL_PORT` in `.env` matches the host port shown by `docker compose ps`. |
| The chatbot says it cannot reach the customer database, but Docker is running | Something else may be on port 3306 (often a local MySQL). Run the port check in section 4. If 3306 is busy, stop the local MySQL service, then restart the app. |
| `Access denied` for `shiokmart_reader` | Run step 5b again, after 5a. The account exists only once the grants script has run. |
| `Access denied` for `verified_facts_writer` or `verified_facts_reader` | Run step 5c again with the same passwords as `.env`. |
| `Access denied` for `verified_facts_reader` to database `verified_facts` (error 1044) | The reader has no table grants yet. Run step 5d, after the first publish. |
| `Table 'verified_facts.fact' doesn't exist` when running 5d | The stage 4 publish has not created the tables yet. Run the publish in [LABEL_RUNBOOK.md](LABEL_RUNBOOK.md) first, then 5d. |
| `tesseract` not found | Check `tesseract --version` in the same terminal. If it is installed but not found, install it into the `shiokmart` env with conda, not by hand. |
| `conda env list` shows no `*` next to `shiokmart` | The environment is not active. Run `conda activate shiokmart`. |
| A command fails after pulling changes | Run section 11, then the section 7 checks. |
| `Address already in use` on port 8501 or 8502 | Another app is using the port. Run the matching stop script (above), change `CHATBOT_UI_PORT` or `REVIEW_UI_PORT` in `.env`, or stop the process holding it (below) |

**Finding and stopping the process on port 8501 or 8502 (replace the number with your port):**
- Linux: `ss -ltnp | grep :8501` shows the process ID after `pid=`. Stop it with `kill <pid>`; use `kill -9 <pid>` only if it doesn't stop.
- macOS: `lsof -i :8501` shows the process ID in the second column. Stop it with `kill <pid>`.
- Windows: `netstat -ano | findstr :8501` shows the process ID in the last column. Stop it with `taskkill /PID <pid> /F`.

---

**Related:** [LABEL_RUNBOOK.md](LABEL_RUNBOOK.md) (running the pipeline and the app) · [LOAD_STORE.md](LOAD_STORE.md) (loading the team's label store) · [AGENTS.md](../../AGENTS.md) (team standards) · [ARCHITECTURE.md](../architecture/ARCHITECTURE.md) · [docker-compose.yml](../../docker-compose.yml)

**Owner:** Team 5 development team · **Last reviewed:** 2026-11-08
