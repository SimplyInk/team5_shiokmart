# Critical Assessment: Chatbot Routing & Deterministic RAG Architecture

**Date:** 2026-11-19  
**Scope:** `shiokmart/backend.py`, `shiokmart/guardrails.py`, `shiokmart/agent_loop.py`, `shiokmart/data.py`  
**Triggered by:** Manual QA findings on `TC-SM-P-002` and `TC-SM-P-003`

---

## Executive Summary

**Yes — the chatbot has a structural routing issue.** Both `TC-SM-P-002` and `TC-SM-P-003` are symptoms of the same design flaw in [shiokmart/backend.py](../../shiokmart/backend.py): the upfront regex router `route()` performs **both** safety gating and brittle intent/entity filtering, and **short-circuits before any retrieval, LLM intent parser, or agent loop can run**.

Moving to a **`Safety Guard → Intent/Entity Extraction → Deterministic Fan-out → Deterministic Fan-in`** pipeline is fully aligned with the project's deterministic RAG and cross-source requirements—provided the **Fan-in** step (source precedence, conflict detection, policy eligibility, and citations) remains strictly deterministic Python code rather than an LLM judgment step.

---

## 1. What the Chatbot Actually Does Today

The chatbot does **not** currently follow an `Intent Classification → Fan-out → Fan-in` pattern. In [`build_chatbot()`](../../shiokmart/backend.py#L673-L696), the LangGraph flow is:

```text
START ─▶ route() [regex]
            ├─ if answer is set ─▶ respond ─▶ END   (bypasses agent, interpret, retrieve)
            ├─ elif agent_loop_enabled() ─▶ agent (iterative tool loop, up to 6 calls + fact_checker) ─▶ respond
            ├─ elif LLM routing enabled & non-SKU product ─▶ interpret ─▶ retrieve ─▶ respond
            └─ else ─▶ retrieve (1 deterministic tool) ─▶ respond
```

### Concrete Issues in the Current Design

1. **`route()` short-circuits valid queries before the LLM or tools ever see them:**
   - **False handoff (`TC-SM-P-002`):**
     - Query: *"Does the Otah Fish Crackers have shellfish in it? My kid is allergic to prawns, pls check properly."*
     - `allergy_residual()` ([shiokmart/guardrails.py](../../shiokmart/guardrails.py#L143-L164)) assumes *every* word in an allergy question is either in a hardcoded `ALLOWED_WORDS` set or part of an exact `AND`-matched product name.
     - Casual words not in `ALLOWED_WORDS` (`"pls"`, `"properly"`) remain in `residual`, causing `catalog_lookup("otah fish crackers pls properly")` to return `[]`, which `route()` immediately converts into `HANDOFF_COMPLAINT` ([shiokmart/backend.py](../../shiokmart/backend.py#L317-L333)).
   - **False order routing (`TC-SM-P-003`):**
     - Query: *"Thinking to order the frozen pineapple tart balls for a party next month. what's the expiry date ah?"*
     - `ORDER_CUES` matches any `\border\w*\b` ([shiokmart/backend.py](../../shiokmart/backend.py#L278)) and immediately returns `"Please provide the order ID or SG consignment number."` ([shiokmart/backend.py](../../shiokmart/backend.py#L341-L356)), ignoring that `"Thinking to order ..."` is pre-purchase intent and `"expiry date"` is a product label topic.
   - **Agent Loop On/Off produces the exact same failure:**
     - Because `next_step()` checks `if state.get("answer"): return "respond"` first ([shiokmart/backend.py](../../shiokmart/backend.py#L680-L684)), enabling `ENABLE_AGENT_LOOP` has zero effect whenever `route()` misfires.

2. **Brittle keyword-stripping in Rules Mode (`product_query()`):**
   - When `interpret` and `agent` are off, [`product_query()`](../../shiokmart/backend.py#L249-L265) strips a fixed list of stop-words and sends the remainder to `CommerceRepository.products()`, which requires **every remaining word** to appear in `product_name` ([shiokmart/data.py](../../shiokmart/data.py#L99-L106)). Any extra conversational word (`"party"`, `"next month"`, `"ah"`) breaks catalog lookup.

3. **Single-tool `retrieve()` vs. iterative `agent` loop:**
   - With Agent Loop Off, `retrieve()` can only call one top-level tool (`product_enquiry_tool`, `order_enquiry_tool`, or `refund_enquiry_tool`), which struggles on cross-intent questions (e.g., *"Is the Milo in my order 10023 halal?"* — noted in [track_b_agent_loop_design.md](../architecture/track_b_agent_loop_design.md#L9)).
   - With Agent Loop On, [`run_agent_turn()`](../../shiokmart/agent_loop.py#L1-L6) *can* call multiple tools, but only if `route()` does not prematurely terminate the turn.

---

## 2. Does `Intent Classification → Fan-out → Fan-in` Meet the Deterministic RAG Requirement?

### Clarification on "No Cross-Referencing During Runtime"

- **Runtime cross-source answering IS required:** [CLIENT_BRIEF.md](../project-brief/CLIENT_BRIEF.md#L45) notes *"Marking signal (what the client cares about): correct answers on messy cross-source questions"*, and [CHECKPOINTS.md](../project-brief/CHECKPOINTS.md#L20) requires *"cross-source questions answered at query time"*.
- What the project **prohibits** is **non-deterministic / LLM-invented cross-referencing at runtime** (e.g. letting the LLM guess how to reconcile conflicting sources, infer `SM-` vs `SMX-` twins, or decide refund eligibility from memory). All source precedence, conflict detection, and policy rules must be **deterministic Python code** over pre-cleaned ETL data ([solution_architecture_design.md](../architecture/solution_architecture_design.md#L56)).

### Verdict

> **Yes — `Intent Classification → Fan-out → Fan-in` meets the deterministic RAG requirement *if and only if* the Fan-in verification/reconciliation step is deterministic Python code (not an LLM), and Fan-out only queries pre-cleaned, read-only sources.**

### Target Stage Responsibilities

| Stage | Deterministic? | What It Must / Must Not Do |
| :--- | :--- | :--- |
| **0. Safety Guard (`input_guard`)** | **Yes (100% Python)** | Block/handoff *only* clear safety/scope triggers (PII requests, writes, symptoms, complaints, medical/demographic judgements). Must **not** reject queries just because of unknown filler words (`"pls"`, `"properly"`) or ambiguous verbs (`"to order"`). |
| **1. Intent & Entity Extraction** | **Rules or constrained LLM (`parse_intent`)** | Classify intent (`product`, `order`, `refund`, `cross_source`) and extract clean entities (SKU, order ID, product name). Never invent IDs/SKUs absent from user text. |
| **2. Fan-out (Verified Fact Retrieval)** | **Yes (read-only tools)** | Fetch structured facts + citations from the relevant sources (`catalog`, `label_checked.json`, `orders`, `courier CSV`, `refunds`, `policy`). No LLM-generated facts or ad-hoc SQL. |
| **3. Fan-in (Deterministic Check & Merge)** | **Yes (100% Python)** | Apply deterministic precedence & conflict rules (e.g., `courier` vs `orders`, `catalog` vs `label`, `SM-` vs `SMX-`, 3-layer refund eligibility), attach `SUITABILITY_NOTE` if allergy-related, and run `output_guard()`. **Do not** let an LLM decide whether requirements/policies are met. |
| **4. Response Rendering** | **Template or Fact-Checked LLM** | Render `ToolResult.render()` directly, or format with an LLM + `fact_checker.check_facts()` falling back to `ToolResult.render()`. |

---

## 3. Bottom Line

- **Yes, the current chatbot has a structural routing bug:** `route()` in [shiokmart/backend.py](../../shiokmart/backend.py) is too eager to short-circuit on imperfect regexes (`allergy_residual`, `ORDER_CUES`), which breaks valid product enquiries and prevents `agent_loop` / `interpret` from ever running on them.
- **Moving to `Safety Guard → Intent/Entity Extraction → Deterministic Fan-out → Deterministic Fan-in` is fully aligned** with the project's deterministic RAG and cross-source requirements—provided **Fan-in** (conflict checks, precedence, policy eligibility, and citations) remains strictly deterministic Python rather than an LLM judgment step.

---

## 4. Effort Analysis

Given the project timeline (demo/review on `2026-11-21`) and the existing 93-case test suite in [tests/golden_cases.json](../../tests/golden_cases.json), there are two realistic paths with very different effort and risk profiles:

### Option A — Targeted Fix in `route()` & `guardrails.py` (Recommended Pre-Demo)

- **Estimated Effort:** **1–2 hours**
- **Risk:** **Low** (localized changes, minimal blast radius on existing golden tests)

| Task | Files | Effort |
| :--- | :--- | :--- |
| 1. Fix `allergy_residual()` / `route()` false handoff (`TC-SM-P-002`: allow common shorthand/filler like `pls`, `properly`, or avoid hard-handoff when a catalog product is still identifiable) | [shiokmart/guardrails.py](../../shiokmart/guardrails.py), [shiokmart/backend.py](../../shiokmart/backend.py#L317-L333) | ~20–30 min |
| 2. Fix `ORDER_CUES` hijacking pre-purchase product queries (`TC-SM-P-003`: don't route `"to order"` to `order` clarification when no order/consignment ID is present and `label_topics(text)` / `SKU_IN_TEXT` matches) | [shiokmart/backend.py](../../shiokmart/backend.py#L278), [shiokmart/backend.py](../../shiokmart/backend.py#L341-L356) | ~20–30 min |
| 3. Handle conversational filler in `product_query()` (for Rules Mode when LLM/Agent Loop is off) | [shiokmart/backend.py](../../shiokmart/backend.py#L249-L265) | ~15 min |
| 4. Add golden/unit regression tests (`TC-SM-P-002`, `TC-SM-P-003`) & run `pytest` + [scripts/eval_track_b.py](../../scripts/eval_track_b.py) | `tests/`, `scripts/` | ~30–45 min |

**Trade-off:** Fixes both reported bugs cleanly and keeps all allergy-safety tests intact, though it does not eliminate the underlying regex-first coupling if new unseen phrasings appear later.

### Option B — Full Refactor to `Safety Guard → Intent/Entity → Deterministic Fan-out → Deterministic Fan-in`

- **Estimated Effort:** **1–2 developer days (8–14 hours)**
- **Risk:** **Medium–High** (touches core LangGraph state, routing, tool orchestration, and all eval suites)

| Task | Files | Effort |
| :--- | :--- | :--- |
| 1. **Decouple `input_guard` from `route()`:** Move `ORDER_CUES` / `allergy_residual` out of the hard short-circuit path so only true safety/scope/write/PII triggers bypass downstream nodes. | [shiokmart/backend.py](../../shiokmart/backend.py), [shiokmart/guardrails.py](../../shiokmart/guardrails.py) | ~2–3 hrs |
| 2. **Unify Intent & Entity Extraction:** Upgrade `parse_intent()` (and deterministic fallback) to emit structured targets (`intent`, `skus`, `product_query`, `order_id`, `refund_id`, `consignment`, `topics`) even for colloquial/Singlish queries. | [shiokmart/intent.py](../../shiokmart/intent.py), [shiokmart/backend.py](../../shiokmart/backend.py) | ~2–3 hrs |
| 3. **Implement Explicit Fan-out & Deterministic Fan-in:** Allow multi-source read-only retrieval (e.g., `order` → `items` → `labels`), then run a single deterministic Python Fan-in verifier (precedence, conflicts, refund eligibility, `SUITABILITY_NOTE`, `output_guard`) producing a structured `ToolResult`. | [shiokmart/backend.py](../../shiokmart/backend.py), [shiokmart/tools.py](../../shiokmart/tools.py) | ~3–4 hrs |
| 4. **Align Track B (`agent_loop.py`) & Checkpointing:** Ensure `SqliteSaver` state (`confirmed_sku`, `order_id`, `candidates`) and `fact_checker` stay consistent across both modes without exceeding token/latency budgets. | [shiokmart/agent_loop.py](../../shiokmart/agent_loop.py) | ~1–2 hrs |
| 5. **Full Regression & 3x Eval Tuning:** Re-run `test_guardrails.py`, `test_sources_and_tools.py`, `test_conversation.py`, all 93+ `golden_cases.json` cases, and 3x runs of [scripts/eval_track_b.py](../../scripts/eval_track_b.py), fixing edge-case regressions (especially allergy-handoff vs. allergy-label boundaries). | `tests/`, `scripts/` | ~2–3 hrs |

### Recommendation

- **Before demo (`2026-11-21`):** Do **Option A** (1–2 hrs) so `TC-SM-P-002`, `TC-SM-P-003`, and Rules/Agent-Loop parity are fixed with near-zero regression risk.
- **Post-demo / dedicated sprint:** Execute **Option B** if you want the clean `Safety Guard → Intent/Entity → Deterministic Fan-out → Deterministic Fan-in` architecture long-term.
