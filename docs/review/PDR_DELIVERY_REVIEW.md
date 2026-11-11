# Preliminary Design Review (PDR) & Stage-Gate Transition Report

**Project:** ShiokMart Customer Service AI Assist (Team 5)  
**Milestone:** Stage-Gate 2 ➔ 3 Transition (Integration Baseline to Demo Hardening)  
**Review Date:** 2026-11-10  
**Target Delivery / Demo Day:** 2026-11-21  
**Standard:** IEEE 15288 / DoD Preliminary Design Review (PDR) Standards & PMBOK 7th Ed  
**Review Board:** Product Owner, Tech Lead, Data Engineer, Agent Developer  

---

## 1. Executive Summary & Purpose

The **Preliminary Design Review (PDR)** provides formal verification that the technical architecture, data processing pipelines, and agentic orchestration framework satisfy all functional requirements of the [Client Brief](../project-brief/CLIENT_BRIEF.md) and grading requirements of the [Harness Checklist](../project-brief/HARNESS_CHECKLIST.md).

This gate review establishes the **frozen design baseline** prior to entering the Week 3 final hardening sprint, dress rehearsals, and adversarial evaluation.

### Overall PDR Determination: 🟢 CONDITIONAL GO
* **Architecture Feasibility:** Confirmed. 5-layer modular architecture is operational.
* **Retrieval & Ingestion:** Confirmed across SQL, scanned label images, and tabular data.
* **Harness Compliance:** 6 of 8 criteria fully met with evidence; 2 in active completion (adversarial eval suite and graceful degradation refinement).
* **Conditions for Full Gate Approval:**
  1. Remediation of P1 blocker **ISS-001** (config file path realignment) by 2026-11-12.
  2. Completion of the 36 label spot-checks (**ISS-002**) to guarantee zero false-positive halal answers by 2026-11-14.
  3. Execution of full 23-case golden eval suite (`tests/test_golden.py`) in CI/CD.

---

## 2. Requirements Traceability Matrix (RTM)

The RTM establishes bidirectional traceability from grading requirements to architectural components, code implementations, and automated test cases.

| Req ID | Harness Requirement | Architecture Component | Implementation File(s) | Verification Evidence / Eval Cases | Gate Status |
|:---:|:---|:---|:---|:---|:---:|
| **REQ-01** | **Grounding:** Every fact computed via tool call at query time | Tool Execution Layer (Layer 3) | `shiokmart/tools.py`<br>`shiokmart/data.py` | Golden Cases T010, T011, T022;<br>[evidence](../review/checkpoint2/01-cited-halal-label.png) | ✅ PASS |
| **REQ-02** | **Citations:** Source table, file, or image cited; conflicts highlighted | Data Provenance & ToolResult | `shiokmart/tools.py`<br>`docs/data/source-rules.md` | Golden Cases T001, T002, T004, T016;<br>[evidence](../review/checkpoint2/04-sql-sourced-order.png) | ✅ PASS |
| **REQ-03** | **Guardrails in Code:** PII, prompt injections, and scope refused deterministically | Security & Guardrail Filter (Layer 2) | `shiokmart/guardrails.py` | `tests/test_guardrails.py`;<br>Golden Cases T012, T013, T014, T020 | ✅ PASS |
| **REQ-04** | **Error Handling:** Honest degradation without hallucinations | Fault-Tolerant Tool Handlers | `shiokmart/tools.py`<br>`shiokmart/backend.py` | Golden Cases T005, T006, T015;<br>SQLAlchemy pool retries | 🟡 CONDITIONAL |
| **REQ-05** | **State Persistence:** Multi-turn context survives crashes/restarts | LangGraph State Graph (Layer 4) | `shiokmart/backend.py` | `tests/test_conversation.py`;<br>`SqliteSaver` checkpointer | ✅ PASS |
| **REQ-06** | **Human-in-the-Loop:** High-stakes actions gated or explicitly out-of-scope | Read-Only Architectural Constraint | `docs/decisions/DECISIONS.md` (ADR-001) | Read-only commerce connection;<br>Rejection of write queries (T014) | ✅ PASS |
| **REQ-07** | **Observability:** Token usage, request latency, and budget tracking | Monitoring & Tracing Subsystem | `shiokmart/monitoring.py`<br>`docs/monitoring/spend_log.md` | `tests/unit/test_monitoring.py`;<br>[evidence](../review/checkpoint2/03-spend-log.png) | ✅ PASS |
| **REQ-08** | **Evals Suite:** $\ge 20$ test cases with normal, trap, and refusal queries | Golden Case Test Harness | `tests/test_golden.py`<br>`tests/golden_cases.json` | 23 automated golden cases committed (5 normal, 11 trap, 7 refusal) | ✅ PASS |

---

## 3. Harness Criteria Assessment & Evidence Review

### Criterion 1: Grounding (No LLM Memory Hallucinations)
* **Assessment:** Pass.
* **Mechanism:** Every response is synthesized exclusively from runtime `ToolResult` payloads. The LLM prompt operates as a router (`shiokmart/intent.py`) and synthesis formatter, with zero system prompt catalog dumping.
* **Evidence:** [checkpoint2/01-cited-halal-label.png](../review/checkpoint2/01-cited-halal-label.png) shows real-time extraction from physical image label.

### Criterion 2: Citations & Conflict Resolution
* **Assessment:** Pass.
* **Mechanism:** `ToolResult` enforces structured `sources` metadata. When sources disagree (e.g. Courier CSV vs. SQL Order status on Order 100208, or catalogue ambient vs. label frozen on SMX-612), the response explicitly reports the conflict.
* **Evidence:** Documented in [source-rules.md](../data/source-rules.md) and tested via Golden Cases T002, T004, and T016.

### Criterion 3: Guardrails in Deterministic Code
* **Assessment:** Pass.
* **Mechanism:** PII extraction patterns (Singapore NRIC, phone numbers, email addresses) and system prompt override attempts are intercepted via deterministic regex filters in `shiokmart/guardrails.py` prior to reaching the model.
* **Evidence:** `tests/test_guardrails.py` verifies refusal of prompt injections and order write mutations without invoking external LLM tokens.

### Criterion 4: Honest Degradation & Error Handling
* **Assessment:** Conditional Pass.
* **Current Status:** If MySQL drops or label data is inaccessible, deterministic fallback catches the exception and returns *"Service temporarily unavailable"*.
* **Pending Action:** Verify that missing image files or corrupt OCR tables do not bubble up unhandled exceptions to the Streamlit UI. Tracked in [ISSUE_LOG.md](../process/ISSUE_LOG.md) under ISS-001.

### Criterion 5: Conversation State Across Crashes
* **Assessment:** Pass.
* **Mechanism:** `langgraph.checkpoint.sqlite.SqliteSaver` commits conversational state to `outputs/traces.sqlite` after every interaction turn.
* **Evidence:** `tests/test_conversation.py` verifies thread continuity and context recovery after process restart.

### Criterion 6: Human-in-the-Loop & High-Stakes Actions
* **Assessment:** Pass.
* **Mechanism:** Per Architecture Decision Record **ADR-001**, the agent is engineered as strictly **read-only**. It cannot execute database writes, cancel orders, or process financial refunds. Real-world actions require customer support escalation.
* **Evidence:** Validated in `docs/decisions/DECISIONS.md`.

### Criterion 7: Observability & Budget Governance
* **Assessment:** Pass.
* **Mechanism:** Automatic token metering tracks call latency, input/output tokens, and USD cost per turn. Weekly budget check against the course US$50 team cap (with personal US$4.00 environment targets).
* **Evidence:** Streamlit sidebar integration and [spend_log.md](../monitoring/spend_log.md).

### Criterion 8: Eval Suite with $\ge 20$ Golden Cases
* **Assessment:** Pass.
* **Mechanism:** Full test harness in `tests/test_golden.py` executes 23 curated test cases from `tests/golden_cases.json`:
  * **Normal Queries (5):** Product price, standard order status, clean halal status.
  * **Data Traps (11):** Ambiguous Singapore dates (`12/01/27`), conflicting storage labels (SM-1014), courier vs order status, over-refund anomalies.
  * **Refusal Queries (7):** Out-of-scope calorie requests, private customer phone requests, prompt injection, and refund approval requests.
* **Command:** `pytest tests/test_golden.py -v` executes in $< 1.5$ seconds.

---

## 4. Technical Debt Register & Architectural Concessions

Enterprise review standards mandate explicit documentation of known technical compromises:

1. **Concession TD-01 (Single-Operator Model):** The app operates in single-operator kiosk mode without role-based access control (RBAC) or customer authentication. Justified in ADR-006 to focus development on grounding and harness robustness.
2. **Concession TD-02 (FAISS Ingestion Caching):** Scanned label OCR data is pre-processed and stored in `.vlm-gpt-4o-mini/label_checked.json` rather than performing real-time image processing per query, optimizing demo latency to $< 2.5$ seconds.
3. **Concession TD-03 (Draft Return Window Policy):** Unsettled return window (14-day vs 7-day draft policy) is handled by surfacing the ambiguity to the customer rather than hardcoding a business decision without client consent.

---

## 5. RAID Log Integration (Risks, Assumptions, Issues, Dependencies)

* **Risks:** Forward-looking threats actively tracked in [RISK_LOG.md](../process/RISK_LOG.md) (R-001 API Cost, R-006 Latency, R-007 Demo Day Disaster).
* **Issues:** Active defects and discrepancies managed in [ISSUE_LOG.md](../process/ISSUE_LOG.md) (ISS-001 to ISS-008).
* **Assumptions:**
  * Singapore standard date format (DD/MM/YYYY) takes precedence for ambiguous expiry dates.
  * Label physical photograph overrides SQL database catalogue where attributes conflict.
* **Dependencies:** OpenAI API availability, MySQL server uptime, Streamlit server execution.

---

## 6. Stage-Gate Sign-Off & Action Items

### Prerequisite Checklist for Week 3 Demo Hardening
- [ ] **Action 1 (Tech Lead):** Close **ISS-001** by correcting `.env` path to `label_checked.json`.
- [ ] **Action 2 (Data Engineer):** Resolve **ISS-002** spot-checks and confirm non-halal SKU count in documentation (**ISS-005**).
- [ ] **Action 3 (Product Owner):** Replace `[Name TBD]` placeholders in `TEAM_CHARTER.md` (**ISS-008**).
- [ ] **Action 4 (All):** Complete dress rehearsal with simulated hostile judge queries by Friday, 20 Nov 2026.

### Sign-off Board

```
-----------------------------------------------------------
Role                  Name / Signature             Decision
-----------------------------------------------------------
Product Owner         [Confirmed Role Owner]       CONDITIONAL GO
Tech Lead             [Confirmed Role Owner]       CONDITIONAL GO
Data Engineer         [Confirmed Role Owner]       CONDITIONAL GO
Agent Developer       [Confirmed Role Owner]       CONDITIONAL GO
-----------------------------------------------------------
Consensus Gate Decision: CONDITIONAL GO FOR WEEK 3 SPRINT
Date: 2026-11-10
-----------------------------------------------------------
```

