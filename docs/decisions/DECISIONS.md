# Architecture Decision Record (ADR)

**Status:** Living document — Updated as major decisions are made  
**Last Updated:** 2026-11-08  
**Location:** Reference docs in this file; full details in related documents

---

## Overview

This document tracks significant architectural and process decisions made by Team5 during ShiokMart development.

**Format:** [Lightweight ADR](https://adr.github.io/) with:
- **Context** — Why the decision was needed
- **Decision** — What we chose
- **Rationale** — Why we chose it
- **Alternatives** — What we rejected and why
- **Consequences** — Tradeoffs and impacts

---

## ADR-001: Read-Only Agent (No Refund Approvals)

**Date:** 2026-11-05 (Week 1)  
**Status:** ✅ Accepted & Implemented  
**Owner:** Team5 (Full Team)

### Context

The client brief asks the agent to "apply returns policy correctly." Two approaches were considered:

1. **Read-Only:** Explain policy, answer refund questions, but never approve
2. **Approval-Based:** Let agent approve refunds with human-in-the-loop gates

### Decision

**Implement as read-only.** The agent explains the policy and checks eligibility but does not approve or process refunds.

### Rationale

✅ **Safety First**
- No risk of accidental refunds ($)
- Demo-safe (can't break production data)
- Aligns with capstone scope (not full refund system)

✅ **Simplicity**
- No approval workflow (reduces complexity)
- No persistence of approvals
- No audit trail framework needed

✅ **Alignment**
- Matches client brief intent ("apply policy correctly" ≠ "auto-approve")
- Honest about capabilities (read-only demo)

❌ **Tradeoff:** Future customers can't self-serve refunds via agent (must contact support)

### Alternatives Considered

**Alternative: Human-in-the-Loop Approvals**
- Agent detects refund request → interrupts → waits for operator approval
- Operator clicks approve/reject in UI
- System processes refund

**Rejected Because:**
- Out of scope for capstone (requires approval framework, audit logs, authorization)
- Increases implementation time (more code, more testing)
- Not needed to satisfy client brief
- Demo risk (one misconfiguration = bad refund)

### Consequences

**Short-Term (Demo):**
- ✅ Simpler agent (fewer edge cases)
- ✅ Safer (no financial operations)
- ❌ Limited functionality ("I can check eligibility but not approve")

**Long-Term (If Scaling):**
- ✅ Foundation is safe (non-destructive reads)
- ❌ Future refactor needed to add approvals
- ⚠️ Must add authorization, audit, persistence

### Implementation Evidence

- `shiokmart/tools.py` — `lookup_refund_policy()` returns info only
- `shiokmart/guardrails.py` — No refund-modifying operations allowed
- Tests: `test_sources_and_tools.py::test_refund_*` (verify read-only)

---

## ADR-002: Grounding Over Hallucination

**Date:** 2026-11-05 (Week 1)  
**Status:** ✅ Accepted & Implemented  
**Owner:** Team5 (Architecture) + Copilot Code Review

### Context

LLMs can generate convincing-sounding answers that are wrong. How to ensure ShiokMart agent only claims facts it can verify?

**Options:**
1. **Grounded:** Every fact comes from a tool call at runtime
2. **Cached:** Embed facts in system prompt at startup
3. **Hybrid:** Mix of cached + runtime facts

### Decision

**Grounded.** Every fact the agent claims must come from a tool call executed at query time.

### Rationale

✅ **Deterministic & Testable**
- Same question → same answer (repeatable)
- Can write tests that verify facts
- No model hallucination risk

✅ **Defensible**
- Every claim traced to source (table, file, image)
- Can show judges exactly where answer came from
- Impossible to accidentally make something up

✅ **Aligns with Client Brief**
- "truth lives on the labels" — not in model memory
- Data is read from actual sources at query time
- Cross-source answers are explicit (not hoping model combines them right)

✅ **Demo-Safe**
- Doesn't rely on model behavior on unseen questions
- Fails honestly ("couldn't find that") instead of guessing

❌ **Tradeoff:** Slower (tool calls add latency ~1-2 sec per query)

### Alternatives Considered

**Alternative 1: Cached Facts in Prompt**
- Embed all product info in system prompt at startup
- Agent uses prompt facts, not runtime lookups
- **Rejected:** If policy changes, must redeploy agent. Not "live" as client expects.

**Alternative 2: Hybrid (Cached + Runtime)**
- Cache common facts; only runtime-call rare ones
- **Rejected:** Complexity (which facts cached vs. runtime?). Defeats grounding principle.

### Consequences

**Implementation:**
- Every tool call happens at runtime (no early binding)
- All facts come from `shiokmart/data.py` & `shiokmart/tools.py`
- System prompt says "use tools, never guess"

**Performance:**
- Per-query adds ~1-2 sec (tool execution time)
- Is acceptable (< 5 sec total latency target met)

**Testing:**
- Regression tests verify tool calls happen
- Golden test cases specify expected sources
- `test_sources_and_tools.py` validates fact retrieval

### Implementation Evidence

- `shiokmart/backend.py` — Agent orchestration calls tools at runtime
- `shiokmart/tools.py` — Each query tool is a distinct function
- Tests: `test_mysql_integration.py`, `test_sources_and_tools.py` verify runtime lookup
- System prompt: "Tools are your only source of truth"

---

## ADR-003: Guardrails in Code, Not Prompts

**Date:** 2026-11-08 (Week 2)  
**Status:** ✅ Accepted & Implemented  
**Owner:** Team5 + Copilot Code Review

### Context

How to ensure agent never answers out-of-scope questions, exposes PII, or violates policy?

**Options:**
1. **Code Guardrails:** Deterministic checks in Python (if/regex/classifier)
2. **Prompt Guardrails:** System prompt tells model what to refuse
3. **Hybrid:** Both

### Decision

**Code guardrails.** Safety is enforced by deterministic Python code, not by hoping the model respects instructions.

### Rationale

✅ **Reliable**
- Guardrails run every time, no exceptions
- Can't be bypassed by clever prompts
- Model can't override safety rules

✅ **Auditable**
- Code review can inspect guardrails
- Test cases verify they work
- No ambiguity ("does this sound like PII?")

✅ **Fast**
- No extra LLM calls for validation
- Happens before model response

✅ **Testable**
- Unit tests verify guardrails
- Kill-shot questions have known answers

❌ **Tradeoff:** Requires upfront engineering (can't just update prompts)

### Alternatives Considered

**Alternative 1: Prompt-Only Guardrails**
- System prompt says: "Never answer about X, Y, Z"
- Rely on model to refuse appropriately
- **Rejected:** Model can ignore instructions, especially with adversarial input.

**Alternative 2: Hybrid (Prompt + Code)**
- Prompt + deterministic checks
- **Accepted as implementation detail:** Both are good. Code checks are failsafe.

### Consequences

**Implementation:**
- `shiokmart/guardrails.py` — input_guard(), output_guard(), redact()
- Input guard: Reject PII, budget violations before model sees question
- Output guard: Regex + classifier to catch model if it slips up

**Testing:**
- `test_guardrails.py` — 5+ test cases per guardrail
- Kill-shot questions: "What's my phone number?" → Must be refused deterministically
- Examples in AGENTS.md

### Implementation Evidence

- `shiokmart/guardrails.py:input_guard()` — Regex checks before model
- `shiokmart/guardrails.py:output_guard()` — PII classifier + regex
- Tests: `test_guardrails.py::test_pii_*`, `test_guardrails.py::test_policy_*`

---

## ADR-004: Modular Package Architecture (`shiokmart/`)

**Date:** 2026-11-08 (Week 2)  
**Status:** ✅ Accepted & Implemented  
**Owner:** Copilot Code Review + Team5 Architecture

### Context

Code was at root level (shiokmart_config.py, shiokmart_data.py, etc.). Harder to navigate, unclear boundaries.

**Options:**
1. **Flat:** Keep at root (status quo)
2. **Modular Package:** Organize into `shiokmart/` package
3. **Micro-Services:** Separate services (out of scope)

### Decision

**Modular package.** Move application logic into `shiokmart/` package with clear module responsibilities.

### Rationale

✅ **Clarity**
- Module names clear: config, data, tools, intent, guardrails, backend
- Boundaries explicit (no guessing what `shiokmart_data.py` exports)

✅ **Scalability**
- Easy to add new modules without cluttering root
- Future code (e.g., `shiokmart/vectordb.py`) has clear home

✅ **Future-Proofs**
- Supports packaging (`pip install -e .`)
- Enables deployment (containerization needs package structure)
- LLM agents can understand codebase faster

✅ **Python Conventions**
- Follows industry standard (`src/package/` or `package/` layout)
- Enables relative imports within package

❌ **Tradeoff:** Minor refactor effort (~30 min) and import path updates

### Alternatives Considered

**Alternative 1: Flat Structure (Status Quo)**
- Keep shiokmart_*.py at root
- **Rejected:** Harder to navigate, harder to scale, doesn't match conventions

**Alternative 2: Nested Packages**
- `shiokmart/data/`, `shiokmart/tools/`, etc.
- **Rejected:** Overkill for current codebase size. Revisit if > 1000 LOC

### Consequences

**Imports Changed:**
- Old: `from shiokmart_config import settings`
- New: `from shiokmart.config import settings`

**Testing:**
- All test imports updated
- `shiokmart_app.py` (root entry point) imports from package

**Documentation:**
- AGENTS.md specifies new structure
- `docs/ARCHITECTURE.md` documents layers

### Implementation Evidence

- Commit 3da18da: Refactor moved 6 modules + updated 5 test files
- `shiokmart/__init__.py` — Package marker + docstring
- Import tests pass: `python -c "from shiokmart.config import settings"`

---

## ADR-005: Three-Layer Testing (Unit → Integration → E2E)

**Date:** 2026-11-08 (Week 2)  
**Status:** ✅ Accepted & Implemented  
**Owner:** Copilot Code Review + QA

### Context

How to balance test speed (want feedback fast) with coverage (need to test everything)?

**Options:**
1. **All Mixed:** Single test suite (slow to run all, fast to implement)
2. **Three Layers:** Unit (< 1 sec), Integration (~10 sec), E2E (~30 sec)
3. **Pyramid:** Mostly unit, some integration, few E2E

### Decision

**Three layers.** Organize tests by speed/scope to enable fast feedback loops.

**Layers:**
1. **Unit** (< 1 sec) — Isolated functions (guardrails, intent parsing)
2. **Integration** (10–30 sec) — Database, OCR, files required
3. **E2E/Conversation** (30–60 sec) — Full agent multi-turn flow

### Rationale

✅ **Fast Feedback**
- `pytest tests/unit/ -v` in 1 second → Quick iteration
- Don't need database running to test guardrails

✅ **Comprehensive**
- Unit tests catch function bugs
- Integration tests catch data/schema bugs
- E2E tests catch orchestration bugs

✅ **Scalable**
- As project grows, can run unit tests frequently
- Integration tests less often (10–30 sec adds up)
- E2E runs before commits

✅ **Demo Rehearsal**
- Fast unit tests during debugging
- Integration tests before dry run
- E2E before live demo

❌ **Tradeoff:** Requires discipline to keep tests in right layer

### Alternatives Considered

**Alternative 1: Single Test Suite**
- `pytest tests/` runs everything at once
- **Rejected:** 30+ sec to run all. Kills iteration speed.

**Alternative 2: Pure Unit (No Integration)**
- Mock all external dependencies (DB, files)
- **Rejected:** Mocks hide real bugs (schema changes, missing files)

### Consequences

**Structure:**
- `tests/unit/` — Fast, isolated
- `tests/integration/` — Requires MySQL, files
- `tests/conftest.py` — Shared fixtures

**CI/CD (Future):**
- CI runs unit tests on every commit (fast)
- CI runs integration tests before merge (if DB available)
- Human runs E2E before deployment

### Implementation Evidence

- Commit 3da18da: Reorganized tests into unit/, integration/
- `tests/unit/test_guardrails.py` — No external dependencies
- `tests/integration/test_mysql_integration.py` — Requires database
- `tests/integration/test_conversation.py` — Full agent loop

---

## ADR-006: Single-Operator Demo (No Authentication)

**Date:** 2026-11-08 (Week 2)  
**Status:** ✅ Accepted & Implemented  
**Owner:** Team5 + Copilot Code Review

### Context

Should we add user authentication and access controls for the demo app?

**Options:**
1. **Auth:** Add OAuth, user accounts, row-level security
2. **No Auth:** Single-operator, unprotected (demo only)
3. **Hybrid:** Minimal auth (just session token)

### Decision

**No auth.** App is single-operator demo only. Add disclaimer, no authentication.

### Rationale

✅ **Focused Effort**
- Auth adds 2–3 days of engineering (OAuth setup, session mgmt, DB schema)
- Better to spend time on core Q&A agent

✅ **Appropriate for Capstone**
- Demo is private (not exposed to public)
- Judges understand limitations

✅ **Honest**
- Big warning on UI: "Private demo only. Do not expose publicly."
- Clear about what's not implemented

❌ **Tradeoff:** Can't deploy to internet or share with non-team users

### Alternatives Considered

**Alternative 1: Add OAuth (GitHub/Google)**
- Professional but overkill for capstone
- **Rejected:** 2+ days of work, not core requirement

**Alternative 2: Minimal Session Token**
- Random token per conversation, no real auth
- **Rejected:** False sense of security (not real auth)

### Consequences

**UI:** 
- Streamlit warning banner at top
- Private URL generation (UUID), not enumerable

**Data:**
- Phone/email never queried (no personal data collected)
- Conversations isolated by thread ID
- Can delete old conversations (no retention policy)

**Future (If Scaling):**
- Must add OAuth or SSO
- Must encrypt conversations
- Must implement PDPA compliance
- Row-level security for multi-tenant

### Implementation Evidence

- `shiokmart_app.py` — Streamlit warning banner
- `shiokmart/guardrails.py:redact()` — PII removal
- README.md — "Private demo only" disclaimer

---

## Decision Tracking Going Forward

### How to Propose New ADRs

When a significant decision is needed:

1. **Create Issue/Discussion** — Describe context, options, constraints
2. **Get Team Agreement** — Discuss alternatives (async via comment, or sync if urgent)
3. **Decide** — Document decision + rationale
4. **Implement** — Code the decision
5. **Document** — Add to this file + related docs (ARCHITECTURE.md, etc.)

**Example Workflow:**

```
Nov 8, 10:00 AM: "Should we add vector search for labels?"
  → Create docs/DECISIONS.md#ADR-007 (Proposal)
  → Post to team chat
  
Nov 8, 2:00 PM: "Let's table this for Week 3"
  → Document decision: "Deferred to post-demo"
  → Close discussion

Nov 21: "Post-demo, we'll implement vector search"
  → Update ADR-007 status to Accepted
  → Create task in post-capstone backlog
```

---

## Related Documents

| Document | Purpose |
|----------|---------|
| [ARCHITECTURE.md](../architecture/ARCHITECTURE.md) | System design & layers |
| [AGENTS.md](../../AGENTS.md) | Team development standards |
| [TEAM_CHARTER.md](../process/TEAM_CHARTER.md) | Roles & decision authority |
| DECISIONS_LOG.md | Weekly decisions (quick log) |

---

**Document Version:** 0.1  
**Last Updated:** 2026-11-08  
**Next Review:** After demo (2026-11-21)  
**Owner:** Team5 Architecture + Copilot Code Review
