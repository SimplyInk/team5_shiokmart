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

### Layers 1 and 2: Data sources and business logic

Two things happen to data in this system, so there are two diagrams: how label facts are **built** (before the demo), and how every source is **read** (when a customer asks).

#### How label facts are built (as built)

Only the product label photos go through a staged pipeline. Label answers are safety-critical (halal, allergens), so a person decides each field before it is used.

```mermaid
flowchart LR
    P["Label photos<br/>data/images/product_labels/<br/>64 files"] --> S1["Stage 1<br/>Tesseract OCR + VLM readings<br/>scripts/stage1"]
    S1 --> ST[("db/product_labels.db<br/>readings, verification,<br/>manual_checks")]
    ST --> S2["Stage 2<br/>rule checks, no API<br/>scripts/stage2"]
    S2 --> ST
    ST --> S3["Stage 3<br/>human review page<br/>scripts/stage3"]
    S3 --> ST
    ST --> S4["Stage 4<br/>distil facts and gaps<br/>scripts/stage4/distil.py"]
    S4 --> B[("db/stage4_build.db")]
    B --> PUB["publish.py<br/>writer account"]
    PUB --> VF[("MySQL verified_facts<br/>fact, gap")]
```

Stage 5 is the chatbot read path (next diagram). It reads only what stage 4 published, never the photos, the review store or the OCR text (`docs/data/etl/label-to-chatbot-spec.md` §3).

#### How data is read at chat time

```mermaid
flowchart LR
    subgraph DIRECT["Read directly, cleaned in code at read time"]
        MY[("MySQL shiokmart<br/>catalog, orders,<br/>order_items, refunds<br/>read-only user")]
        FILES["Files in data/<br/>returns policy, courier CSV,<br/>3PL stock xlsx, reviews JSONL"]
    end
    subgraph BUILT["Built by the label pipeline"]
        VF[("MySQL verified_facts<br/>label facts only<br/>reader account")]
    end

    MY --> DATA["data.py<br/>CommerceRepository"]
    FILES --> LS["data.py<br/>LocalSources"]
    VF --> VFR["verified_facts.py<br/>VerifiedFactsReader"]
    DATA --> TOOLS["tools.py<br/>EnquiryTools, ToolResult<br/>(answers with citations)"]
    LS --> TOOLS
    VFR --> TOOLS
    PH["Label photo"] -.display only, internal mode.-> UI["app.py<br/>Streamlit"]
    TOOLS --> UI
```

`config.py` supplies settings to the data layer and to `VerifiedFactsReader`.

#### Current limits of the data pipeline

- The staged pipeline (stages 1 to 4, with human review) was built for the label photos only.
- The other sources (orders, refunds, catalogue, courier file, 3PL stock, reviews, returns policy) are not run through separate stores. They are read directly and cleaned in code when the chatbot reads them (`shiokmart/data.py`): `SMX-` twins resolved to their `SM-` twin, the courier `SM-` order prefix matched to the order, 3PL weights read from the kg column, and reviews deduplicated.
- Each trap and how it is handled is listed in [data_quality_report.md](../data/data_quality_report.md).
- [`data_stores.md`](./data_stores.md) describes the target layout (one store per stage, a quality store, a vector index). It is a draft, and most of it is not built.
- Stages 1 to 3 currently share one store, `db/product_labels.db` (`docs/data/etl/pipeline-spec.md`, status line).

**Tools** (`shiokmart/tools.py`, class `EnquiryTools`): `product_enquiry_tool`, `order_enquiry_tool`, `refund_enquiry_tool`, `refund_by_id_tool`, `refund_policy_tool`. Each returns a `ToolResult` with its sources.

**Safety layer** (`shiokmart/guardrails.py`): `input_guard()` and `output_guard()` use deterministic regex, and `redact()` removes personal data. The graph in `backend.py` calls them: `input_guard` in `route`, `output_guard` in `respond`.

**Access control:** Read-only. The MySQL reader accounts cannot read `customer_name`, `customer_phone` or the refund reason.

**Data consistency rules:**
- Database is source of truth for orders, product names, and prices
- Labels are source of truth for ingredients, allergens, halal status, and expiry
- Policies: system honours whichever of v2 (14-day website policy) and v3 (draft) is more generous to the customer
- Conflicts are explicit in answers

**Key principle:** each layer is independent. Tools call data access, which calls config. No circular dependencies.

---

### Layer 3: **Intent & Routing**

`shiokmart/intent.py` turns a customer question into a `ParsedIntent` (Pydantic model):
- Intent is one of `product`, `order`, `refund` or `unsupported`
- It extracts `product_query`, `order_id` and similar fields
- It validates the format and the budget limits before the result is used

**Design Decision:** Routing is done by code first; the LLM parser is optional:
- The `route` node in `shiokmart/backend.py` decides most turns with regex and `input_guard()`, with no LLM call
- `parse_intent()` runs only in the `interpret` node: product questions, when `ENABLE_LLM_ROUTING=true`, the agent loop is off, and the query is not an exact SKU
- Validation is deterministic (Pydantic schema, regex); the model cannot introduce an order ID or consignment that is not in the customer's text
- Budget is reserved before each LLM call; if it is exhausted, routing falls back to code
- Unsafe or out-of-scope questions caught by `input_guard()` are rejected without an LLM call

---

### Layer 4: **Agent Orchestration**

`shiokmart/backend.py` builds a LangGraph graph with five nodes:
- **`route`**: code only. `input_guard()`, regex for order ID, refund ID, consignment and SKU, and fixed clarification replies.
- **`agent`**: only when `ENABLE_AGENT_LOOP=true`. The LLM plans read-only tool calls (at most 6). `fact_checker` checks the draft with one retry, otherwise the answer is the deterministic `ToolResult.render()`.
- **`interpret`**: only when `ENABLE_LLM_ROUTING=true`, for product questions. `parse_intent()` has the LLM tag the topic and query.
- **`retrieve`**: code only. `EnquiryTools` `*_tool()` calls, rendered by `ToolResult.render()`.
- **`respond`**: `output_guard()` blocks transaction claims and redacts PII, and `record_trace()` logs tokens, cost and latency.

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

Streamlit app (`shiokmart/app.py`), started with `streamlit run shiokmart/app.py`.

**Features:**
- Multi-turn conversation history and a private conversation URL
- Source citation display, token usage and API spend alerts
- Error messages that say what could not be checked (honest degradation)

**Security:**
- No customer authentication (demo only)
- Conversations are isolated by `thread_id`
- PII is redacted in the display, and operations are read-only

**Note:** This is a **private, single-operator demo only**. Do not expose publicly without:
- User authentication
- Encrypted persistence
- Data retention policies
- PDPA compliance review

---

## Component Interaction

### Sequence: Customer Asks "Is SM-1001 Halal?"

A plain allergen or halal question on one product is answered by code. No LLM is called.

```mermaid
sequenceDiagram
    actor C as Customer
    participant UI as Streamlit (app.py)
    participant RT as route (backend.py)
    participant RE as retrieve (backend.py)
    participant T as EnquiryTools (tools.py)
    participant DB as MySQL catalog
    participant VF as verified_facts
    participant RS as respond (backend.py)

    C->>UI: "Is SM-1001 halal?"
    UI->>RT: chatbot.invoke(message)
    Note over RT: input_guard finds nothing unsafe.<br/>Regex finds SKU SM-1001 and topic halal.<br/>No LLM call.
    RT->>RE: plain halal question on one product
    RE->>T: product_enquiry_tool("SM-1001", read_label="halal")
    T->>DB: repository.products("SM-1001")
    DB-->>T: catalog row
    T->>VF: facts.lookup("SM-1001", "halal")
    VF-->>T: published fact, or a gap
    Note over T: A missing or conflicting value is said plainly, never guessed.<br/>Answer text is built by ToolResult.render(), not an LLM.
    T-->>RE: ToolResult (outcome, answer, sources, image_sku)
    RE->>RS: answer and sources
    Note over RS: output_guard blocks transaction claims and redacts PII.<br/>record_trace logs tool, latency and cost.<br/>SqliteSaver saves the turn.
    RS-->>UI: answer with sources
    UI-->>C: answer with citation (internal mode also shows the label photo)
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
| Label Facts | MySQL `verified_facts` (`fact`, `gap`) | Published by stage 4 of the label pipeline; read through `verified_facts.py` | Manual (new publish) |
| Returns Policy | Text | `data/docs/policies/returns_policy_v3_draft.txt` | Manual (policy change) |
| Courier Manifest | CSV | `data/tabular/courier_manifest_jun2026.csv` | Manual (monthly) |
| Customer Reviews | JSONL | `data/docs/reviews/product_reviews.jsonl` | Manual (batch import) |
| 3PL Stock | XLSX | `data/tabular/3pl_stock_on_hand.xlsx` | Manual (inventory sync) |

**Conflict Resolution:**
- Product name: Database > Labels > Reviews
- Halal status: Verified label facts (from the scanned photo) > Database
- Price: Database > Labels > Historical data
- Stock: 3PL data (most current), Database secondary

---

## Technology Stack

### Backend

| Layer | Technology | Why |
|-------|-----------|-----|
| **Agent Orchestration** | LangGraph | Multi-turn, checkpointing, state management |
| **LLM** | ChatOpenAI (`gpt-4o-mini`) | Structured output, function calling, cost-effective (course endpoint) |
| **Embeddings** | Not used in the current code | Vector search is listed under Future Improvements |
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
| **Cost Tracking** | Budget reservation before each LLM call and usage records in `outputs/traces.sqlite` (`llm_calls` table); summaries in `shiokmart/monitoring.py` | Spend monitoring against the budget |
| **Request traces** | `record_trace()` in `shiokmart/backend.py` | Tool, latency and cost for each turn |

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

**Example (illustrative sketch; the real `input_guard()` in `shiokmart/guardrails.py` returns an `(outcome, message)` pair or `None`, and also enforces the 2,000-character limit):**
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

These are targets. No automated benchmark measures them yet, and the 100-turn limit is not enforced in code.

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
| 2026-11-20 | 0.3.1 | Layer boxes and the query sequence converted to Mermaid; label pipeline and chat-time data diagrams added; current limits of the data pipeline stated; source list, tech stack and observability rows corrected against the code |
| 2026-11-21 | 0.4 (planned) | Post-demo lessons learned |

---

**Document Owner:** Team5 + Copilot Code Review  
**Last Reviewed:** 2026-11-20  
**Next Review:** After demo (2026-11-21)
