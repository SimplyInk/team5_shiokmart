# ShiokMart — AI Engineering Capstone (team5_shiokmart)

Your team is the forward-deployed engineering unit for **ShiokMart**. Your job: build the
product Q&A and returns agent described in [CLIENT_BRIEF.md](docs/project-brief/CLIENT_BRIEF.md) and survive a live demo with the
customer on **Sat 21 Nov 2026**.

## Quick start

```bash
git clone https://github.com/fde-sctp-aieng-PT-Cohort1/team5_shiokmart.git
cd team5_shiokmart
conda env create -f conda-env.yml   # first time only; needs Miniconda or Anaconda
conda activate shiokmart
cp .env.example .env                # paste in your team API key (handed out at the briefing)
# download your team zip from NTULearn and unzip into data/  (see data/README.md)
docker compose up -d                # local MySQL — or use MySQL Workbench directly
docker compose exec -T mysql mysql -uroot -pcapstone < data/sql/shiokmart_commerce.sql
```

### Python environment

All Python dependencies live in [conda-env.yml](conda-env.yml). Do not install packages by hand; add them to the file so everyone gets them.

- **First setup:** `conda env create -f conda-env.yml`
- **After pulling changes to the file:** `conda env update -f conda-env.yml --prune`
- **When you add a new dependency:** add it to `conda-env.yml` in the right section, commit the file, then run `conda env update -f conda-env.yml --prune` locally so your environment matches. Tell the team in the commit message so they run the update too.
- **Activate:** `conda activate shiokmart`

If you set up earlier with `pip install`, a `.venv`, or a `shiokmartenv`, see [docs/process/SETUP.md](docs/process/SETUP.md) (section 3, "Upgrading from an earlier setup") to move over. The same file has the dependency tests and troubleshooting.

Tesseract (the OCR engine) is installed by conda as part of this env. You don't install it separately on Windows, macOS, or Ubuntu.

To check the install, run this from the repo root:

```bash
python -c "import langgraph, langchain, langchain_openai, openai, dotenv, pandas, openpyxl, pytesseract, PIL, streamlit; print('imports ok')"
tesseract --version
```

The full set of checks (imports, OCR, API key) is in [docs/process/SETUP.md](docs/process/SETUP.md).

To check OCR on a product label:

```bash
python -c "from PIL import Image; import pytesseract; print(pytesseract.image_to_string(Image.open('data/images/product_labels/label_SM-1001.jpg')))"
```

## CS Assist application

The entry point is `python -m streamlit run shiokmart/app.py`. The backend is in
[shiokmart/backend.py](shiokmart/backend.py); the three enquiry tools are in
[shiokmart/tools.py](shiokmart/tools.py).

1. Update the environment using `conda env update -f conda-env.yml`.
2. Copy `.env.example` to `.env` **only if `.env` does not already exist**.
   The local template uses `127.0.0.1:3307`, schema `shiokmart`, and user
   `shiokmart_reader`. Enter its password locally; never send it in chat or commit it.
3. Load the commerce dump, then run [scripts/setup/mysql_schema.sql](scripts/setup/mysql_schema.sql)
   as root (SETUP.md, step 5). It creates `shiokmart_reader` with column-level SELECT only, so
   customer names, phone numbers and refund reasons are not readable. The app does not run
   with the root account.
4. Put the zip's contents into `data/` exactly as they come (see [SETUP.md](docs/process/SETUP.md),
   step 6). Nothing is copied or renamed. The app reads only these paths and never falls back
   to other folders; see the Data & Derived Files rule in [AGENTS.md](AGENTS.md).
5. Run `python -m unittest discover -s tests -v` for offline harness evals,
   including the existing label-verification regressions.
6. Run `python -m streamlit run shiokmart/app.py --server.address 127.0.0.1` from the project root (plain `streamlit run` cannot find the `shiokmart` package).

**Private single-operator demo only:** order IDs and conversation URLs are not
customer authentication. Do not deploy publicly until record-level authorization,
encrypted persistence and retention are implemented. Names and phone numbers are
not queried at all; user-entered phone/email values are redacted before persistence.
Do not enter other personal data. Keep the private conversation URL to restore
that chat after a restart; the UI never lists other visitors' checkpoints.

The generic PDF uploader and web search are intentionally removed: customer files
cannot override the approved policy or catalog. Local OCR is on demand, after product
confirmation, and refuses uncertain words/SKU readings. Halal, allergy and bundle
questions request manual review without claiming a handoff was sent.
If using a virtualenv rather than the project conda environment, set
`TESSERACT_CMD` to your local Tesseract executable. This machine's ignored `.env`
points to an isolated engine under `outputs/ocr-runtime`, leaving global tools alone.

LLM routing is enabled by default (`ENABLE_LLM_ROUTING=true`) so the intent parser in
[shiokmart/intent.py](shiokmart/intent.py) handles natural-language product queries and
off-topic classification: enter the course key locally, set `OPENAI_BASE_URL` if the
endpoint requires it, and enter that endpoint's actual input/output prices per million
tokens. Without a valid key, free-text product answers visibly fall back to local routing
with an `"LLM intent parsing failed"` warning; set `ENABLE_LLM_ROUTING=false` (or
switch to Rules Mode in the UI) to run locally with no OpenAI key or API spend.
`API_BUDGET_USD` caps cumulative recorded costs and outstanding conservative
reservations, with transactional locking before each call. Endpoint timeouts retain
the reservation because a failed response can still be billed. No silent retries
double-charge the budget. Request IDs link usage to the trace.

Only the current phone/email-redacted customer enquiry is sent to the optional
parser, not conversation history, MySQL records, source documents or label images.
Never enter personal data. SQL, confirmation, safety routing, policy decisions and
final wording stay local and deterministic. Model-suggested identifiers absent from
the message are rejected. Parser failures visibly fall back to local routing.
Model response composition is intentionally not used, so business facts stay local.

Refunds are read-only. Missing courier evidence, conflicting statuses, draft policy,
missing delivery/report/condition/photo/expiry evidence and unresolved requirement
3.6 prevent a positive eligibility decision. The policy's more generous window is
acknowledged rather than incorrectly enforcing seven days. Recorded refund sums
are checked against the original order value; they are not described as amounts paid.

SQLite checkpoints are in `outputs/chatbot.sqlite`; request traces are in
`outputs/traces.sqlite`. The trace table stores request metadata
(tool, outcome, latency, tokens/cost/reservations) and an internal audit payload
(`trace_payload`) with source references and missing-field details.
Each trace row also stores `review_mode` (`internal` or `customer`).
PII in trace payload is masked by type: emails keep first 2 characters and replace the rest of the local part with `*` (e.g., `de******@example.com`), phones keep last 4,
customer names keep first 1 and last 4. Order IDs are not masked.
These artifacts are local, git-ignored, and intended for internal troubleshooting only.

### Internal trace log access (team only)

Customer mode hides sources and tool-trace UI by default. Internal staff can inspect
trace details using either the UI toggle or SQLite queries.

1. Open internal UI mode (local staff machine only):
  - macOS/Linux: `INTERNAL_REVIEW_MODE=true python -m streamlit run shiokmart/app.py`
  - Windows PowerShell: `$env:INTERNAL_REVIEW_MODE='true'; python -m streamlit run shiokmart/app.py`
  - In this mode, the app shows the **Tool trace** expander for each reply.
2. Query the trace database directly (works in any mode):
  - `sqlite3 outputs/traces.sqlite ".schema requests"`
  - `sqlite3 outputs/traces.sqlite "SELECT id, datetime(created_at,'unixepoch') AS ts, thread_id, tool, outcome, substr(trace_payload,1,240) FROM requests ORDER BY id DESC LIMIT 20;"`
3. Filter by one conversation thread when investigating incidents:
  - `sqlite3 outputs/traces.sqlite "SELECT datetime(created_at,'unixepoch') AS ts, tool, outcome, trace_payload FROM requests WHERE thread_id='YOUR_THREAD_ID' ORDER BY id DESC;"`

Operational note: keep `INTERNAL_REVIEW_MODE` disabled for customer-facing sessions. When disabled, source/trace details remain hidden in the customer UI.

For opt-in real MySQL validation, with Docker running:
`RUN_MYSQL_INTEGRATION=1 python -m unittest tests.test_mysql_integration -v`.
This starts a temporary MySQL container on a random loopback port, seeds synthetic
records, verifies all four tables and read-only grants, and removes its own container.
It never changes the configured ShiokMart database.

### Validation evidence — 7 November 2026

- Unified harness: 73 passing tests; four opt-in MySQL tests skipped in offline mode.
  This includes the 11 existing label-verification regressions and safety kill-shot
  paraphrases, confirmation/restart checks, source failures and API-budget tests.
- Isolated MySQL 8.4: all four integration tests passed, including write rejection
  and all four table queries. Temporary containers were removed.
- Local Tesseract 5.5.3 read a supplied product label successfully. Browser checks
  verified safety routing, honest missing-MySQL-password messaging, persisted
  conversation reload and new-chat isolation. Changed application files had no
  editor diagnostics.
- The configured customer database remains unverified because its password was
  intentionally left blank. The optional model endpoint was tested with mocks,
  not a live API key. These are setup prerequisites, not claims of live connectivity.

## Rules of engagement

1. **No client data in git.** `data/` is git-ignored; keep it that way. Same for `.env` and your API key.
2. **Five-way contribution.** Team-process marks are graded from commit history — every member commits real work. Pair-programming is fine; say so in commit messages (`Co-authored-by:`).
3. **Budget.** Your API key has a hard budget. Watch your spend; a burned key is not replaced.
4. **Cite everything.** Answers your app gives must say where the fact came from. See [HARNESS_CHECKLIST.md](docs/project-brief/HARNESS_CHECKLIST.md) — it is the grading rubric in checklist form.

## Deliverables

- Working application (live demo; a judging panel plays your customer and asks unscripted questions)
- Architecture documentation with **at least two Mermaid diagrams** (in `docs/`):
  - [ARCHITECTURE.md](docs/architecture/ARCHITECTURE.md): how label facts are built, how data is read at chat time, the LangGraph node graph, and a sequence diagram of one question.
  - [er_diagram.md](docs/data/er_diagram.md): the ER diagrams of the SQL schema and of all sources.
  - [solution_architecture_design.md](docs/architecture/solution_architecture_design.md) and [data_stores.md](docs/architecture/data_stores.md): the request path and the stores, with more diagrams.
- Data quality report: every trap you found and how you handled it: [data_quality_report.md](docs/data/data_quality_report.md)
- 5-minute pitch
- Honest post-mortem (what you'd do differently): [POST_MORTEM.md](docs/data/POST_MORTEM.md)

## Timeline

Briefing Sat 31 Oct · Week-1 checkpoint Thu 5 Nov · Week-2 checkpoint Sat 14 Nov · Final sprint Fri 20 Nov · **Demo Sat 21 Nov** (per-team slots to be scheduled). Details: [CHECKPOINTS.md](docs/project-brief/CHECKPOINTS.md).
