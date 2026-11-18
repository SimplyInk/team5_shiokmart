# Track B Design: LangGraph Agent Loop & Fact Checker (Post-Demo)

**Status:** Proposed (Post-Demo, after 2026-11-21) | **Pre-Freeze Impact:** None (zero code changes before 2026-11-19)

---

## 1. Goal & Motivation

Track A (`feat/routing-guardrails`) closes immediate pre-demo gaps on top of the deterministic regex router (`shiokmart/backend.py`). However, a single-turn regex router cannot plan multi-source enquiries (e.g., *"Is the Milo in my order 10023 halal?"* → `get_order` → `get_label_fact`) or handle open-ended follow-ups without growing heuristic rules.

Track B replaces the regex router with a **constrained LangGraph tool-calling agent loop** (`gpt-4o-mini`), guarded by deterministic code before and after the model runs, and gated behind a feature flag until it passes all evaluation criteria.

---

## 2. Target Architecture

```mermaid
flowchart TD
    U["User Message (redact PII + 2,000 char limit)"] --> IG["[1] Input Guard (code: narrow phrases, SQL/write bans)"]
    IG -->|refused / handoff / not_found| OUT["[5] Output Guard & Trace"]
    IG -->|allowed| FLAG{"ENABLE_AGENT_LOOP == true?"}
    FLAG -->|false| REGEX["Track A Regex Router (fallback)"]
    FLAG -->|true| AGENT["[2] LangGraph Agent Loop (gpt-4o-mini, <=6 tool calls)"]
    AGENT <-->|Pydantic-validated args| TOOLS["Typed Read-Only Tools (8 tools)"]
    AGENT --> FC["[3] Deterministic Fact Checker (SKUs, IDs, amounts, dates, statuses, sources)"]
    FC -->|pass| HG{"[4] Hand-off / Undetermined / Safety?"}
    FC -->|fail: retry 1x| AGENT
    FC -->|fail 2x: fallback| TMPL["Fixed-Template Render (ToolResult.render)"]
    TMPL --> HG
    HG -->|yes| INT["LangGraph interrupt() -> Staff Approval Ticket"]
    HG -->|no| OUT
```

---

## 3. Typed Read-Only Tool Wrappers

Wrap `EnquiryTools` (`shiokmart/tools.py`), `CommerceRepository` (`shiokmart/data.py`), `VerifiedFactsReader` (`shiokmart/verified_facts.py`), and `LocalSources` with Pydantic-validated argument schemas. All tools remain strictly read-only.

| Tool | Pydantic Arguments | Backing Source | Notes |
|---|---|---|---|
| `search_products` | `query: str` (max 160 chars) | `shiokmart.catalog` | Add typo/plural tolerance or in-memory/fuzzy matching across the 70 products; returns candidate SKUs only, never guesses. |
| `get_product` | `sku: str` (`SMX?-\d{3,4}`) | `shiokmart.catalog` | Price, weight, label storage (when verified), status, and the `SMX-` alias note (an `SMX-` code is answered as its `SM-` twin). |
| `get_label_fact` | `sku: str`, `category: str`, `batch: str = ""` | MySQL `verified_facts` (`fact` / `gap`) | Reads Stage 4 verified label facts only; preserves ambiguous-date and conflict disclosures. |
| `get_stock` | `sku: str` | 3PL Excel snapshot | Reports QOH, QC hold, damaged flags, and snapshot date read from the file. |
| `get_reviews` | `sku: str`, `topic: str = ""` | `product_reviews.jsonl` | Returned with `"customer opinion"` framing; never treated as a safety source. |
| `get_order` | `order_id: int \| None`, `consignment: str \| None` | `shiokmart.orders`, `order_items`, courier CSV | Excludes customer name/phone; courier CSV takes precedence on delivery status. |
| `get_refund_records` | `order_id: int`, `query: str = ""` | `shiokmart.refunds` | Wraps `refund_enquiry_tool(..., query=query)` (PR #38 3-layer eligibility check in code). |
| `get_refund_policy` | *(none)* | `data/docs/policies/` | Wraps `refund_policy_tool()`: returns a **one-line source/summary for customers** (full clause list is staff-only via `hide_staff_notes`, preventing B9 clause leaks). |

**Untrusted text rule:** Review text and OCR/label text stay inside tool results only (never injected into the system prompt).

---

## 4. Agent Loop & Controls

- **Model & Limits:** `ChatOpenAI(model="gpt-4o-mini", temperature=0, timeout=15, max_retries=0)`, max **6 tool calls** per turn, reusing `intent.reserve` / `llm_calls` cost accounting.
- **State:** Stored in the existing `SqliteSaver` checkpointer (`outputs/chatbot.sqlite`), adding `current_sku` and `current_order_id` slots so follow-ups like `"it"` and `"that order"` resolve deterministically.
- **Feature Flag:** `ENABLE_AGENT_LOOP=false` by default (and pinned `false` in `tests/conftest.py` and `tests/test_golden.py`). Track A's router (`route()` + `interpret()`) remains the default fallback on any `OpenAIError`, budget limit, or repeated fact-checker failure.
- **Unit Tests:** All new Track B tests use `unittest.mock.patch` (no `pytest-mock` / `mocker` dependency).
- **Cost Estimate:** ~3 model calls/turn (~7,500 input + ~600 output tokens) ≈ **US$0.0015/turn** (~US$1.50 for 1,000 test/demo turns, well within the US$50 team cap).

---

## 5. Deterministic Fact Checker (~50 LOC)

Runs in code on every model draft before reaching the customer:
1. Extract all SKUs (`SMX?-\d+`), order IDs, consignment numbers (`SG\d{10}`), SGD amounts, dates, status words, and cited sources from the draft.
2. Verify every extracted item and source appears in the current turn's tool outputs/citations.
3. Verify business-rule invariants (e.g., draft cannot claim `"eligible"` if `get_refund_records` / policy code returned `"undetermined"`).
4. **On failure:** Re-prompt the model once with the exact unsupported items; if the second draft also fails, fall back to the deterministic `ToolResult.render()` template.
5. **Telemetry:** Log `unsupported_claim_rate` per run in `outputs/traces.sqlite`.

---

## 6. Human-in-the-Loop Hand-off Gate (`interrupt()`)

- When a turn ends in `handoff` (allergy/safety, bundle), `undetermined`, or a data conflict, call LangGraph `interrupt()` to create a hand-off ticket containing the reason, tool results, and `thread_id`.
- Staff review/approve the ticket in the internal view before notifying the customer. The chatbot remains read-only (no write actions on orders or refunds).

---

## 7. Evaluation Gate (Before Replacing Regex Router)

Because LLM tool calling is non-deterministic, run each evaluation set **3 times** and report the **worst run**:

| Suite | Size | Source | Pass Gate |
|---|---|---|---|
| **Traps & Safety** | 51+ | `tests/golden_cases.json` | 100% pass (no regression vs. Track A) |
| **Normal Questions** | ~50 | Paraphrases, typos, `"brown sugar"`, `"low fat milk"`, `"1.5kg"` | **0 false refusals**; task success ≥ Track A |
| **Multi-Step** | ~15 | Order → item → label, courier → refund, `"it"` follow-ups | **Task success ≥ 80%** |

**Recorded metrics:** task success, false-refusal rate, `unsupported_claim_rate`, tool calls/turn, latency, and USD cost.
