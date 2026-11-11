# PR 1 Specification: Decimal Cost-Summing Fix in Monitoring

**Branch:** `feature/monitoring-decimal-sum`  
**Target Base:** `origin/main`  
**Scope:** `shiokmart/monitoring.py`, `tests/unit/test_monitoring.py`

---

## 1. Product Requirements Document (PRD)

### Problem Statement
`shiokmart/monitoring.py` stores `cost_usd` values as strings in SQLite (`requests` and `llm_calls` tables), but `cost_by_thread()` and `cost_by_session()` aggregated them using SQLite `COALESCE(SUM(cost_usd), '0')`, which casts text to IEEE-754 floating-point numbers. This caused floating-point drift (e.g., `"0.50" + "0.30"` returning `"0.8000000000000000444089209850"` instead of `"0.80"`) and inconsistent zero formatting (`"0"` vs `"0.00"`).

### User Stories & Acceptance Criteria
1. **As a Team Lead reviewing API spend**, I want thread, session, and total spend summaries to use exact `Decimal` arithmetic so reported costs never exhibit IEEE-754 rounding drift.
   - **Given** a thread with costs `"0.50"` and `"0.30"`, **When** `cost_by_thread()` is called, **Then** `cost_usd` equals `"0.80"`.
   - **Given** an empty or zero-cost database, **When** `cost_by_thread()`, `cost_by_session()`, or `spend_summary()` is called, **Then** `cost_usd` equals `"0.00"`.

---

## 2. Technical Specification

### Modified Functions (`shiokmart/monitoring.py`)
1. `cost_by_thread(thread_id)`:
   - Fetch token counts and timestamps in one query without SQL `SUM(cost_usd)`.
   - Fetch raw `cost_usd` rows (`WHERE thread_id = ? AND cost_usd IS NOT NULL AND cost_usd != ''`).
   - Sum with `sum((Decimal(str(r[0])) for r in cost_rows), Decimal("0.00"))`.
   - Adjust tuple indices for `first_request_at` (`row[3]`) and `last_request_at` (`row[4]`).
2. `cost_by_session(session_id)`:
   - Fetch raw `cost_usd` rows separately from token sums and sum with `Decimal("0.00")` base.
3. `spend_summary()`:
   - Convert `call[2]` with `Decimal(str(call[2]))` and use `Decimal("0.00")` as sum start.

---

## 3. TDD Traceability Matrix

| Requirement | Test File & Case | Pre-Fix Result | Post-Fix Result |
| :--- | :--- | :--- | :--- |
| Exact Decimal sum per thread | `tests/unit/test_monitoring.py::test_cost_by_thread_with_data` | FAIL (`0.8000... != 0.80`) | PASS |
| Zero-cost formatting per thread | `tests/unit/test_monitoring.py::test_cost_by_thread_no_data` | FAIL (`0 != 0.00`) | PASS |
| Exact Decimal sum per session | `tests/unit/test_monitoring.py::test_cost_by_session_all_time` | FAIL (`1.5 != 1.50`) | PASS |
| Zero-cost formatting in summary | `tests/unit/test_monitoring.py::test_spend_summary_no_data` | FAIL (`0 != 0.00`) | PASS |
| All-time LLM call summation | `tests/unit/test_monitoring.py::test_spend_summary_with_data` | PASS | PASS |

