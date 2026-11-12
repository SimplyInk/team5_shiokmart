# PR 4 Specification: Guardrails Self-Name Redaction

**Branch:** `feature/guardrails-self-name`  
**Target Base:** `origin/main`  
**Scope:** `shiokmart/guardrails.py`, `tests/test_guardrails.py`

---

## 1. Product Requirements Document (PRD)

### Problem Statement
Customers frequently introduce themselves by name in chat messages or support notes (e.g., `"My name is Alice Tan"` or `"Customer name: John Doe"`). While phone numbers and emails were scrubbed by `guardrails.redact()`, self-introduced customer names could leak into logs or responses.

### User Stories & Acceptance Criteria
1. **As a Privacy & Security Lead**, I want self-introduced customer names redacted deterministically in `redact()` so customer PII never enters prompts, answers, or trace logs.
   - **Given** input `"My name is Alice Tan"`, **When** `redact()` runs, **Then** it returns `"My name is [name redacted]"`.
   - **Given** input `"Customer name: John Doe"`, **When** `redact()` runs, **Then** it returns `"Customer name: [name redacted]"`.

---

## 2. Technical Specification

- **`shiokmart/guardrails.py`**:
  - Pattern: `SELF_NAME = re.compile(r"\b((?i:my\s+name\s+is|customer\s+name\s*[:=]?))\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,3})")`
  - `redact(text)`: Chains `SELF_NAME.sub(lambda match: f"{match.group(1)} [name redacted]", text)` after `PHONE` and `EMAIL` redaction.

---

## 3. TDD Traceability Matrix

| Requirement | Test File & Case | Type |
| :--- | :--- | :--- |
| Redact `"My name is <Name>"` & `"Customer name: <Name>"` | `tests/test_guardrails.py::test_self_name_redacted` | Unit |
| Preserve SKUs & identifiers | `tests/test_guardrails.py::test_identifier_preserved` | Unit |

