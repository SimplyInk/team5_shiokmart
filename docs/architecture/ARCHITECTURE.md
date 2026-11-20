# Architecture & Design — ShiokMart

**Document Purpose:** Define the system architecture, component design, data flows, and key design decisions for the ShiokMart Q&A and returns agent.

**Audience:** Team members, judges (demo day), future maintainers  
**Last Updated:** 2026-11-20  
**Version:** 0.3 (Week 3 — Demo Ready)

---

## Table of Contents

1. [System Overview](#system-overview)
2. [Architecture Layers](#architecture-layers)
3. [Component Interaction](#component-interaction)
4. [Data Model & Flow](#data-model--flow)
5. [Technology Stack](#technology-stack)
6. [Design Decisions](#design-decisions)
7. [Constraints & Limits](#constraints--limits)
8. [Future Improvements](#future-improvements)

---

## System Overview

### Mission
Build a **read-only Q&A and returns agent** that answers customer questions about ShiokMart products, order status, and refund eligibility by grounding responses in:
- Product information extracted from **scanned labels** (OCR + images)
- Order history and refund status from **MySQL database**
- Business policies from **text files**

### Key Differentiators
✅ **Grounded in Data** — All facts come from tools at runtime, not model memory  
✅ **Citations Always** — Every answer cites its source (image filename, table, policy version)  
✅ **Safety First** — Business rules enforced in code, not prompts  
✅ **Read-Only** — No refund approvals; only information & policy explanation  

### Scope
**In Scope:**
- Product Q&A (ingredients, allergens, halal status, expiry)
- Order status lookup
- Refund eligibility check & policy explanation
- Cross-source questions (SQL + images + documents)

**Out of Scope:**
- Refund approvals (read-only)
- Web search or external data
- Customer file uploads
- Real-time inventory updates (data refresh is manual)

---

## Architecture Layers

### Layer 1: **Data Sources** (Read-Only Access)

```
┌─────────────────────────────────────────────┐
│           DATA SOURCES (Approved)           │
├─────────────────────────────────────────────┤
│                                             │
│  MySQL Database        Text Files            │
│  ├─ orders           ├─ returns_policy_v3  │
│  ├─ order_items      ├─ terms.txt          │
│  ├─ products         └─ pricing_rules.txt  │
│  └─ refunds                                │
│                                             │
│  Scanned Images      Tabular Data           │
│  ├─ labels/*         ├─ 3PL_manifest.csv   │
│  └─ receipts/*       └─ courier_data.xlsx  │
│                                             │
└─────────────────────────────────────────────┘
```

**Access Control:** Read-only. Schema permissions via MySQL read-only user.

**Data Consistency Rules:**
- Database is source of truth for orders, product names, and prices
- Labels are source of truth for ingredients, allergens, halal status, and expiry
- Policies: system honours whichever of v2 (14-day website policy) and v3 (draft) is more generous to the customer
- Conflicts are explicit in answers

---

### Layer 2: **Retrieval & Business Logic**

```
┌──────────────────────────────────────────────────┐
│        BUSINESS LOGIC (shiokmart/ package)       │
├──────────────────────────────────────────────────┤
│                                                  │
│  Config Layer                                   │
│  ├─ shiokmart/config.py ......................... │
│  │   └─ Settings (DB, file paths, API keys)    │
│  │                                             │
│  Data Access Layer                            │
│  ├─ shiokmart/data.py                          │
│  │   ├─ CommerceRepository (SQL queries)       │
│  │   ├─ LocalSources (file readers)            │
│  │   └─ SourceError (safe error messages)      │
│  │                                             │
│  Verified Label Facts                          │
│  ├─ shiokmart/verified_facts.py                │
│  │   └─ VerifiedFactsReader (human-checked     │
│  │      label facts, MySQL verified_facts)     │
│  │                                             │
│  Tool Layer                                    │
│  ├─ shiokmart/tools.py                         │
│  │   ├─ EnquiryTools (public API)             │
│  │   ├─ ToolResult (with citations)            │
│  │   ├─ product_enquiry_tool(query, ...)      │
│  │   ├─ order_enquiry_tool(order_id, ...)     │
│  │   ├─ refund_enquiry_tool(order_id, ...)    │
│  │   ├─ refund_by_id_tool(refund_id)          │
│  │   └─ refund_policy_tool(query)             │
│  │                                             │
│  Safety Layer                                  │
│  ├─ shiokmart/guardrails.py                    │
│  │   ├─ input_guard() [deterministic regex]    │
│  │   ├─ output_guard() [regex + redact]       │
│  │   └─ redact() [PII removal]                │
│  │                                             │
└──────────────────────────────────────────────────┘
```

**Key Principle:** Each layer is independent. Tools call data access, which calls config. No circular dependencies.

---

### Layer 3: **Intent & Routing**

```
┌────────────────────────────────────────────┐
│    INTENT PARSING (shiokmart/intent.py)    │
├────────────────────────────────────────────┤
│                                            │
│  Input: Customer question (text)           │
│    ↓                                       │
│  Parse Intent: "product" | "order" |      │
│                "refund" | "unsupported"   │
│    ↓                                       │
│  Extract: product_query, order_id, etc.   │
│    ↓                                       │
│  Validate: Format checks (budget limits)  │
│    ↓                                       │
│  Output: ParsedIntent (Pydantic model)    │
│                                            │
└────────────────────────────────────────────┘
```

**Design Decision:** Routing is done by code first; the LLM parser is optional:
- The `route` node in `shiokmart/backend.py` decides most turns with regex and `input_guard()`, with no LLM call
- `parse_intent()` runs only in the `interpret` node: product questions, when `ENABLE_LLM_ROUTING=true`, the agent loop is off, and the query is not an exact SKU
- Validation is deterministic (Pydantic schema, regex); the model cannot introduce an order ID or consignment that is not in the customer's text
- Budget is reserved before each LLM call; if it is exhausted, routing falls back to code
- Unsafe or out-of-scope questions caught by `input_guard()` are rejected without an LLM call

---

### Layer 4: **Agent Orchestration**

```
┌──────────────────────────────────────────────────────┐
│        LANGGRAPH AGENT (shiokmart/backend.py)        │
├──────────────────────────────────────────────────────┤
│                                                      │
│  START                                               │
│   ↓                                                  │
│  [route]  code only, no LLM                          │
│   ├─ input_guard(): refuse / hand off unsafe input   │
│   ├─ regex: order ID, refund ID, consignment, SKU    │
│   └─ fixed clarification replies                     │
│   ↓ (one of)                                         │
│  [agent]      ENABLE_AGENT_LOOP=true                 │
│   └─ LLM plans read-only tool calls (max 6),         │
│      fact_checker checks the draft (1 retry),        │
│      else deterministic ToolResult.render()          │
│  [interpret]  ENABLE_LLM_ROUTING=true, product only  │
│   └─ parse_intent(): LLM tags topic + query          │
│  [retrieve]   code only                              │
│   └─ EnquiryTools *_tool() → ToolResult.render()     │
│   ↓                                                  │
│  [respond]                                           │
│   ├─ output_guard(): block transaction claims,       │
│   │  redact PII                                      │
│   └─ record_trace(): tokens, cost, latency           │
│   ↓                                                  │
│  END                                                 │
│                                                      │
└──────────────────────────────────────────────────────┘
```

Without the agent loop, no LLM writes the answer text: `retrieve` builds it in code from the tool result. The exact branch conditions are in the graph below.

#### LangGraph node graph (as coded)

The graph built by `build_chatbot()` in [`shiokmart/backend.py`](../../shiokmart/backend.py) has 5 nodes. The conditions from `route` are checked in order (1 → 5).

```mermaid
flowchart TD
    START([START]) --> route

    route["route<br/>(regex routing + input_guard)"]
    agent["agent<br/>(run_agent_turn: AI tool loop<br/>+ fact check)"]
    interpret["interpret<br/>(parse_intent: AI tags the topic)"]
    retrieve["retrieve<br/>(code-only EnquiryTools lookup)"]
    respond["respond<br/>(output_guard + record_trace)"]

    route -- "1. answer already set<br/>(blocked / handoff / clarification)" --> respond
    route -- "2. plain allergen/halal label question<br/>on one product" --> retrieve
    route -- "3. ENABLE_AGENT_LOOP=true<br/>and not a confirmation reply" --> agent
    route -- "4. ENABLE_LLM_ROUTING=true, product intent,<br/>not a confirmation, query is not an exact SKU" --> interpret
    route -- "5. otherwise" --> retrieve

    agent -- "answer set" --> respond
    agent -- "no answer<br/>(agent failed / budget exhausted)" --> retrieve

    interpret -- "answer set<br/>(refused / clarification)" --> respond
    interpret -- "no answer<br/>(intent + IDs filled in)" --> retrieve

    retrieve --> respond
    respond --> END([END])

    CP[("SqliteSaver checkpointer<br/>outputs/chatbot.sqlite")] -.saves state after each step.- respond
```

- Every path ends at `respond`, so `output_guard` and trace logging run on every answer.
- `retrieve` is the code-only fallback when `agent` or `interpret` produces no answer.
- `agent` and `interpret` never both run in one turn: condition 3 is checked before condition 4.
- Plain allergen and halal label questions (condition 2) are answered by code, never by the LLM.

**Persistence:** 
- Messages stored in `outputs/chatbot.sqlite` (SqliteSaver)
- Traces stored in `outputs/traces.sqlite` (cost tracking)
- Checkpointing enables multi-turn & crash recovery

---

### Layer 5: **User Interface**

```
┌──────────────────────────────────────────┐
│    STREAMLIT APP (shiokmart/app.py)      │
├──────────────────────────────────────────┤
│                                          │
│  Entry Point: streamlit run shiokmart/app.py
│                                          │
│  Features:                               │
│  ├─ Multi-turn conversation history     │
│  ├─ Private conversation URL            │
│  ├─ Source citation display             │
│  ├─ Cost tracking (token usage)         │
│  ├─ API spend alerts                    │
│  └─ Error messages (honest degradation) │
│                                          │
│  Security:                               │
│  ├─ No customer auth (demo only!)       │
│  ├─ Conversation isolated by thread_id  │
│  ├─ PII redaction in display            │
│  └─ Read-only operations                │
│                                          │
└──────────────────────────────────────────┘
```

**Note:** This is a **private, single-operator demo only**. Do not expose publicly without:
- User authentication
- Encrypted persistence
- Data retention policies
- PDPA compliance review

---

## Component Interaction

### Sequence: Customer Asks "Is SM-1001 Halal?"

```
1. CUSTOMER
   └─→ Types: "Is SM-1001 halal?"
   
2. STREAMLIT (shiokmart/app.py)
   └─→ Calls: chatbot.invoke({"messages": [message]}, config)
   
3. LANGGRAPH route node (shiokmart/backend.py), code only
   ├─→ input_guard() finds nothing unsafe
   ├─→ Regex finds SKU SM-1001 and label topic "halal"
   └─→ Plain halal question on one product → retrieve
       (skips agent and interpret; no LLM call)
   
4. LANGGRAPH retrieve node → TOOLS (shiokmart/tools.py)
   └─→ Calls: product_enquiry_tool("SM-1001", read_label="halal")
       ├─→ repository.products("SM-1001")      (catalog row, MySQL)
       └─→ facts.lookup("SM-1001", "halal")    (verified_facts, MySQL)
   
5. VERIFIED FACTS (shiokmart/verified_facts.py)
   ├─→ Reads the human-checked label fact (no OCR at chat time)
   └─→ Missing or conflicting value → said plainly, never guessed
   
6. TOOLS (shiokmart/tools.py)
   └─→ Returns: ToolResult(outcome, answer, sources=[verified_facts
       citation, label image filename], image_sku="SM-1001")
       Answer text is built by code (ToolResult.render()), not an LLM
   
7. LANGGRAPH respond node (shiokmart/backend.py)
   ├─→ output_guard() blocks transaction claims, redacts PII
   ├─→ record_trace() logs tool, latency, cost to traces.sqlite
   └─→ SqliteSaver persists the turn to chatbot.sqlite
   
8. STREAMLIT (shiokmart/app.py)
   └─→ Displays: Answer + sources (INTERNAL_REVIEW_MODE also shows the label photo)
   
9. CUSTOMER
   └─→ Reads the halal status for SM-1001 with its sources.
```

---

## Data Model & Flow

### Database Schema (MySQL `shiokmart` schema)

**Four Read-Only Tables:**

```sql
-- Catalog (70 rows from replatforming)
catalog:
  sku | product_name | brand | unit_price | net_weight_g | storage_type | status

-- Orders (10,931 historical rows; customer_name and customer_phone revoked from reader)
orders:
  order_id (PK) | order_date | customer_name | customer_phone | order_total | shipping_fee | channel | status
  
-- Order Items (20,834 line items)
order_items:
  line_id (PK) | order_id (FK) | sku | qty | unit_price

-- Refunds (1,310 returns tracking rows; reason revoked from reader)
refunds:
  refund_id (PK) | order_id (FK) | refund_date | refund_amount | reason | status
```

**Why Read-Only?**
- Safer: Can't accidentally modify customer data
- Auditable: Database logs all queries
- Focused: Tools can only do what we designed
- Demo-safe: Restarts don't affect data integrity

---

### Data Sources

| Source | Format | Location | Update Frequency |
|--------|--------|----------|------------------|
| Product Database | MySQL | `localhost:3307` | Manual schema refresh |
| Product Labels | Images (JPG) | `data/images/product_labels/` | Manual (when SKU added) |
| Returns Policy | Text | `data/docs/policies/returns_policy_v3_draft.txt` | Manual (policy change) |
| Courier Manifest | CSV | `data/tabular/courier_manifest_jun2026.csv` | Manual (monthly) |
| Customer Reviews | JSONL | `data/docs/reviews/product_reviews.jsonl` | Manual (batch import) |
| 3PL Stock | XLSX | `data/tabular/3pl_stock_on_hand.xlsx` | Manual (inventory sync) |

**Conflict Resolution:**
- Product name: Database > Labels > Reviews
- Halal status: Labels (scanned image) > Database
- Price: Database > Labels > Historical data
- Stock: 3PL data (most current), Database secondary

---

## Technology Stack

### Backend

| Layer | Technology | Why |
|-------|-----------|-----|
| **Agent Orchestration** | LangGraph | Multi-turn, checkpointing, state management |
| **LLM** | ChatOpenAI (`gpt-4o-mini`) | Structured output, function calling, cost-effective (course endpoint) |
| **Embeddings** | OpenAI `text-embedding-3-small` | Semantic retrieval where needed |
| **Database** | MySQL 8.0 | Structured query, ACID, client provided schema |
| **OCR / Label Extraction** | Vision-Language Model + Tesseract (`pytesseract`) + `verified_facts.py` | Human-verified label facts with photo provenance |
| **Web Framework** | Streamlit | Rapid prototyping, no front-end coding |
| **Environment** | Conda | Reproducible Python + system packages (Tesseract) |
| **Containerization** | Docker (MySQL only) | Local MySQL for development |

### Observability

| Component | Tool | Purpose |
|-----------|------|---------|
| **Logging** | Python `logging` module | Trace tool calls, errors |
| **Persistence** | SQLite (SqliteSaver) | Message history, crash recovery |
| **Cost Tracking** | `langchain.callbacks.get_openai_callback()` | Token counting, spend monitoring |
| **Debugging** | LangSmith (optional) | Trace visualization, performance analysis |

---

## Design Decisions

### 1. **Read-Only Architecture**

**Decision:** No refund approvals; only information & policy explanation.

**Rationale:**
- ✅ Reduces risk (no accidental refunds)
- ✅ Simpler implementation (no approval workflows)
- ✅ Safer demo (can't break production)
- ✅ Aligns with client brief ("apply returns policy correctly")

**Alternative Considered:** Approvals with human-in-the-loop interrupts.  
**Why Rejected:** Would require persistence, audit trails, authorization framework — out of scope for capstone.

---

### 2. **Grounding Over Hallucination**

**Decision:** Every fact comes from a tool call at runtime.

**Rationale:**
- ✅ Deterministic & testable (repeatable behavior)
- ✅ Defensible answers (can prove where each fact came from)
- ✅ Demo-safe (no "the model made something up")
- ✅ Respects client brief ("truth lives on the labels")

**Implementation:**
- Tools fetch data at query time (not cached in prompts)
- System prompt forbids hallucination, but code enforces it
- Failed tools return "I couldn't check X" (honest degradation)

---

### 3. **Guardrails in Code, Not Prompts**

**Decision:** Safety rules are enforced by deterministic Python, not LLM instructions.

**Rationale:**
- ✅ Reliable (won't be bypassed by clever prompts)
- ✅ Auditable (can inspect the code)
- ✅ Fast (no extra LLM calls for validation)
- ✅ Testable (unit tests verify guardrails work)

**Example:**
```python
# ✅ GOOD: Deterministic guard
def input_guard(question: str) -> bool:
    if re.search(r'\b(?:phone|email|SSN|credit)\b', question, re.I):
        raise ValueError("PII detected")
    return True

# ❌ BAD: Relies on LLM
# System prompt says: "don't process questions with phone numbers"
# ... but user asks anyway, and model doesn't refuse
```

---

### 4. **Single-Operator Demo Only**

**Decision:** App does not implement user authentication or data protection.

**Rationale:**
- ✅ Focuses engineering effort on core Q&A agent
- ✅ Appropriate for capstone (not production)
- ✅ Honest about limitations (warning on UI)

**Future Steps (if deploying):**
- Add user authentication (OAuth, SSO)
- Encrypt conversations in transit & at rest
- Implement data retention & purge policies
- PDPA compliance review (personal data handling)

---

### 5. **Modular Package Structure**

**Decision:** Application code in `shiokmart/` package; entry point at root.

**Rationale:**
- ✅ Clear separation of concerns
- ✅ Enables future packaging/deployment
- ✅ Easier for agents to understand codebase
- ✅ Scalable for adding new modules

**Package Layout:**
- `shiokmart/config.py` — Configuration (no business logic)
- `shiokmart/data.py` — Data access (no tool logic)
- `shiokmart/verified_facts.py` — Human-verified label facts reader
- `shiokmart/tools.py` & `shiokmart/agent_tools.py` — Business tools & agent tool wrappers
- `shiokmart/refund_verifier.py` & `shiokmart/support_hours.py` — Deterministic refund rules & support hours
- `shiokmart/fact_checker.py` & `shiokmart/filler.py` — Claim/citation verification & response formatting
- `shiokmart/intent.py` — Intent routing (no tool execution)
- `shiokmart/guardrails.py` — Safety & PII redaction (no data access)
- `shiokmart/monitoring.py` — Token, cost & budget tracking (`outputs/traces.sqlite`)
- `shiokmart/backend.py` & `shiokmart/agent_loop.py` — LangGraph orchestration & agent loop
- `shiokmart/app.py` — Streamlit user interface (imports from package)

---

### 6. **Three-Layer Testing**

**Decision:** Unit tests (fast), integration tests (medium), conversation tests (slow).

**Rationale:**
- ✅ Fast feedback (run unit tests in 1 sec)
- ✅ Comprehensive coverage (unit + integration + E2E)
- ✅ Selective debugging (pinpoint where failures occur)

**Layers:**
1. **Unit** — Functions in isolation (guardrails, intent parsing)
2. **Integration** — Database & file access (MySQL, OCR, CSV)
3. **Conversation** — Full agent loop (multi-turn, tools, response)

---

## Constraints & Limits

### Performance

| Metric | Target | Rationale |
|--------|--------|-----------|
| **Per-query latency** | < 5 sec | Feels responsive to customer |
| **Concurrent users** | 1 (single-operator demo) | No concurrency framework |
| **Max message history** | 100 turns per session | SQLite scalability limit ~1GB |
| **Label file I/O** | < 100 ms | Image files cached by OS |

### Cost

| Component | Budget | Notes |
|-----------|--------|-------|
| **OpenAI API** | US$50 hard cap per team, whole project (course brief) | Tracked per member in `docs/spend/`; see `budget.yaml` |
| **MySQL** | $0 (local Docker) | Docker: free |
| **Tesseract OCR** | $0 (conda-installed) | Open-source, local |

### Data Protection

| Concern | Mitigation |
|---------|-----------|
| **Customer PII** | Phone/email redacted before persistence; not queried |
| **Order data** | Read-only database user (SELECT-only permissions) |
| **API keys** | `.env` in `.gitignore`, not committed to repo |
| **Conversation URLs** | Private, unguessable UUIDs (no enumeration) |

### Scalability

| If We Had to Scale | Action Needed |
|-------------------|--------------|
| > 1 operator | Add user authentication, multi-session management |
| Faster queries | Add vector embeddings for semantic search |
| Larger data | Migrate from SQLite to PostgreSQL |
| Deployment | Add CI/CD, containerization, monitoring |

---

## Future Improvements

### Phase 2 (Post-Demo)

**Vector Search for Labels**
- Embed label images & questions together
- Enable "find similar products" queries
- Reduce OCR brittleness

**Advanced Intent**
- Multi-step reasoning ("What allergens are in SM-1001 AND SM-1002?")
- Context carryover ("What's the refund deadline for that order?")

**Refund Approvals (Human-in-the-Loop)**
- Interrupt agent when refund request detected
- Operator approves/rejects in UI
- Log decisions for audit trail

### Phase 3 (Production)

**Deployment**
- Containerize (Dockerfile, docker-compose)
- CI/CD pipeline (GitHub Actions, automated tests)
- Monitoring (error logging, cost dashboards)

**Compliance**
- PDPA audit (personal data handling)
- Data retention policies (cleanup old conversations)
- Access controls (operator authentication)

**Performance**
- Caching (questions asked repeatedly)
- Query optimization (most-asked SKUs)
- Rate limiting (budget enforcement)

---

## Related Documents

| Document | Purpose |
|----------|---------|
| [AGENTS.md](../../AGENTS.md) | Team coding standards & AI development framework |
| [FOLDER_STRUCTURE_REVIEW.md](../review/FOLDER_STRUCTURE_REVIEW.md) | Project organization & hygiene audit |
| [CLIENT_BRIEF.md](../project-brief/CLIENT_BRIEF.md) | Customer requirements (read-only, cite sources) |
| [HARNESS_CHECKLIST.md](../project-brief/HARNESS_CHECKLIST.md) | Demo day evaluation criteria |
| [data_quality_report.md](../data/data_quality_report.md) | Data issues found & fixes applied |
| [er_diagram.md](../data/er_diagram.md) | Database schema (Mermaid) |
| [domain_model.md](./domain_model.md) | Business entities & relationships |
| [solution_architecture_design.md](./solution_architecture_design.md) | High-level architecture (Mermaid) |

---

**Version History**

| Date | Version | Notes |
|------|---------|-------|
| 2026-11-05 | 0.1 | Initial architecture (Week 1) |
| 2026-11-08 | 0.2 | Added package layer, guardrails detail (Week 2) |
| 2026-11-20 | 0.3 | Synced entry point (`shiokmart/app.py`), full module layout, `gpt-4o-mini`, and verified-facts OCR pipeline (Week 3) |
| 2026-11-21 | 0.4 (planned) | Post-demo lessons learned |

---

**Document Owner:** Team5 + Copilot Code Review  
**Last Reviewed:** 2026-11-20  
**Next Review:** After demo (2026-11-21)
