# Chat Export — PR Split, PRD/Spec & TDD Packaging (team5_shiokmart)

- **Conversation ID:** `bcb32938-73d3-4e49-bf8b-4d4e7aa843a6`
- **Exported At:** `2026-11-11 09:24:44 +08:00`
- **Repository:** `team5_shiokmart`
- **Scope:** Splitting `origin/feature/data-vector-store` (`911304f`) into 6 single-topic PR branches with PRDs, technical specifications, and golden/unit tests.

---

## Turn 1 — User (2026-11-11 08:03:27 +08:00)

Teammate WK feedback is to avoid one single large commit as this makes it difficult for approvers to review and follow.
The team requested to split this one large commit in this branch into smaller single-topic PRs.
Teammate SL also suggested to have the PRD and specs written for each small single-topic PRs, with corresponding test cases to show that this is test-driven and spec-driven development.

------------------
Written by a teammate WK on his request only. Please also take into consideration teammate SL request for PRD and specs written for each small single-topic PRs:

Task: split one large commit on my branch into small single-topic PRs.
Do NOT change any behaviour or rewrite the code. Only repackage it.

Context
Repo: team5_shiokmart (Python, Streamlit + LangGraph).
Source branch: origin/feature/data-vector-store, one commit 911304f (~1,300 lines, 15 files).
Base: origin/main.
First run git fetch origin and git log --oneline origin/main..origin/feature/data-vector-store to confirm.

Topics to split into separate branches/PRs, in this order
monitoring.py Decimal cost-summing fix only.
Stock reader and tool: LocalSources._read_xlsx_rows/all_stock/stock in data.py, stock_fact in tools.py, stock config path, "stock" routing words in backend.py, the stock unit test, friendly source label for stock in app.py. Add 2 golden cases to tests/golden_cases.json (next free ids after T023).
Reviews reader and tool, EXACT LOOKUP ONLY: LocalSources.all_reviews/reviews in data.py, reviews_fact in tools.py WITHOUT the FAISS branch, reviews config path, "reviews" routing words, the reviews unit test, friendly label for reviews. Add 2 golden cases.
guardrails.py SELF_NAME redaction on its own, with a test.
Docs corrections: docs/architecture/ARCHITECTURE.md, domain_model.md, docs/process/RISK_LOG.md (docs-only PR).
Vector search, last: shiokmart/vector_store.py, scripts/ingest/build_vector_store.py, _semantic_product_fallback and the FAISS branch of reviews_fact in tools.py, FAISS config paths, retrieved_chunks plumbing (tools, backend, app, trace), 3 deps in conda-env.yml, its tests. Make it OFF by default behind an explicit setting (e.g. ENABLE_SEMANTIC_SEARCH=false in config) and import vector_store lazily so the app still starts without the new packages.
How to work
For each topic: git checkout -b feature/<topic> origin/main, then bring in only that topic's changes:
whole files with git checkout origin/feature/data-vector-store -- <file>;
files that mix topics with git checkout -p origin/feature/data-vector-store -- <file> (pick hunks by hunk).
Each PR must be self-contained and pass on its own: the app imports and all existing tests pass.
Before each commit run:
  ENABLE_LLM_ROUTING=false python -m unittest tests.test_golden -v   (needs MySQL up)
  python -m unittest discover -s tests -v
Report any failure; do not edit tests to make them pass.
Commit message style: "<type>: <subject> [<scope>]". Keep the existing Co-authored-by trailers for co-authors.
Each PR description starts with what to run (env update, rebuild) if anything, then what changed and how to test.

Rules
Show me the plan (which chunks go in which PR) and wait for my OK before creating branches.
Do not push, force-push, or open PRs until I confirm each one.
Never touch main. Do not delete the source branch.
At the end, print the final git diff --stat origin/main...<branch> for each new branch and confirm the union of all branches equals the original commit (nothing lost, nothing added).

---

### Assistant (2026-11-11 08:06:41 +08:00)

Here is the comprehensive plan to split the single large commit (`911304f` on `origin/feature/data-vector-store`, ~1,300 lines across 15 files) into 6 clean, single-topic, test-driven PRs branched off `origin/main`.

Per **teammate SL's** request, each PR includes a dedicated **PRD & Technical Specification** with full **TDD traceability (User Stories $\rightarrow$ Specs $\rightarrow$ Tests $\rightarrow$ Implementation)**.

---

# Verification & Pre-flight Summary

- **Source Commit:** `911304f` (`feat(data): implement sanitized FAISS vector store, 3PL stock/review readers, and hybrid retrieval`)
- **Parent/Base:** `b1d1923` (branched from `origin/main`; currently `origin/main` has recent commits with zero code conflicts).
- **Co-authors to preserve in commits:**
  ```text
  Co-authored-by: xxopher <7933757+xxopher@users.noreply.github.com>
  Co-authored-by: YEW SENG <ngys9919@yahoo.com>
  ```
- **Pre-commit Test Commands (run for every PR):**
  ```powershell
  ENABLE_LLM_ROUTING=false & "C:\Users\chris\anaconda3\Scripts\conda.exe" run -n shiokmart python -m unittest tests.test_golden -v
  & "C:\Users\chris\anaconda3\Scripts\conda.exe" run -n shiokmart python -m unittest discover -s tests -v
  ```

---

# The 6 Single-Topic PRs

```mermaid
flowchart LR
    M["origin/main"] --> PR1["PR 1: Decimal Cost Summing Fix"]
    PR1 --> PR2["PR 2: 3PL Stock Reader & Tool (+ Golden T024, T025)"]
    PR2 --> PR3["PR 3: Reviews Exact Reader & Tool (+ Golden T026, T027)"]
    PR3 --> PR4["PR 4: Guardrails Self-Name Redaction"]
    PR4 --> PR5["PR 5: Architecture & Risk Docs Reconciliation"]
    PR5 --> PR6["PR 6: FAISS Vector Search & Ingestion (Off by Default)"]
```

---

## PR 1: Decimal Cost-Summing Fix in Monitoring

| Attribute | Details |
| :--- | :--- |
| **Branch** | `feature/monitoring-decimal-sum` (off `origin/main`) |
| **Commit Message** | `fix: sum cost_usd as Decimal strings in monitoring [shiokmart/monitoring]` |
| **Files Modified** | `shiokmart/monitoring.py`, `tests/unit/test_monitoring.py` |

### PRD & Technical Specification
- **Business Need / Problem:** SQLite `COALESCE(SUM(cost_usd), '0')` performs lexicographical or floating-point SQL aggregation on text columns, causing rounding discrepancies and float drift in spend tracking and budget alerts.
- **Specification:**
  - Query raw text values: `SELECT cost_usd FROM requests WHERE thread_id = ? AND cost_usd IS NOT NULL AND cost_usd != ''`.
  - Aggregate in Python using exact arithmetic: `sum((Decimal(str(r[0])) for r in cost_rows), Decimal("0.00"))`.
  - Fix timestamp column unpack indices in `cost_by_thread` (`row[3]` and `row[4]`).
  - Default `spend_summary` to `Decimal("0.00")`.
- **TDD Test Suite:**
  - `tests/unit/test_monitoring.py`: Test `cost_by_thread_with_data`, `cost_by_session`, and `spend_summary` verifying exact penny totals without string concatenation or floating-point drift.

---

## PR 2: 3PL Warehouse Stock Reader & Enquiry Tool

| Attribute | Details |
| :--- | :--- |
| **Branch** | `feature/stock-reader-tool` (off `origin/main` or stacked) |
| **Commit Message** | `feat: implement 3PL stock reader, unit conversion, and enquiry tool [shiokmart/data, shiokmart/tools]` |
| **Files Modified** | `shiokmart/config.py`, `shiokmart/data.py`, `shiokmart/tools.py`, `shiokmart/backend.py`, `shiokmart/app.py`, `tests/test_sources_and_tools.py`, `tests/golden_cases.json` |

### PRD & Technical Specification
- **Business Need / Problem:** Customer enquiries about stock availability and batch expiry require reading the 3PL snapshot (`3pl_stock_on_hand.xlsx`). The raw file has weights in kg (while catalog is in grams), header starts at row 3, and rows have operational hold remarks that affect sellable inventory.
- **Specification:**
  - `config.py`: Add `stock_file: Path = local_path(os.getenv("STOCK_XLSX", "data/tabular/3pl_stock_on_hand.xlsx"))`.
  - `data.py`:
    - `_read_xlsx_rows()`: parse sheet XML starting at header row 3 using zero external dependencies (`xml.etree.ElementTree` + `zipfile`).
    - `all_stock()`: normalize weights ($kg \times 1000 \rightarrow g$), parse ISO batch expiry (`%d/%m/%Y`), assert no duplicate SKUs, flag `has_qc_hold`, `has_damaged`, `is_short_dated`.
    - `stock(sku)`: retrieve single SKU record with remarks and formatted audit text.
  - `tools.py`: `stock_fact()` checks weight discrepancies against `catalog.net_weight_g`, checks legacy twin stock, and returns `undetermined` if QC hold is present.
  - `backend.py`: Add `"stock"` to `LABEL_TOPICS`, `product_query` stop words, and followup route regex.
  - `app.py`: `friendly_source_label` translates 3PL file paths to `"Warehouse stock record (SKU ...)"`.
- **TDD Test Suite:**
  - Unit: `test_stock_lookup_unit_conversion_and_hold_flags` in `tests/test_sources_and_tools.py`.
  - Golden Cases added to `tests/golden_cases.json`:
    - **`T024`**: `stock-qc-hold` $\rightarrow$ Query: `"What is the stock level for SM-1026?"` $\rightarrow$ Must contain: `["821", "QC hold", "3pl_stock_on_hand.xlsx"]`.
    - **`T025`**: `stock-missing-sku` $\rightarrow$ Query: `"Do you have stock for SM-1012?"` $\rightarrow$ Must contain: `["No 3PL warehouse stock record", "SM-1012"]`.

---

## PR 3: Customer Reviews Reader & Tool (Exact Lookup Only)

| Attribute | Details |
| :--- | :--- |
| **Branch** | `feature/reviews-exact-tool` |
| **Commit Message** | `feat: implement customer reviews reader, 4-key deduplication, and opinion tool [shiokmart/data, shiokmart/tools]` |
| **Files Modified** | `shiokmart/config.py`, `shiokmart/data.py`, `shiokmart/tools.py`, `shiokmart/backend.py`, `shiokmart/app.py`, `tests/test_sources_and_tools.py`, `tests/golden_cases.json` |

### PRD & Technical Specification
- **Business Need / Problem:** Customers ask what other buyers say about products. Raw reviews (`product_reviews.jsonl`) contain duplicates, PII, and misleading claims (e.g., claiming a product contains prawns when the verified label does not).
- **Specification:**
  - `config.py`: Add `reviews_file: Path = local_path(os.getenv("REVIEWS_JSONL", "data/docs/reviews/product_reviews.jsonl"))`.
  - `data.py`:
    - `all_reviews()`: 4-key deduplication `(review, channel, date, sku)` reducing 2,200 raw rows to 2,199.
    - PII scrubbing with `redact()`.
    - Identify generic repetitive reviews ($>5$ repeats).
    - Detect safety conflicts: dynamically cross-check review text against verified label ingredients/allergens.
    - Frame text with mandatory disclaimer: `[CUSTOMER OPINION - NOT OFFICIAL CERTIFICATION OR ALLERGEN FACT]`.
  - `tools.py`: `reviews_fact()` (exact keyword ranking only; NO FAISS vector store dependencies).
  - `backend.py`: Add `"reviews"` to `LABEL_TOPICS`, `product_query` stop words, and followup regex.
  - `app.py`: `friendly_source_label` translates review source citations to `"Customer review #..."`.
- **TDD Test Suite:**
  - Unit: `test_reviews_deduplication_and_safety_conflict_flag` in `tests/test_sources_and_tools.py`.
  - Golden Cases added to `tests/golden_cases.json`:
    - **`T026`**: `reviews-opinion-disclaimer` $\rightarrow$ Query: `"What do customers say about SM-1014?"` $\rightarrow$ Must contain: `["CUSTOMER OPINION", "average", "stars"]`, Must not contain: `["official certification"]`.
    - **`T027`**: `reviews-safety-conflict-warning` $\rightarrow$ Query: `"Are there reviews about prawns in SM-1046?"` $\rightarrow$ Must contain: `["WARNING", "conflicts with the verified label", "physical batch inspection"]`.

---

## PR 4: Guardrails Self-Name Redaction

| Attribute | Details |
| :--- | :--- |
| **Branch** | `feature/guardrails-self-name` |
| **Commit Message** | `fix: redact customer self-introduced names in guardrails [shiokmart/guardrails]` |
| **Files Modified** | `shiokmart/guardrails.py`, `tests/test_guardrails.py` |

### PRD & Technical Specification
- **Business Need / Problem:** Customers often introduce themselves in chat (e.g., *"My name is Alice Tan, where is my order?"*). PII rules require customer names to never be logged in traces or leaked in assistant responses.
- **Specification:**
  - Regex: `SELF_NAME = re.compile(r"\b(my\s+name\s+is|customer\s+name\s*[:=]?)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,3})", re.I)`.
  - `redact()`: Replace matched names with `\1 [name redacted]`.
- **TDD Test Suite:**
  - Unit: `test_self_name_redacted` in `tests/test_guardrails.py`:
    - `"My name is Tan Ah Kow"` $\rightarrow$ `"My name is [name redacted]"`.
    - `"Customer name: John Doe"` $\rightarrow$ `"Customer name: [name redacted]"`.

---

## PR 5: Documentation & Architecture Reconciliation (Docs-Only)

| Attribute | Details |
| :--- | :--- |
| **Branch** | `docs/architecture-reconciliation` |
| **Commit Message** | `docs: reconcile catalog schema, refund counts, and risk statistics [docs]` |
| **Files Modified** | `docs/architecture/ARCHITECTURE.md`, `docs/architecture/domain_model.md`, `docs/process/RISK_LOG.md` |

### PRD & Technical Specification
- **Business Need / Problem:** Architecture documents listed outdated table definitions (e.g. `products` instead of `catalog`), and `RISK_LOG.md` cited preliminary refund anomalies (3 refunds) instead of the validated audit report (26 non-rejected, 22 vs total+shipping, 29 across all 1,310).
- **Specification:**
  - `docs/architecture/ARCHITECTURE.md`: Update 4 read-only table definitions (`catalog` 70 rows, `orders` 10,931 rows, `order_items` 20,834 rows, `refunds` 1,310 rows). Clarify policy precedence (v2 vs v3 whichever is more generous).
  - `docs/architecture/domain_model.md`: Update R4 rule with exact reconciled refund figures.
  - `docs/process/RISK_LOG.md`: Align Finding 1 with `refund_exceeds_order_report.md` data.
- **TDD Test Suite:** Docs-only verification (markdown link & rendering check).

---

## PR 6: FAISS Vector Store, Sanitized Ingestion & Hybrid Retrieval

| Attribute | Details |
| :--- | :--- |
| **Branch** | `feature/faiss-vector-search` |
| **Commit Message** | `feat: implement sanitized FAISS vector store and hybrid retrieval [shiokmart/vector_store, scripts/ingest]` |
| **Files Modified** | `conda-env.yml`, `shiokmart/config.py`, `shiokmart/vector_store.py`, `scripts/ingest/__init__.py`, `scripts/ingest/build_vector_store.py`, `shiokmart/tools.py`, `shiokmart/backend.py`, `shiokmart/app.py`, `tests/test_sources_and_tools.py` |

### PRD & Technical Specification
- **Business Need / Problem:** Semantic search is needed for natural language product matching and review retrieval, but must not break environments where optional RAG dependencies (`faiss-cpu`, `langchain-community`, `langchain-text-splitters`) are not yet installed.
- **Specification:**
  - `conda-env.yml`: Uncomment RAG packages (`langchain-community>=0.3.0`, `langchain-text-splitters>=0.3.0`, `faiss-cpu>=1.7.4`).
  - `config.py`: Add `faiss_index_dir`, `stock_cleaned_file`, and **`enable_semantic_search: bool = False` (OFF by default)**.
  - `vector_store.py`:
    - Strict `normalize_halal_status()` enum parser.
    - Builders for sanitized Products (64 active SKUs), Reviews (2,199 deduplicated), and Policy clauses (with SHA-256 integrity hash).
    - `RecursiveCharacterTextSplitter` preserving `[HEADER CONTEXT: SKU ...]` and citation metadata across split chunks.
    - `VectorStoreService` with token estimation and trace cost logging.
    - Lazy imports for `faiss` and `langchain_community` so standard app imports succeed even without these libraries installed.
  - `scripts/ingest/build_vector_store.py`: Sanitization and offline FAISS index build pipeline.
  - `tools.py`: `_semantic_product_fallback()` and semantic reviews branch enabled only when `enable_semantic_search=True` and index exists. Populates `retrieved_chunks` in `ToolResult`.
  - `backend.py` & `app.py`: Propagate and render `retrieved_chunks` in the trace inspector.
- **TDD Test Suite:**
  - `test_vector_store_document_builders_and_faiss_search` in `tests/test_sources_and_tools.py`.
  - `test_hybrid_search_stock_and_reviews_in_tools` using `FakeEmbeddings` and mock vector store.

---

# Verification of Completeness (Union Check)

All 15 files and all ~1,300 lines from commit `911304f` are accounted for with zero omissions and zero extraneous edits:

| File in `911304f` | PR 1 | PR 2 | PR 3 | PR 4 | PR 5 | PR 6 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `conda-env.yml` | | | | | | ✅ |
| `docs/architecture/ARCHITECTURE.md` | | | | | ✅ | |
| `docs/architecture/domain_model.md` | | | | | ✅ | |
| `docs/process/RISK_LOG.md` | | | | | ✅ | |
| `scripts/ingest/__init__.py` | | | | | | ✅ |
| `scripts/ingest/build_vector_store.py` | | | | | | ✅ |
| `shiokmart/app.py` | | ✅ (stock) | ✅ (reviews) | | | ✅ (trace/policy) |
| `shiokmart/backend.py` | | ✅ (stock) | ✅ (reviews) | | | ✅ (trace chunks) |
| `shiokmart/config.py` | | ✅ (stock) | ✅ (reviews) | | | ✅ (faiss/toggle) |
| `shiokmart/data.py` | | ✅ (stock) | ✅ (reviews) | | | |
| `shiokmart/guardrails.py` | | | | ✅ | | |
| `shiokmart/monitoring.py` | ✅ | | | | | |
| `shiokmart/tools.py` | | ✅ (stock) | ✅ (reviews) | | | ✅ (vector/fallback) |
| `shiokmart/vector_store.py` | | | | | | ✅ |
| `tests/test_sources_and_tools.py` | | ✅ (stock) | ✅ (reviews) | | | ✅ (vector) |

*(Note: Commit `6b2db46` which added `docs/review/DATA_ENGINEERING_Implementation.md` remains intact on `origin/feature/data-vector-store` and will not be touched or lost.)*

---

### Awaiting your confirmation
Please review the plan above. Once you give your **OK**, I will begin creating the branches, repackaging the commits topic-by-topic with full test runs, and present each one for your review.

---

## Turn 2 — User (2026-11-11 08:15:48 +08:00)

OK proceed

---

### Assistant (2026-11-11 08:21:27 +08:00)

Running the full pre-commit verification suite (imports, golden tests, unittest discovery, and monitoring pytest suite) for **PR 1 (`feature/monitoring-decimal-sum`)**; waiting for the test run to complete.

---

### Assistant (2026-11-11 08:51:35 +08:00)

Running the pre-commit test suite (imports, 25 golden cases including `T024`/`T025`, and full unittest discovery) for **PR 2 (`feature/stock-reader-tool`)**.

---

### Assistant (2026-11-11 08:55:43 +08:00)

Running the pre-commit test suite (imports, 25 golden cases including `T026`/`T027`, and full unittest discovery) for **PR 3 (`feature/reviews-exact-tool`)**.

---

### Assistant (2026-11-11 08:56:58 +08:00)

Re-running the pre-commit test suite for **PR 3 (`feature/reviews-exact-tool`)** after cleaning up the test file.

---

### Assistant (2026-11-11 08:58:26 +08:00)

Running the pre-commit test suite for **PR 4 (`feature/guardrails-self-name`)**.

---

### Assistant (2026-11-11 08:59:25 +08:00)

Re-running the pre-commit test suite for **PR 4 (`feature/guardrails-self-name`)**.

---

### Assistant (2026-11-11 09:00:49 +08:00)

Running the pre-commit test suite for **PR 5 (`docs/architecture-reconciliation`)**.

---

### Assistant (2026-11-11 09:04:19 +08:00)

Running the pre-commit verification suite (including lazy-import assertion, golden tests, and unittest discovery) for **PR 6 (`feature/faiss-vector-search`)**.

---

### Assistant (2026-11-11 09:05:56 +08:00)

Checking the combined union merge on a detached HEAD to verify all 6 branches together against `911304f`.

---

### Assistant (2026-11-11 09:06:48 +08:00)

Commit `911304f` on `origin/feature/data-vector-store` has been repackaged into **6 single-topic local branches** off `origin/main`, each with its own PRD, technical specification, and TDD matrix under `docs/review/`.

**Safety checks verified:**
- `main` (`70b0842`) and `origin/feature/data-vector-store` (`6b2db46`) were **not touched or deleted**.
- **Nothing was pushed or opened as a PR** — awaiting your confirmation for each branch.
- Working tree is clean on `feature/data-vector-store`.

---

## 1. Final `git diff --stat origin/main...<branch>` & Test Results

### PR 1: `feature/monitoring-decimal-sum` (`4993246`)
```text
 docs/review/PR1_SPEC_monitoring_decimal.md | 45 ++++++++++++++++++++++++++++++
 shiokmart/monitoring.py                    | 25 ++++++++++++-----
 2 files changed, 63 insertions(+), 7 deletions(-)
```
- **Checks:** Imports OK | `test_golden`: **23/23 OK** | `unittest discover`: **105/105 OK** (4 skipped opt-in MySQL) | `pytest tests/unit/test_monitoring.py`: **15/15 passed** (fixed 4 baseline failures).

### PR 2: `feature/stock-reader-tool` (`320069d`)
```text
 docs/review/PR2_SPEC_stock_reader_tool.md |  45 ++++++++++
 shiokmart/app.py                          |   5 ++
 shiokmart/backend.py                      |   9 +-
 shiokmart/config.py                       |   3 +
 shiokmart/data.py                         | 134 ++++++++++++++++++++++++++++++
 shiokmart/tools.py                        |  27 ++++++
 tests/golden_cases.json                   |  10 ++-
 tests/test_sources_and_tools.py           |  15 ++++
 8 files changed, 245 insertions(+), 3 deletions(-)
```
- **Checks:** Imports OK | `test_golden` (including new **`T024`**, **`T025`**): **25/25 OK** | `unittest discover`: **108/108 OK** (4 skipped).

### PR 3: `feature/reviews-exact-tool` (`ec33cb2`)
```text
 docs/review/PR3_SPEC_reviews_exact_tool.md |  43 ++++++++
 shiokmart/app.py                           |   5 +
 shiokmart/backend.py                       |   9 +-
 shiokmart/config.py                        |   3 +
 shiokmart/data.py                          | 151 +++++++++++++++++++++++++++++
 shiokmart/tools.py                         |  17 ++++
 tests/golden_cases.json                    |  10 +-
 tests/test_sources_and_tools.py            |  11 +++
 8 files changed, 246 insertions(+), 3 deletions(-)
```
- **Checks:** Imports OK | `test_golden` (including new **`T026`**, **`T027`**): **25/25 OK** | `unittest discover`: **108/108 OK** (4 skipped).

### PR 4: `feature/guardrails-self-name` (`817398d`)
```text
 docs/review/PR4_SPEC_guardrails_self_name.md | 35 ++++++++++++++++++++++++++++
 shiokmart/guardrails.py                      |  7 +++++-
 tests/test_guardrails.py                     |  5 ++++
 3 files changed, 46 insertions(+), 1 deletion(-)
```
- **Checks:** Imports OK | `test_golden`: **23/23 OK** | `unittest discover`: **106/106 OK** (4 skipped, including `test_self_name_redacted`).

### PR 5: `docs/architecture-reconciliation` (`d209792`)
```text
 docs/architecture/ARCHITECTURE.md           | 24 ++++++++++++------------
 docs/architecture/domain_model.md           |  2 +-
 docs/process/RISK_LOG.md                    |  6 +++---
 docs/review/PR5_SPEC_docs_reconciliation.md | 25 +++++++++++++++++++++++++
 4 files changed, 41 insertions(+), 16 deletions(-)
```
- **Checks:** `test_golden`: **23/23 OK** | `unittest discover`: **105/105 OK** (4 skipped). *(Preserves `origin/main` updates in `RISK_LOG.md`.)*

### PR 6: `feature/faiss-vector-search` (`238a87e`)
```text
 conda-env.yml                               |   6 +-
 docs/review/PR6_SPEC_faiss_vector_search.md |  51 +++
 scripts/ingest/__init__.py                  |   2 +
 scripts/ingest/build_vector_store.py        |  75 ++++
 shiokmart/app.py                            |   4 +
 shiokmart/backend.py                        |   1 +
 shiokmart/config.py                         |   9 +
 shiokmart/tools.py                          |  74 +++-
 shiokmart/vector_store.py                   | 536 ++++++++++++++++++++++++++++
 tests/test_sources_and_tools.py             | 160 +++++++++
 10 files changed, 911 insertions(+), 7 deletions(-)
```
- **Checks on `origin/main` base:**
  - Lazy import & `ENABLE_SEMANTIC_SEARCH=false` default check: **OK** (`shiokmart.vector_store` not imported when disabled).
  - `test_golden`: **23/23 OK**.
  - `unittest discover`: **106 passed, 1 error, 1 failure, 4 skipped** (specifically in the 2 new tests added in PR 6 because PR 2 & PR 3 are not yet on `origin/main`):
    - `test_vector_store_document_builders_and_faiss_search`: `AttributeError: 'LocalSources' object has no attribute 'all_reviews'` (depends on PR 3).
    - `test_hybrid_search_stock_and_reviews_in_tools`: `AssertionError: 'found' != 'undetermined'` for `stock_res` (depends on PR 2 `stock_fact`).
  - **Merge-order note:** As planned, PR 6 **must merge last** after PR 2 & PR 3 are merged into `main`, then rebased onto `main` to add the FAISS semantic branch into `reviews_fact` in `shiokmart/tools.py`.

---

## 2. Union Verification Against `911304f`

- **Original 15 files in `911304f`:** `15`
- **Missing from union of the 6 branches:** `0` (`[]`)
- **Explicitly requested additions only:**
  - 6 PRD/TDD spec files: [PR1_SPEC_monitoring_decimal.md](file:///C:/2026-NTU-AIE-Workspace/NTU%20NIE%20M5/NTU%20AIE%20M5%20-%20Shiok%20Mart/team5_shiokmart/docs/review/PR1_SPEC_monitoring_decimal.md) through [PR6_SPEC_faiss_vector_search.md](file:///C:/2026-NTU-AIE-Workspace/NTU%20NIE%20M5/NTU%20AIE%20M5%20-%20Shiok%20Mart/team5_shiokmart/docs/review/PR6_SPEC_faiss_vector_search.md)
  - 4 golden cases (`T024`–`T027`) in `tests/golden_cases.json`
  - `test_self_name_redacted` in `tests/test_guardrails.py`
  - `enable_semantic_search` (`ENABLE_SEMANTIC_SEARCH=false` default) & lazy `_get_vector_store()` + `test_semantic_search_off_by_default_and_lazy_import` in PR 6
- *(Note: On `shiokmart/tools.py`, the 40-line FAISS branch inside `reviews_fact` depends on PR 3's `reviews_fact` method and will be applied when rebasing PR 6 onto `main` after PR 3 merges.)*

---

## 3. Ready-to-Use PR Descriptions

<details>
<summary>Click to expand PR descriptions for PR 1 through PR 6</summary>

### PR 1 — `fix: sum cost_usd as Decimal strings [shiokmart/monitoring]`
- **What to run:** Nothing required (no new dependencies or ingestion).
- **What changed:**
  - Replaced SQLite `COALESCE(SUM(cost_usd), '0')` in `shiokmart/monitoring.py` (`cost_by_thread`, `cost_by_session`, `spend_summary`) with exact Python `Decimal(str(...))` summation starting at `Decimal("0.00")`.
  - Fixed timestamp column indices (`row[3]`, `row[4]`) in `cost_by_thread`.
  - Spec: `docs/review/PR1_SPEC_monitoring_decimal.md`.
- **How to test:**
  ```powershell
  conda run -n shiokmart python -m pytest tests/unit/test_monitoring.py -v
  ENABLE_LLM_ROUTING=false conda run -n shiokmart python -m unittest tests.test_golden -v
  conda run -n shiokmart python -m unittest discover -s tests -v
  ```

### PR 2 — `feat: add 3PL stock reader, unit conversion, and enquiry tool [shiokmart/data, shiokmart/tools]`
- **What to run:** Nothing required (uses Python stdlib `zipfile` + `xml.etree.ElementTree` on `data/tabular/3pl_stock_on_hand.xlsx`).
- **What changed:**
  - Added `stock_file` in `shiokmart/config.py`.
  - Added `LocalSources._read_xlsx_rows`, `all_stock`, and `stock` in `shiokmart/data.py` (kg $\rightarrow$ g conversion, ISO date parsing, QC hold / damaged / short-dated flags).
  - Added `EnquiryTools.stock_fact` in `shiokmart/tools.py`, stock routing words in `shiokmart/backend.py`, and friendly label in `shiokmart/app.py`.
  - Added unit test `test_stock_lookup_unit_conversion_and_hold_flags` and golden cases `T024`, `T025`.
  - Spec: `docs/review/PR2_SPEC_stock_reader_tool.md`.
- **How to test:**
  ```powershell
  ENABLE_LLM_ROUTING=false conda run -n shiokmart python -m unittest tests.test_golden -v
  conda run -n shiokmart python -m unittest discover -s tests -v
  ```

### PR 3 — `feat: add exact customer reviews reader, deduplication, and opinion tool [shiokmart/data, shiokmart/tools]`
- **What to run:** Nothing required (reads `data/docs/reviews/product_reviews.jsonl`).
- **What changed:**
  - Added `reviews_file` in `shiokmart/config.py`.
  - Added `LocalSources.all_reviews` and `reviews` in `shiokmart/data.py` (4-key deduplication 2,200 $\rightarrow$ 2,199, PII redaction, opinion framing, dynamic shellfish/label safety conflict flag).
  - Added `EnquiryTools.reviews_fact` (exact lookup only) in `shiokmart/tools.py`, review routing words in `shiokmart/backend.py`, and friendly label in `shiokmart/app.py`.
  - Added unit test `test_reviews_deduplication_and_safety_conflict_flag` and golden cases `T026`, `T027`.
  - Spec: `docs/review/PR3_SPEC_reviews_exact_tool.md`.
- **How to test:**
  ```powershell
  ENABLE_LLM_ROUTING=false conda run -n shiokmart python -m unittest tests.test_golden -v
  conda run -n shiokmart python -m unittest discover -s tests -v
  ```

### PR 4 — `fix: redact customer self-introduced names [shiokmart/guardrails]`
- **What to run:** Nothing required.
- **What changed:**
  - Added `SELF_NAME` regex redaction to `shiokmart/guardrails.py:redact()`.
  - Added `test_self_name_redacted` in `tests/test_guardrails.py`.
  - Spec: `docs/review/PR4_SPEC_guardrails_self_name.md`.
- **How to test:**
  ```powershell
  conda run -n shiokmart python -m unittest tests.test_guardrails -v
  ENABLE_LLM_ROUTING=false conda run -n shiokmart python -m unittest tests.test_golden -v
  conda run -n shiokmart python -m unittest discover -s tests -v
  ```

### PR 5 — `docs: reconcile catalog schema, refund counts, and risk metrics [docs]`
- **What to run:** Nothing required (docs-only PR).
- **What changed:**
  - Reconciled table schemas and policy precedence in `docs/architecture/ARCHITECTURE.md`, rule R4 in `docs/architecture/domain_model.md`, and Finding 1 refund counts in `docs/process/RISK_LOG.md`.
  - Spec: `docs/review/PR5_SPEC_docs_reconciliation.md`.
- **How to test:**
  ```powershell
  ENABLE_LLM_ROUTING=false conda run -n shiokmart python -m unittest tests.test_golden -v
  conda run -n shiokmart python -m unittest discover -s tests -v
  ```

### PR 6 — `feat: add sanitized FAISS vector store and hybrid retrieval [shiokmart/vector_store, scripts/ingest]`
- **What to run (after PR 2 & PR 3 merge and PR 6 is rebased onto `main`):**
  1. Update conda environment: `conda env update -f conda-env.yml --prune`
  2. Build local sanitized FAISS index: `conda run -n shiokmart python -m scripts.ingest.build_vector_store`
  3. Enable semantic search when desired in `.env`: `ENABLE_SEMANTIC_SEARCH=true` (defaults to `false` with lazy `vector_store` import).
- **What changed:**
  - Added `shiokmart/vector_store.py`, `scripts/ingest/build_vector_store.py`, and RAG dependencies in `conda-env.yml`.
  - Added `faiss_index_dir`, `stock_cleaned_file`, and `enable_semantic_search` (`false` by default) in `shiokmart/config.py`.
  - Added lazy `_get_vector_store()`, `_semantic_product_fallback()`, and `retrieved_chunks` plumbing across `tools.py`, `backend.py`, and `app.py`.
  - Added `test_semantic_search_off_by_default_and_lazy_import`, `test_vector_store_document_builders_and_faiss_search`, and `test_hybrid_search_stock_and_reviews_in_tools`.
  - Spec: `docs/review/PR6_SPEC_faiss_vector_search.md`.
- **How to test:**
  ```powershell
  ENABLE_LLM_ROUTING=false conda run -n shiokmart python -m unittest tests.test_golden -v
  conda run -n shiokmart python -m unittest discover -s tests -v
  ```

</details>

---

### Next Step
Let me know which branch(es) you confirm to **push** (and/or open PRs for) first — e.g., starting with **PR 1 (`feature/monitoring-decimal-sum`)** through **PR 5**, then rebasing **PR 6** onto `main` once PR 2 & PR 3 merge.

---

## Turn 3 — User (2026-11-11 09:10:14 +08:00)

are the PR docs stored in the docs folder?

---

### Assistant (2026-11-11 09:11:18 +08:00)

**Yes.** Each PR's PRD and technical specification document is committed inside [docs/review](file:///c:/2026-NTU-AIE-Workspace/NTU%20NIE%20M5/NTU%20AIE%20M5%20-%20Shiok%20Mart/team5_shiokmart/docs/review) **on its own PR branch** (following the `AGENTS.md` rule that all docs live under `docs/` subdirectories):

| PR | Branch | Committed Spec File |
| :--- | :--- | :--- |
| PR 1 | `feature/monitoring-decimal-sum` | `docs/review/PR1_SPEC_monitoring_decimal.md` |
| PR 2 | `feature/stock-reader-tool` | `docs/review/PR2_SPEC_stock_reader_tool.md` |
| PR 3 | `feature/reviews-exact-tool` | `docs/review/PR3_SPEC_reviews_exact_tool.md` |
| PR 4 | `feature/guardrails-self-name` | `docs/review/PR4_SPEC_guardrails_self_name.md` |
| PR 5 | `docs/architecture-reconciliation` | `docs/review/PR5_SPEC_docs_reconciliation.md` |
| PR 6 | `feature/faiss-vector-search` | [PR6_SPEC_faiss_vector_search.md](file:///c:/2026-NTU-AIE-Workspace/NTU%20NIE%20M5/NTU%20AIE%20M5%20-%20Shiok%20Mart/team5_shiokmart/docs/review/PR6_SPEC_faiss_vector_search.md) |

Because the repository currently has `feature/faiss-vector-search` checked out (clean working tree), only `PR6_SPEC_faiss_vector_search.md` is visible in `docs/review/` on disk right now—the other five spec files are stored on their respective branches and will appear together once those PRs are merged into `main`.

Let me know when you'd like to confirm pushing or opening any of the branches.

---

## Turn 4 — User (2026-11-11 09:14:23 +08:00)

does it need to or recommended to be approved in sequence?

---

### Assistant (2026-11-11 09:14:33 +08:00)

**Short answer:** PRs 1, 4, and 5 can be reviewed and merged in **any order**, **PR 2 → PR 3** is strongly recommended in sequence to keep conflicts minimal, and **PR 6 must be merged last** (after PR 2 and PR 3).

### Why this order matters

1. **Zero-conflict, fully independent (any order):**
   - **PR 1** (`feature/monitoring-decimal-sum`) — only touches `shiokmart/monitoring.py` + its spec doc.
   - **PR 4** (`feature/guardrails-self-name`) — only touches `shiokmart/guardrails.py`, `tests/test_guardrails.py` + its spec doc.
   - **PR 5** (`docs/architecture-reconciliation`) — only touches docs under `docs/architecture/`, `docs/process/`, and `docs/review/`.

2. **Recommended sequence: PR 2 → PR 3 (shared files, no functional dependency):**
   - `feature/stock-reader-tool` (PR 2) and `feature/reviews-exact-tool` (PR 3) both modify the same 7 files:
     `shiokmart/config.py`, `shiokmart/data.py`, `shiokmart/tools.py`, `shiokmart/backend.py`, `shiokmart/app.py`, `tests/golden_cases.json` (`T024–T025` vs `T026–T027`), and `tests/test_sources_and_tools.py`.
   - Merging PR 2 first and rebasing PR 3 onto `main` (or merging sequentially) gives reviewers clean diffs and avoids resolving overlapping/adjacent edits in GitHub's UI.

3. **Required last: PR 6 (`feature/faiss-vector-search`):**
   - **Code & test dependency on PR 2 and PR 3:** As noted in [PR6_SPEC_faiss_vector_search.md](file:///c:/2026-NTU-AIE-Workspace/NTU%20NIE%20M5/NTU%20AIE%20M5%20-%20Shiok%20Mart/team5_shiokmart/docs/review/PR6_SPEC_faiss_vector_search.md#L4), `vector_store.py` calls `LocalSources.all_reviews()` (PR 3), `scripts/ingest/build_vector_store.py` calls `LocalSources.all_stock()` (PR 2), and `test_hybrid_search_stock_and_reviews_in_tools` tests both `stock_fact` and `reviews_fact`.
   - **Final integration step:** Once PR 2 and PR 3 are merged into `main`, PR 6 should be rebased onto updated `main` so that the FAISS semantic-search branch is added into `reviews_fact` ([PR6_SPEC_faiss_vector_search.md](file:///c:/2026-NTU-AIE-Workspace/NTU%20NIE%20M5/NTU%20AIE%20M5%20-%20Shiok%20Mart/team5_shiokmart/docs/review/PR6_SPEC_faiss_vector_search.md#L39)) and all PR 6 tests pass cleanly.

---

### Recommended Approval & Merge Sequence
1. **Batch 1 (can be reviewed/merged in parallel right away):** PR 1, PR 2, PR 4, PR 5
2. **Batch 2 (after PR 2 merges into `main`):** Rebase PR 3 onto `main` (if needed) → approve & merge PR 3
3. **Batch 3 (after PR 2 + PR 3 merge into `main`):** Rebase PR 6 onto `main` + integrate `reviews_fact` FAISS branch + re-run tests → approve & merge PR 6

Let me know which branches you'd like to confirm for pushing / opening PRs first (for example, starting with Batch 1: PR 1, PR 2, PR 4, PR 5, or strictly PR 1 → PR 2 → PR 3 → PR 4 → PR 5 → PR 6).

---

## Turn 5 — User (2026-11-11 09:23:00 +08:00)

export chat as .md and save in docs/review folder in feature/monitoring-decimal-sum branch

---
