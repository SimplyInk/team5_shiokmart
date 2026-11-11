# PR 5 Specification: Documentation & Architecture Reconciliation

**Branch:** `docs/architecture-reconciliation`  
**Target Base:** `origin/main`  
**Scope:** `docs/architecture/ARCHITECTURE.md`, `docs/architecture/domain_model.md`, `docs/process/RISK_LOG.md` (docs-only PR)

---

## 1. Product Requirements Document (PRD)

### Problem Statement
`ARCHITECTURE.md`, `domain_model.md`, and `RISK_LOG.md` contained outdated SQL schema names (`products` instead of `catalog`, wrong column names/row counts) and preliminary refund anomaly counts (`3 refunds`) that disagreed with the verified data audit (`docs/data/refund_exceeds_order_report.md`).

### User Stories & Acceptance Criteria
1. **As a Judge or Reviewer**, I want architecture and risk documentation to match the actual MySQL schema and validated audit numbers so there are no contradictions across docs.
   - `ARCHITECTURE.md` accurately lists `catalog` (70 rows), `orders` (10,931 rows), `order_items` (20,834 rows), `refunds` (1,310 rows), and policy precedence (whichever of v2 or v3 is more generous).
   - `domain_model.md` R4 and `RISK_LOG.md` Finding 1 match the exact counts in `refund_exceeds_order_report.md` (26 non-rejected vs `order_total`, 22 vs `order_total + shipping_fee`, 29 across all 1,310).

---

## 2. Verification Plan
- Docs-only PR: zero production code changes.
- Verify all relative doc links (`../data/data_quality_report.md`, `../data/refund_exceeds_order_report.md`) resolve to existing files in `docs/data/`.
- Run full test suite as regression gate.

