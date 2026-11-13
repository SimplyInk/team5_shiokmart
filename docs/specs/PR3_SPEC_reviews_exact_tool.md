# PR 3 Specification: Customer Reviews Reader & Exact Lookup Tool

**Branch:** `feature/reviews-exact-tool`  
**Target Base:** `origin/main`  
**Scope:** `shiokmart/config.py`, `shiokmart/data.py`, `shiokmart/tools.py`, `shiokmart/backend.py`, `shiokmart/app.py`, `tests/test_sources_and_tools.py`, `tests/golden_cases.json`

---

## 1. Product Requirements Document (PRD)

### Problem Statement
Customers ask about product reviews, ratings, and complaints (`data/docs/reviews/product_reviews.jsonl`). Raw reviews contain exact duplicate entries across channels, potential customer PII, and high-severity safety claims (e.g., a customer alleging undeclared prawn/shellfish in `SM-1046`) that conflict with verified product labels. Reviews must never be treated as official certification or allergen truth.

### User Stories & Acceptance Criteria
1. **As a Customer**, I want to read verified customer opinions and average ratings for a product, clearly framed as opinions rather than official certification.
   - **Given** `product_reviews.jsonl` has 2,200 raw lines with 1 exact 4-key duplicate (`review_id` 60589 & 62060 on `SM-1064`), **When** `all_reviews()` runs, **Then** exactly 2,199 deduplicated reviews are returned with PII scrubbed via `redact()`.
2. **As a Safety & Compliance Reviewer**, I want reviews mentioning prawn/shellfish not listed on the verified label to surface an explicit escalation warning.
   - **Given** `SM-1046` review `60018` mentions prawn/shellfish when the verified label does not, **When** `reviews()` runs, **Then** `has_safety_conflict=True` and a `WARNING` to escalate for physical batch inspection is appended.

---

## 2. Technical Specification

- **`shiokmart/config.py`**: `reviews_file` defaulting to `data/docs/reviews/product_reviews.jsonl` via `REVIEWS_JSONL`.
- **`shiokmart/data.py`**:
  - `LocalSources.all_reviews()`: Reads JSONL, deduplicates on `(review, channel, date, sku)`, redacts PII via `shiokmart.guardrails.redact`, marks generic repeats ($>5$ occurrences), and cross-checks shellfish claims against `label_checked.json`.
  - `LocalSources.reviews(sku, query, limit)`: Exact keyword scoring + safety conflict priority boost, returning `[CUSTOMER OPINION - NOT OFFICIAL CERTIFICATION OR ALLERGEN FACT]` framed entries with `review_id` citations.
- **`shiokmart/tools.py`**:
  - `EnquiryTools.reviews_fact(row, query)` (EXACT lookup only; no FAISS vector dependency).
  - `product_enquiry_tool`: Dispatches `topic == "reviews"` to `reviews_fact(row, query)`.
- **`shiokmart/backend.py`**: Adds `"reviews"` to `LABEL_TOPICS`, `product_query` stop words, and `followup` route regex.
- **`shiokmart/app.py`**: Updates `friendly_source_label()` to format `Customer review #<id>`.

---

## 3. TDD Traceability Matrix

| Requirement | Test File & Case | Type |
| :--- | :--- | :--- |
| 4-key deduplication (2,200 $\rightarrow$ 2,199) & safety flag | `tests/test_sources_and_tools.py::test_reviews_deduplication_and_safety_conflict_flag` | Unit |
| Opinion framing & star rating citation | `tests/golden_cases.json` (`T026`) | Golden E2E |
| Safety conflict warning on `SM-1046` | `tests/golden_cases.json` (`T027`) | Golden E2E |

