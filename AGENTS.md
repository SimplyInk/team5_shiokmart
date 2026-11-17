# Agentic Coding Framework — ShiokMart

**Purpose:** Establish rules, guidelines, and patterns for AI-assisted development using GitHub Copilot, LLMs, and multi-agent orchestration.

**Scope:** All team members, Copilot agents, and future automation tools.

**Effective Date:** Week 2 (2026-11-08) | **Review Date:** After demo (2026-11-21)

---

## Ground rules (read first)

- **Smallest change that meets the requirement.** Do not add features, layers, modules, settings or dependencies the brief does not ask for. If an exact lookup or simple rule works, use it.
- **Name the requirement.** Before building something, state which requirement it serves (CLIENT_BRIEF.md line or HARNESS_CHECKLIST item). If you cannot name one, stop and ask the user before continuing.
- **Never guess to fill a gap.** When the data cannot answer, the app says so. Do not return the "closest" result instead (extends Core Principle 4).
- **One topic per change.** If a change covers more than one topic, split it. Keep docs-only changes separate.
- **Add tests with the feature.** At least 2 golden cases per new tool or behaviour, in the same change.

---

## Table of Contents

0. [Ground rules (read first)](#ground-rules-read-first)
1. [Core Principles](#core-principles)
2. [Prompt Engineering Standards](#prompt-engineering-standards)
3. [Code Review & Agent Output](#code-review--agent-output)
4. [Testing & Validation](#testing--validation)
5. [Documentation Requirements](#documentation-requirements)
6. [Import & Dependency Management](#import--dependency-management)
7. [Git Workflow & Branching](#git-workflow--branching)
8. [Team Communication](#team-communication)

---

## Core Principles

### 1. **Grounding Over Hallucination**

**Rule:** Every fact claimed in code must come from a tool call at runtime, never from LLM memory or hardcoded values.

**Applies To:**
- SQL queries (facts from database, not model)
- OCR results (extracted at runtime, not cached)
- Refund policy (loaded from file, not prompt-injected)
- Business calculations (computed, not guessed)

**Example — ✅ GOOD:**
```python
# Tool call retrieves policy at runtime
policy_text = read_file(settings.policy_file)
age_days = compute_refund_eligibility(policy_text, order_date)
```

**Example — ❌ BAD:**
```python
# Hardcoded business logic, won't update if policy changes
age_days = 30  # How do we know this is right?
```

---

### 2. **Citations Before Answers**

**Rule:** Every answer must cite its source (table, file, image filename). When sources conflict, the answer must say so and justify which one is trusted.

**Applies To:**
- Product information (cite SKU, label image filename)
- Order status (cite order ID, table)
- Refund decisions (cite policy version, returns table)

**Example — ✅ GOOD:**
```python
result = ToolResult(
    answer="Halal certification: Yes (verified from label SM-1001)",
    sources=["images/product_labels/label_SM-1001.jpg", "shiokmart.products table"],
)
```

**Example — ❌ BAD:**
```python
result = ToolResult(
    answer="This product is halal.",
    sources=[],  # No source, customer can't verify
)
```

---

### 3. **Guardrails in Code, Not Prompts**

**Rule:** Safety boundaries (PII, refund limits, out-of-scope questions) must be enforced by deterministic code, not by hoping the model respects the system prompt.

**Applies To:**
- Input validation (reject invalid order IDs, phone numbers)
- Output filtering (regex or classifier to catch PII)
- Policy enforcement (refuse to break refund rules)
- Scope gates (product Q&A only, no web search, no user uploads)

**Example — ✅ GOOD:**
```python
# Deterministic guard, runs every time
if not re.match(r'^\d{8}$', order_id_str):
    raise ValueError("Invalid order ID format")
```

**Example — ❌ BAD:**
```python
# Relies on model behavior, fragile
# System prompt says "only accept valid order IDs"
# ... but model might ignore this
```

---

### 4. **Error Handling = Honest Degradation**

**Rule:** If a tool fails, the app must say "I couldn't check X" instead of making something up. Tool exceptions are always caught; the app never crashes mid-demo.

**Applies To:**
- Database timeouts → "I'm unable to reach the order database"
- Bad OCR → "I couldn't read the label clearly"
- Missing file → "The returns policy file is not accessible"

**Example — ✅ GOOD:**
```python
try:
    result = repo.query(sql)
except pymysql.OperationalError as e:
    return ToolResult(
        outcome="error",
        answer="I'm unable to check the database right now. Please try again in a moment."
    )
```

**Example — ❌ BAD:**
```python
# Exception bubbles up, crashes the app
result = repo.query(sql)  # If this fails, Streamlit dies
```

---

### 5. **State Survives Crashes**

**Rule:** Multi-turn conversations are stored in a checkpoint database (not in memory). Restarts or crashes don't lose the chat.

**Applies To:**
- Message history (persisted after every turn)
- Trace logs (API calls, costs recorded)
- Session state (thread ID, customer context)

**Mechanism:** `langgraph.checkpoint.sqlite.SqliteSaver` — configured in `shiokmart/backend.py`.

---

### 6. **Human in the Loop for High-Stakes Actions**

**Rule:** Any action with real-world consequences (e.g., approving a refund, filing a report) must have a gate that interrupts the agent and waits for approval.

**Current Status:** Out of scope for this capstone (read-only app). Document this design decision in architecture.

---

### 7. **Observability by Default**

**Rule:** Every LLM API call is automatically tracked with tokens, cost, and latency. The team can query spend at any time via the monitoring module or Streamlit UI.

**Applies To:**
- LLM API calls (intent parsing via `langchain_openai.ChatOpenAI`)
- All requests logged with: timestamp, thread_id, intent, tool, tokens, cost
- Database latency measured (but not token-metered, as it's not LLM)
- OCR latency measured separately from LLM costs

**Token Tracking Architecture:**

```
User Message → LLM Call (intent.py) → [A] Reserve ceiling → [B] Charge actual cost
                                       ↓
                                    llm_calls table (call-level)
                                       ↓
                                    requests table (request-level)
                                       ↓
                        shiokmart/monitoring.py (aggregation functions)
                                       ↓
                    Streamlit sidebar widget + CSV/JSON export
```

**Key Functions (shiokmart/monitoring.py):**

```python
# Per-conversation cost
cost_by_thread(thread_id) → {request_count, input_tokens, output_tokens, cost_usd, tools_used}

# All-time totals
spend_summary() → {requests, input_tokens, output_tokens, cost_usd, reserved_calls}

# Daily trend
cost_trend(days=7) → [{date, request_count, cost_usd}, ...]

# Budget status
get_budget_status(budget_usd="10.00") → {percent_used, remaining_usd, status, days_until_exhausted}

# Export for audit
export_usage_report(format='csv'|'json', output_path='reports/usage.csv')
```

**Data Stored In:**
- `outputs/traces.sqlite` — Persistent across app restarts
- `llm_calls` table — Each API call with reservation/completion status
- `requests` table — Each request linking back to llm_calls by request_id

**Setup:**

Add to `.env`:
```bash
# Your share of the team budget, set in your own .env (default US$4.00; team maximum US$8.00, agreed by the team)
API_BUDGET_USD=4.00

# Model pricing for budget reservation
OPENAI_MODEL=gpt-4o-mini
MODEL_INPUT_USD_PER_MILLION=0.15
MODEL_OUTPUT_USD_PER_MILLION=0.60
```

**Evidence & Demo Day:**

- ✅ Streamlit sidebar (📊 Usage & Monitoring) shows current conversation cost
- ✅ Budget status widget with progress bar (red/yellow/green)
- ✅ 7-day cost trend chart
- ✅ Download CSV/JSON reports for external audit
- ✅ Query database directly for detailed analysis
- ✅ `docs/monitoring/TOKEN_TRACKING.md` — Complete guide with examples

**Example Queries:**

```sql
-- Cost per conversation thread
SELECT thread_id, COUNT(*) as requests, SUM(CAST(cost_usd as REAL)) as total_cost
FROM requests GROUP BY thread_id ORDER BY total_cost DESC;

-- Daily budget utilization
SELECT DATE(DATETIME(created_at, 'unixepoch')) as day,
       SUM(CAST(cost_usd as REAL)) as daily_cost
FROM requests GROUP BY day ORDER BY day DESC;

-- Most expensive tools
SELECT tool, COUNT(*) as uses, SUM(CAST(cost_usd as REAL)) as total_cost
FROM requests WHERE tool != '' GROUP BY tool ORDER BY total_cost DESC;
```

**References:**
- Source: `shiokmart/monitoring.py` (350+ LOC)
- UI integration: `shiokmart/app.py` (sidebar widget)
- Tests: `tests/unit/test_monitoring.py`
- Documentation: `docs/monitoring/TOKEN_TRACKING.md`
- Manifest: `conda-env.yml` (no new dependencies)

---

## Prompt Engineering Standards

### 1. **Structured Prompts Over Narrative**

**Rule:** System prompts are concise and use bullet points, not prose. They focus on *constraints* and *structure*, not on telling the model to be helpful or honest (it already knows that).

**Template:**
```python
SYSTEM_PROMPT = """
You are ShiokMart CS Assist. Role: read-only product and order enquiries.

CONSTRAINTS:
- Never answer questions outside: {product info, order status, refund policy}
- Never guess; if sources don't answer, say "I couldn't find that"
- Always cite your source: [table name], [filename], [SKU]

TOOLS AVAILABLE:
- lookup_product(sku: str) → {name, halal, allergens, from label image}
- lookup_order(order_id: int) → {status, items, total, from database}
- lookup_refund_policy() → {eligibility, process, limits}

SAFETY RULES:
- No customer names, phone numbers, or payment details in answers
- Never make refund decisions; only explain the policy
"""
```

**Anti-pattern — ❌ AVOID:**
```python
SYSTEM_PROMPT = """
You are a helpful and honest AI assistant. Always be truthful. 
Try your best to help the customer. Don't make mistakes. 
Remember to be polite and friendly...
"""
```

---

### 2. **Tool-First, Model-Second**

**Rule:** Design *tools first* (what queries are available), then design the LLM prompt to route to those tools. Don't ask the model to do the work directly.

**Process:**
1. Define tool schemas in `shiokmart/tools.py`
2. Write tests for each tool (golden test cases)
3. Then write the intent router and backend orchestration

---

### 3. **Few-Shot Examples for Complex Tasks**

**Rule:** If the model needs to make a judgment (e.g., "does this refund request fit the policy?"), provide 3–5 examples of the right answer with reasoning.

**Example — Refund Eligibility:**
```python
REFUND_EXAMPLES = [
    {
        "scenario": "Ordered 2026-11-01, wants refund 2026-11-06, policy allows 14 days",
        "eligible": True,
        "reasoning": "Within 14-day window"
    },
    {
        "scenario": "Ordered 2026-11-01, wants refund 2026-11-20, policy allows 14 days",
        "eligible": False,
        "reasoning": "Exceeds 14-day window (19 days elapsed)"
    },
]
```

---

## Code Review & Agent Output

### 1. **Every Commit Has a Human Review**

**Rule:** No direct pushes to `main`. Every commit (human or agent-generated) goes through PR review. Minimum one approval before merge.

**Process:**
- Create a branch (`feature/X`, `fix/X`, `sandbox-*`)
- Open PR with clear description and golden test examples
- Team reviews; Copilot can be asked to review
- After approval, squash and merge to `main`

---

### 2. **Agent Output Must Pass Tests**

**Rule:** If Copilot or an LLM generates code, it must pass:
- ✅ Existing test suite (`pytest tests/`)
- ✅ Import check (`python -c "from shiokmart import *"`)
- ✅ Linting/formatting (if configured)
- ✅ Golden test cases (manual inspection)

**Example PR Description:**
```markdown
## Summary
Implement refund policy lookup tool

## Changes
- [x] Added shiokmart/tools.py:lookup_refund_policy()
- [x] Passes test_sources_and_tools.py
- [x] Cites sources in output
- [x] Handles missing policy file gracefully

## Test Evidence
- pytest tests/unit/test_guardrails.py -v → PASS
- pytest tests/integration/test_sources_and_tools.py::test_refund_lookup -v → PASS

## Golden Test Cases
[Link to golden_test_cases.md#refund]
```

---

### 3. **Naming Conventions**

**Files:**
- Modules: lowercase with underscores (`shiokmart/backend.py`, `shiokmart/config.py`)
- Tests: `test_<module>.py` or `test_<feature>.py`
- Scripts: verb-first (`scripts/ocr/extract_labels.py`, `scripts/monitoring/check_api.py`)

**Functions & Classes:**
- Public functions: `lowercase_with_underscores()`
- Private functions: `_private_helper()`
- Classes: `PascalCase` (e.g., `CommerceRepository`, `ToolResult`)
- Constants: `UPPERCASE_WITH_UNDERSCORES` (e.g., `ORDER_STATUSES`)

**Variables:**
- Boolean: prefix `is_`, `has_`, `can_` (e.g., `is_eligible`, `has_refund`)
- Avoid single-letter vars except loop counters (`for i in range(...)`)

---

## Testing & Validation

### 1. **Golden Test Cases Are the Source of Truth**

**Rule:** Every feature has a golden test case documented in `tests/golden_test_cases.md` *before* implementation.

**Template:**
```markdown
### REQ-001: Product Halal Certification Lookup

**Scenario:** Customer asks "Is SM-1001 halal?"

**Expected Input:**
- Query: "Is SM-1001 halal?"
- Available data: label_SM-1001.jpg (contains halal certification stamp)

**Expected Output:**
```
{
  "answer": "Yes, SM-1001 is halal certified (verified from product label SM-1001).",
  "sources": ["images/product_labels/label_SM-1001.jpg"],
  "outcome": "success"
}
```

**Why It Matters:** Safety-critical answer; wrong info violates customer trust.

**Test Code:**
```python
def test_halal_lookup():
    tools = EnquiryTools()
    result = tools.lookup_product("SM-1001")
    assert "halal" in result.answer.lower()
    assert "label_SM-1001.jpg" in result.sources
```
```

---

### 2. **Three Test Layers**

**Layer 1: Unit Tests** (test individual tools)
- Location: `tests/unit/`
- Speed: < 1 second each
- Example: `test_guardrails.py` (input/output filtering)

**Layer 2: Integration Tests** (test database, OCR, full flows)
- Location: `tests/integration/`
- Speed: ~10–30 seconds (may hit database)
- Example: `test_mysql_integration.py` (queries against real schema)

**Layer 3: Conversation Tests** (end-to-end multi-turn)
- Location: `tests/integration/`
- Speed: ~30–60 seconds (full chatbot flow)
- Example: `test_conversation.py` (multi-turn Q&A)

**Run All:** `pytest tests/ -v`  
**Run Unit Only:** `pytest tests/unit/ -v` (fast feedback loop)

---

### 3. **Regression Test Pattern**

**Rule:** If a bug is found, first write a test that reproduces it, then fix it. The test prevents regression.

**Process:**
```python
def test_duplicate_sku_handling():
    """Regression: SM-1001 and SMX-1001 are different products.
    
    See FOLDER_STRUCTURE_REVIEW.md#data-quality-issues
    """
    tools = EnquiryTools()
    
    result_sm = tools.lookup_product("SM-1001")
    result_smx = tools.lookup_product("SMX-1001")
    
    # Must be different products
    assert result_sm.answer != result_smx.answer
```

---

## Documentation Requirements

### 1. **Every Module Has a Docstring**

**Rule:** Every Python file starts with a module-level docstring. Every function and class has a docstring.

**Template:**
```python
"""Module: shiokmart/tools.py

Read-only enquiry tools for product, order, and refund lookups.

This module defines:
- EnquiryTools: Main interface for all customer enquiries
- ToolResult: Structured output with citations
- Deterministic business rules: refund eligibility, SKU normalization

Imports:
- shiokmart.data: Database access
- shiokmart.guardrails: Output filtering

Example:
    >>> tools = EnquiryTools()
    >>> result = tools.lookup_product("SM-1001")
    >>> print(result.render())
"""
```

---

### 2. **Documentation Filing Convention: All Docs Live in `/docs` Subdirectories**

**Rule:** ALL documentation files must be filed in the appropriate `docs/` subdirectory. NO markdown files at root level except `README.md` and `AGENTS.md`.

**Why:** Keep root level clean; makes navigation predictable for team and judges; enables proper organization of 20+ documentation files.

**Data-backed behavior:** When changing product facts, label data, order/refund answers, or returns-policy behavior, consult [docs/data/source-rules.md](docs/data/source-rules.md). Treat items marked **Needs review** as unresolved, not as approved decisions.

**Filing Decision Tree:**

```
Is this documentation about...?

├─ Project scope/requirements/grading?        → docs/project-brief/
│  ├─ CLIENT_BRIEF.md (what we're building)
│  ├─ CHECKPOINTS.md (weekly milestones)
│  └─ HARNESS_CHECKLIST.md (8 grading criteria)
│
├─ System architecture/design?                → docs/architecture/
│  ├─ ARCHITECTURE.md (5-layer design)
│  ├─ solution_architecture_design.md (diagrams)
│  ├─ domain_model.md (entities & relationships)
│  └─ customer_path.mmd (user flows)
│
├─ Data model/schema/quality issues?          → docs/data/
│  ├─ er_diagram.md (MySQL schema)
│  ├─ data_audit.md (issues found)
│  ├─ data_quality_report.md (how we fixed them)
│  └─ refund_exceeds_order_report.md (findings)
│
├─ Architecture decisions & rationale?        → docs/decisions/
│  └─ DECISIONS.md (6 ADRs with context)
│
├─ Process, setup, team, timeline, risks?     → docs/process/
│  ├─ SETUP.md (developer environment)
│  ├─ TEAM_CHARTER.md (roles & authority)
│  ├─ RISK_LOG.md (risks & mitigations)
│  ├─ TIMELINE.md (weekly schedule)
│  ├─ FILE_ORGANIZATION.md (file structure)
│  └─ [RULES.md] (future process docs)
│
├─ Budget, spend, observability metrics?      → docs/monitoring/
│  └─ spend_log.md (API spend tracking)
│
└─ Analysis, audit, review reports?           → docs/review/
   ├─ FOLDER_STRUCTURE_REVIEW.md (code hygiene audit)
   ├─ DOCS_ORGANIZATION_REPORT.md (detailed analysis)
   └─ REFACTORING_COMPLETE.md (change summary)
```

**Process for Agents Creating New Docs:**

1. **Identify category** — Use the decision tree above
2. **Verify subdirectory exists** — If not, create it and add README.md explaining purpose
3. **Add master index entry** — Update docs/INDEX.md with new doc + description
4. **Update cross-references** — If other docs link to it, update those links
5. **Commit in same PR** — All doc changes in one commit with clear message

**Example — Adding New Documentation:**

Scenario: Agent creates a "PRODUCTION_RUNBOOK.md" for deployment procedures.

```bash
# 1. Determine category: "Process & Operations" → docs/process/

# 2. Create file
docs/process/PRODUCTION_RUNBOOK.md
(with docstring explaining when to use it)

# 3. Update INDEX.md
# Add to "📋 Process & Organization" section:
# - [PRODUCTION_RUNBOOK.md](process/PRODUCTION_RUNBOOK.md) — Deployment checklist

# 4. Update cross-references
# If SETUP.md mentions "see deployment guide" → update link to process/PRODUCTION_RUNBOOK.md

# 5. Commit with clear message
git add docs/process/PRODUCTION_RUNBOOK.md docs/INDEX.md
git commit -m "docs(process): add deployment runbook

- Step-by-step production deployment checklist
- Rollback procedures
- Monitoring post-deploy
- References: docs/process/SETUP.md, docs/monitoring/spend_log.md

See docs/INDEX.md for full documentation map."
```

**Root-Level Exception Rules:**

The following files MAY stay at root level (all others must move to docs/):
- ✅ `README.md` — Project entry point (GitHub displays automatically)
- ✅ `AGENTS.md` — Team coding standards (frequently referenced)
- ❌ Everything else → goes into `docs/` subdirectories

**If you create a file at root and realize it should be in docs/:**
```bash
git mv <filename> docs/<category>/<filename>
# Git will track it as a rename, keeping history clean
```

---

### 3. **README for Non-Obvious Directories**

**Rule:** Directories with significant logic (e.g., `scripts/`, `tests/`) have a `README.md`.

**Example — `tests/README.md`:**
```markdown
# Test Suite

## Structure
- **unit/**: Fast tests (< 1 sec) for isolated functions
- **integration/**: Medium tests (10–30 sec) requiring database or files
- **golden_test_cases.md**: Expected behavior catalog (human-readable)

## Run Tests
- All: `pytest tests/ -v`
- Unit only: `pytest tests/unit/ -v`
- Integration only: `pytest tests/integration/ -v`
- Specific test: `pytest tests/unit/test_guardrails.py::test_pii_redaction -v`

## Add a Test
1. Write the golden test case first (human expectations)
2. Create test_<feature>.py in unit/ or integration/
3. Run: `pytest tests/ -v`
4. Commit with golden test case link in PR description
```

---

### 3. **Change Log & API Reference**

**Rule:** Major API changes are documented in `docs/` before merge.

**Example — `docs/API_CHANGES.md`:**
```markdown
# API Changes

## 2026-11-08: Module Refactor (PR #12)
- **Breaking:** Imports changed from `shiokmart_*` to `shiokmart.*`
  - Old: `from shiokmart_config import settings`
  - New: `from shiokmart.config import settings`
- **Reason:** Support future packaging; clearer module hierarchy
- **Migration:** See scripts/update_imports.py

## 2026-11-05: Backend Orchestration (PR #9)
- **New:** `backend.build_chatbot()` replaces direct graph construction
- **Deprecated:** Direct imports of graph nodes
```

---

## Data & Derived Files (Source of Truth)

**Rule:** the team zip is the single source of truth for all source data, and its folder layout is used exactly as delivered.

- `data/` mirrors the zip: `data/sql/`, `data/tabular/`, `data/images/product_labels/`, `data/docs/` (`policies/`, `reviews/`, `emails/`).
- Never copy, rename, reformat or edit these files. A corrected package replaces the whole folder after a checksum comparison, and the change is recorded.
- Config reads only these paths. There is no fallback to other folders: a missing file is an error that names the file.
- Derived output lives in `outputs/` (git-ignored): label extraction JSON, OCR text, the review queue, manual checks, and the SQLite stores.
- Nothing under `data/` or `outputs/` is ever committed.
- Agents must not write into `data/`.

**Why:** the zip is what the client gave us, and what a judge will ask about. Copies drift apart, and fallbacks hide missing files.

## Import & Dependency Management

### 1. **No Relative Imports at Root**

**Rule:** Root-level scripts use absolute imports from `shiokmart` package.

**✅ GOOD:**
```python
# shiokmart/app.py (entry point)
from shiokmart.backend import chatbot
from shiokmart.data import LocalSources
from shiokmart.intent import enabled
```

**❌ BAD:**
```python
# shiokmart/app.py
from .shiokmart.backend import chatbot  # Wrong: no package above root
```

---

### 2. **Dependency Manifest Is Source of Truth**

**Rule:** All Python dependencies go in `conda-env.yml`. Install by hand only for local development speed (then update conda-env.yml).

**Process:**
1. Add to `conda-env.yml` under appropriate section:
   - `dependencies:` for conda packages
   - `pip:` for PyPI packages
2. Commit the updated `conda-env.yml`
3. Run locally: `conda env update -f conda-env.yml --prune`
4. Tell the team in the commit message

---

### 3. **No Secrets in Code or Commits**

**Rule:** `.env.example` shows the template; `.env` is in `.gitignore` and never committed.

**Setup:**
1. Copy: `cp .env.example .env`
2. Fill in: Edit `.env` with your team's API key and database password
3. Never commit `.env`
4. If you accidentally commit secrets, see `FOLDER_STRUCTURE_REVIEW.md` for history cleanup

---

## Git Workflow & Branching

### 1. **Branch Naming**

**Pattern:** `<type>/<scope>` where type is one of:

- `feature/` — new capability (e.g., `feature/refund-policy-lookup`)
- `fix/` — bug fix (e.g., `fix/duplicate-sku-normalization`)
- `sandbox/` — experimental/unsafe (e.g., `sandbox-mysql`)
- `chore/` — refactoring, docs, tests (e.g., `chore/reorganize-scripts`)
- `docs/` — documentation only (e.g., `docs/api-reference`)

**Example Workflow:**
```bash
git checkout main
git pull origin main
git checkout -b feature/refund-policy-lookup
# ... make changes ...
git add .
git commit -m "feat: implement refund policy lookup tool

- Add shiokmart/tools.py:lookup_refund_policy()
- Cites policy version and file
- Handles missing policy gracefully
- Passes test_sources_and_tools.py

See tests/golden_test_cases.md#refund"
git push -u origin feature/refund-policy-lookup
# Open PR, get approval, merge
```

---

### 2. **Commit Message Format**

**Template:**
```
<type>: <subject> [<scope>] [<issue>]

<body (optional)>

<footer (optional)>
Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>
```

**Types:** `feat`, `fix`, `chore`, `docs`, `test`, `refactor`

**Example:**
```
feat: implement refund policy lookup [shiokmart/tools]

- Add lookup_refund_policy() function
- Reads policy from configured file at runtime
- Returns eligibility rules for 14-day window
- Cites policy file in output

Closes #42
Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>
```

---

### 3. **PR Checklist**

**Before merging, verify:**
- [ ] Branch name follows `<type>/<scope>` pattern
- [ ] Commit messages are clear and reference golden test cases
- [ ] Tests pass: `pytest tests/ -v`
- [ ] Imports work: `python -c "from shiokmart import *"`
- [ ] No secrets in diff (no `.env`, API keys, passwords)
- [ ] Documentation updated (docstrings, README, CHANGELOG if needed)
- [ ] Golden test cases linked in PR description
- [ ] At least one team member approved

---

## Team Communication

### 1. **Async-First, Sync When Blocked**

**Rule:** Use GitHub PR discussions and comments for feedback. Sync standups only if someone is blocked longer than 1 hour.

**Escalation:**
1. 💬 Comment in PR with question/concern
2. ⏱️ Wait up to 1 hour for response
3. 🤝 If blocked, message on team chat
4. 📞 If urgent, call

---

### 2. **Friday Spend Review**

**Rule:** Every Friday, update `docs/spend_log.md` with:
- Cumulative API spend YTD (OpenAI)
- Cost per feature or phase
- Status vs. budget
- Projected spend to demo day

**Responsible:** Whoever ran `scripts/monitoring/check_api.py`

**Template — `docs/spend_log.md`:**
```markdown
# API Spend Log

## Summary
- Budget: US$50 per team for the whole project, hard cap (course brief; `budget.yaml`)
- Spent: [amount] (as of [date], from the per-member files in `docs/spend/`)
- Remaining: [amount]
- Days to demo: [n]
- Average/day: [amount]

## By Phase
- [Phase]: [amount]

## Weekly Trend
- [Date]: [amount]

## Projection
[Projected spend to demo day, checked against the US$50 cap.]
```

---

### 3. **Weekly Cadence**

**Monday:** Review checkpoints, plan week  
**Tuesday–Thursday:** Development sprints, PR reviews  
**Friday:** Spend review, prepare demo rehearsal  
**Saturday:** (If demo that weekend) Final hardening

---

### 4. **GitHub Issues & Teammate Handoffs**

**Rule:** Use GitHub Issues (not a long-lived `doc` branch) for teammate handoffs. Every GitHub Issue created must include:
- **Branch name**
- **What's done / passing tests**
- **Next step or blocker**
- **`@teammate` mention**

**Template:** `.github/ISSUE_TEMPLATE/handoff.md` pre-fills these fields when opening a new issue.

---

## Appendix: Quick Reference

### Import Cheat Sheet

```python
# From root level or tests/
from shiokmart.config import settings
from shiokmart.data import CommerceRepository, LocalSources, SourceError
from shiokmart.tools import EnquiryTools, ToolResult, money
from shiokmart.intent import ParsedIntent, parse_intent
from shiokmart.guardrails import input_guard, output_guard, redact
from shiokmart.backend import chatbot, safe_message, build_chatbot
```

### File Locations

| Purpose | Location |
|---------|----------|
| Application logic | `shiokmart/` |
| Entry point (UI) | `python -m streamlit run shiokmart/app.py` |
| Configuration | `shiokmart/config.py` |
| Database | `shiokmart/data.py` |
| Business tools | `shiokmart/tools.py` |
| Intent routing | `shiokmart/intent.py` |
| Safety layer | `shiokmart/guardrails.py` |
| Agent orchestration | `shiokmart/backend.py` |
| Setup scripts | `scripts/setup/` |
| OCR pipeline | `scripts/ocr/` |
| Monitoring | `scripts/monitoring/` |
| Unit tests | `tests/unit/` |
| Integration tests | `tests/integration/` |
| Test fixtures | `tests/conftest.py` |
| Test documentation | `tests/golden_test_cases.md` |
| Architecture & data | `docs/` |

### Test Commands

Run every Python command, test and script through the project environment, which holds the pinned dependencies and `tesseract`. Do not use the system `python` or `tesseract`.

```bash
# Interactive shell: activate once, then run as usual
conda activate shiokmart

# Agents and scripts: run without activating (see docs/process/SETUP.md, section 2)
conda run -n shiokmart pytest tests/ -v

# Run all tests
pytest tests/ -v

# Run unit tests only (fast feedback)
pytest tests/unit/ -v

# Run integration tests
pytest tests/integration/ -v

# Run one file
pytest tests/unit/test_guardrails.py -v

# Run one test
pytest tests/unit/test_guardrails.py::test_pii_redaction -v

# Run with coverage
pytest tests/ --cov=shiokmart --cov-report=html
```

---

**Document Version:** 0.1  
**Last Updated:** 2026-11-08  
**Next Review:** After demo (2026-11-21)  
**Author:** Team5 + Copilot Code Review
