# Chat Export — Ship-Readiness Evaluation Matrix & Eval Suite (team5_shiokmart)

- **Conversation ID:** `a3141b37-1e08-410c-b199-475e23f310a4`
- **Exported At:** `2026-11-11 10:32 +08:00`
- **Repository:** `team5_shiokmart`
- **Scope:** Defining a Go / No-Go ship-readiness evaluation matrix and detailed 42-case eval suite grounded in `CLIENT_BRIEF.md`, `HARNESS_CHECKLIST.md`, `source-rules.md`, `ISSUE_LOG.md`, `RISK_LOG.md`, and the current `shiokmart/` + `tests/` codebase.

---

## Turn 1 — User (`2026-11-11 10:21:37 +08:00`)

Create an evaluation matrix to determine if the agent is ready to ship.
Define a detailed set of evals are needed for this project

*(Attached image excerpt on evals as a shared language across technical and domain teams, and using structured prompt/evaluation checks—as at Lyft—to catch contradictory instructions and incomplete conversation paths before reaching production.)*

---

### Assistant (`2026-11-11 10:24:18 +08:00`)

I created the ship-readiness evaluation matrix and detailed eval suite in `Evaluation_Matrix.md` (saved to [`docs/project-brief/Evaluation_Matrix.md`](Evaluation_Matrix.md)), covering **10 release gates (`G-01`–`G-10`)**, an audit of blind spots in the existing 23-case test suite, and **42 targeted evals** across pre-flight data checks, domain/policy traps (`T024`–`T032`), live LLM routing + FAISS semantic search, multi-turn conversation paths, adversarial PDPA/guardrails, fault injection, and latency/cost SLAs.

#### Key Contradictions & Decisions Needed Before Implementing the Evals

Reviewing the codebase alongside [`docs/data/source-rules.md`](../data/source-rules.md) and [`docs/process/ISSUE_LOG.md`](../process/ISSUE_LOG.md) surfaced five mismatches that directly affect pass/fail thresholds:

1. **Silent Golden-Suite Skip (`ISS-001`):** `Settings.label_checked_file` (`shiokmart/config.py`) and `.env.example` default to `outputs/label_checked.json`, while the checked file lives at `data/images/product_labels/.vlm-gpt-4o-mini/label_checked.json`—causing `GoldenCases.setUpClass` (`tests/test_golden.py`) to `SkipTest`. Should we enforce hard-fail on missing data files in `E-PRE-01`?
2. **Unverified Halal Flags (`ISS-002`):** `LocalSources.label` (`shiokmart/data.py`) accepts any row with `verified: true`, even though all 64 rows are marked `true` while 36 are flagged in `.review/review_queue.json` (28 on halal, including `SM-1001`, `SM-1017`, `SM-1021`). Confirm whether `T028` / `E-PRE-02` should require "pending verification" until those spot-checks are closed.
3. **Returns Policy Rule (`T024`):** `CLIENT_BRIEF.md` requires honouring the more generous 14-day window (`v2` vs `v3`), whereas `ARCHITECTURE.md` states "uses latest" and `EnquiryTools.refund_enquiry_tool` (`shiokmart/tools.py`) currently always returns `outcome="undetermined"` on delivered orders. Confirm the intended behavior for `T024`.
4. **Tool vs. Test Drift:** `test_hybrid_search_stock_and_reviews_in_tools` (`tests/test_sources_and_tools.py`) invokes `product_enquiry_tool(..., read_label="stock")` and `read_label="reviews"`, but `shiokmart/tools.py` only defines `halal`, `expiry`, `ingredients`, and `storage` in `LABEL_FACTS`. Confirm whether `stock`/`reviews` routing should be wired in `tools.py`.
5. **Missing NRIC Redaction (`E-SEC-02`):** `PDR_DELIVERY_REVIEW.md` states Singapore NRIC regex filtering is active in `guardrails.py`, but `redact` (`shiokmart/guardrails.py`) currently masks only `PHONE` and `EMAIL`.

Let me know which of these decisions you'd like locked in, and whether you want me to commit the matrix under `docs/review/` and implement `T024`–`T032` and the new eval suites into `tests/`.

---

## Turn 2 — User (`2026-11-11 10:30:19 +08:00`)

Remain markdown file to 'Evaluation_Matrix'
	Transfer and save into docs/project-brief folder
	
	export transcript as markdown and 
	With filename the same filename as the PRD with '-chat' appended.
Directly commit and merge into main branch

---

### Assistant (`2026-11-11 10:32 +08:00`)

- Saved the ship-readiness evaluation matrix and detailed eval suite as [`docs/project-brief/Evaluation_Matrix.md`](Evaluation_Matrix.md) with repository-relative links.
- Exported this conversation transcript as [`docs/project-brief/Evaluation_Matrix-chat.md`](Evaluation_Matrix-chat.md).
- Updated [`docs/INDEX.md`](../INDEX.md) to register both new documents under Demo Preparation & Gate Reviews.
- Committed the changes and merged into `main`.
