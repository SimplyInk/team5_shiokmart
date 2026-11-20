# CS Assist UI — Solution Architecture and Design

> **Historical PDR Snapshot (5–7 Nov 2026):** This document preserves the Preliminary Design Review state and pre-refactor filenames (`langraph_rag_backend.py`, `shiokmart_tools.py`, `shiokmart_data.py`). For the current `shiokmart/` module layout and post-17-Nov client rulings, see [ARCHITECTURE.md](ARCHITECTURE.md) and [client_rulings_17nov.md](../data/client_rulings_17nov.md).

**Status:** Draft for project design review (historical PDR snapshot)  
**Date:** 5 November 2026  
**Purpose:** Describe the proposed Streamlit chatbot, LangGraph orchestration, three enquiry MVPs, data dependencies, security controls, and unresolved decisions. This document preserves unresolved items as open decisions.

### Implementation decisions (7 November 2026)

The user approved a read-only, conservative private demo with local label reads,
manual-review responses for Halal/allergy/bundle questions, and undetermined refund
eligibility when evidence or policy conflicts remain. These are demo defaults,
not resolution of the outstanding production decisions below.

- `langraph_rag_backend.py` implements route -> enquiry retrieval -> guarded response,
  with typed state and SQLite checkpointing. `shiokmart_tools.py` owns the three
  structured enquiry functions; `shiokmart_data.py` owns parameterized MySQL reads
  and validated local CSV, policy and on-demand OCR access.
- MySQL schema is `shiokmart`; joins use `orders.order_id`, `order_items.order_id`
  and `refunds.order_id`. Courier `SM-<order_id>` is normalized in code.
  Customer name/phone are omitted entirely rather than inventing the TBC name mask.
- Product candidates require explicit confirmation; duplicate-name SMX records
  are suppressed only when a current SM candidate exists. Multiple current
  candidates still require selection. Confirmed product facts are re-read each turn.
- Order delivery trusts a matching valid courier record over orders; no courier
  match falls back to orders, but an unavailable/malformed CSV does not masquerade
  as no match. Conflicting multiple shipments are undetermined.
- Refund status always comes from refunds. Status gating is implemented, but a
  positive eligibility decision remains blocked by the draft policy and missing
  item/report/delivery evidence. The draft's more-generous-window conflict is made
  explicit. No refund transaction or completed human transfer is claimed.
- Generic PDF ingestion and public web search are removed to prevent unapproved
  policy/data overrides. Label transcriptions are local, confidence-gated and
  unverified; physical-batch discrepancies require manual verification.
- LLM routing is on by default (`ENABLE_LLM_ROUTING=true`). Rules-based routing is
  the fallback: it runs when the LLM call fails, the budget is used up, or the model
  returns an invalid answer. Set `ENABLE_LLM_ROUTING=false` (or use the Rules Mode
  toggle) to run rules only. The LLM intent parser (`shiokmart/intent.py`) was
  approved and is implemented; it receives only the current
  redacted customer enquiry, never business records/documents/images or history.
  It requires a locally entered course key/endpoint and explicit pricing.
  Budget reservations are transactional, timeout reservations are retained, and
  request IDs link actual token/cost metadata to traces. Model-suggested identifiers
  are checked against the input. Safety rules and product confirmation cannot be
  bypassed. Final wording stays local; model response composition is not used.
- The supplied dump uses `REFUNDED`, while the design mentions `REFUND`; both
  trigger refunds-table retrieval, with the original orders status preserved.
- The source files are used where the team zip puts them (`data/images/product_labels/`, `data/tabular/`). Nothing is copied or renamed.
- Metadata-only request traces record tool, outcome and latency; checkpoint state
  retains redacted chat text. Both live in ignored `outputs/`. Private URLs resume
  the current conversation, but are not authorization. This app must remain a
  loopback-only, single-operator demo until customer verification, encrypted state,
  retention, policy approval and requirement 3.6 are completed.

## 1. Executive summary

CS Assist UI is a customer-facing chatbot built with a **Streamlit frontend** and a **LangGraph backend**. The LangGraph workflow routes each turn to one of three enquiry-specific tool functions: Product Enquiry, Order Enquiry, or Refund Enquiry. The tools perform controlled retrieval and deterministic business-rule checks. The LLM interprets the customer’s message and composes responses grounded in tool results; it does not decide status precedence or refund eligibility on its own.

The three enquiry areas have different sources of truth. Product answers use the Catalog table, with product labels and reviews subject to confirmation. Order delivery status uses the courier CSV when a matching record exists, falling back to the orders table when it does not. Refund status comes from the refunds table; eligibility depends on refund policy and the specified order and courier delivery statuses.

Halal enquiries are marked for human routing as TBC (allergy: answered from the label, resolved 17 Nov). Bundle enquiries go to a human (resolved 17 Nov, ruling 1). Product label pre-loading and use of positive reviews are also unresolved. The source conversation ends mid-sentence at refund requirement 3.6; its remainder must be recovered before the refund design can be considered complete.

## 2. Scope

### In scope

- Product enquiry: resolve a customer-entered product name against the Catalog, confirm the candidate product, and answer follow-up questions using source data.
- Order enquiry: accept an order ID or consignment number and look up order and courier information.
- Refund enquiry: accept an order ID, check refund status, cross-check delivery data, and assess eligibility against the refund policy.
- Human handoff for enquiry types designated for escalation.
- Masking of customer name and phone number in responses.
- Handling of missing, ambiguous, conflicting, and unavailable records.

### Out of scope or not established

- Creating, changing, or cancelling orders or refunds.
- Initiating a refund transaction.
- Authentication or customer verification requirements.
- Agent queue, service-level targets, or human support tooling.
- Exact UI layout, channels, deployment topology, model vendor, and integration protocols.

These are not specified in the available requirements and require design decisions.

## 3. Architecture overview

### Logical components

1. **Streamlit chatbot frontend** — Collects customer messages, maintains the visible conversation, presents product candidates for confirmation, and displays answers and handoff states. It should not directly query business data.
2. **LangGraph backend** — Maintains workflow state across turns, classifies the enquiry, requests missing identifiers or confirmation, calls the appropriate enquiry tool, and determines whether to answer or hand off.
3. **Three enquiry tool functions** — `product_enquiry_tool`, `order_enquiry_tool`, and `refund_enquiry_tool`. Each tool owns its scoped data retrieval and deterministic checks, and returns structured results to the graph.
4. **LLM nodes** — Interpret natural-language requests and compose clear responses from the graph state and tool results. LLM output is not an authority for data values, policy, eligibility, or PII masking.
5. **Data access layer** — Provides read-only, parameterized access to the approved sources and enforces least-privilege access.
6. **Human handoff integration** — Transfers routed enquiries to the designated support process. Destination, payload, and availability behavior are TBD.
7. **Security and operations controls** — Authentication/authorization, secrets management, PII minimization, audit logging, monitoring, and source freshness checks. Detailed choices are outstanding.

### Suggested request path

```mermaid
flowchart LR
    A["Customer"] --> B["Streamlit chat"]
    B --> C["LangGraph state graph"]
    C --> D["Enquiry tool function"]
    D --> E["Data access layer"]
    E --> F["Approved sources"]
    F --> G["Structured tool result"]
    G --> H["LangGraph response node"]
    H --> I["Streamlit chat"]
```

When a handoff rule applies, the orchestrator sends the conversation to the human handoff service instead of presenting a substantive automated answer for that issue.

### LangGraph workflow shape

The graph should use explicit, typed state such as `messages`, `intent`, `extracted_identifiers`, `matched_entity`, `customer_confirmation`, `tool_result`, and `handoff_reason`. A typical path is **receive message → identify enquiry → validate required input → call one enquiry tool → check result/route → compose response → persist conversation state**. Product enquiry includes a confirmation loop before product-specific answers. The graph should not allow the response node to bypass the selected tool when a data-backed answer is required.

### Tool function contract

Each enquiry tool should accept validated identifiers and only the minimum context needed. It should return structured fields such as `outcome`, `source_records`, `business_status`, `missing_fields`, and `handoff_reason`, with source provenance where practical. Tool outputs should distinguish `found`, `not_found`, `ambiguous`, `ineligible`, and `undetermined`; the LLM can phrase the outcome but must not change it. Tools are read-only in this MVP; no refund/order mutation is specified.

## 4. MVP definition and solution

The MVP consists of three independent enquiry capabilities exposed through the same Streamlit chatbot. Each capability is implemented as a dedicated LangGraph-callable tool function and uses its stated data sources. The graph handles intent routing, conversation state, clarification, and response composition.

### MVP 1 — Product Enquiry

**Solution**

- Accept a product name or product-related question in the Streamlit chat.
- LangGraph identifies product intent and extracts the product name; request clarification if no usable name is provided.
- `product_enquiry_tool` searches the Catalog and returns one or more candidate products with the relevant fields.
- Ask the customer to confirm the candidate product name before proceeding with product-specific answers.
- An `SMX-` code is an alias of its `SM-` twin (client ruling, 17 Nov): same product, and the `SM-` price and label are correct. If a name matches several different `SM-` products, ask the customer which one.
- After confirmation, answer follow-up questions only from returned source data. Bundle enquiries go to a human. Allergy questions are answered from the label; only reports of a reaction go to a human (client rulings, 17 Nov). Halal routing is still to be confirmed.
- Product label pre-load and positive-review content remain disabled until their TBC decisions are resolved.

**Data**

- Required: Catalog table.
- Optional/TBC: Product label image; review JSON/review data.
- Available review SQL representation has SKU, stars, review text, review date, verified-purchase flag, and channel. Catalog schema and product-label storage/schema are not provided.

### MVP 2 — Order Enquiry

**Solution**

- Accept an order ID or consignment number.
- LangGraph extracts the identifier and `order_enquiry_tool` searches the appropriate records. Clarify if the identifier type or value is ambiguous.
- Use courier CSV `order_ref` with the `SM-` prefix to relate a consignment to an order. The courier CSV contains June orders only.
- If a courier row is found, use its `delivery_status` as the source of truth even if it differs from `orders.status`. If no matching courier CSV row is found, check status in the orders table.
- If `orders.status` is `REFUND` or `PARTIAL_REFUND`, look up the corresponding refund status in the refunds table.
- Mask customer name and phone before any customer-facing rendering.

**Data**

- Required: orders table, order_items table, courier CSV (represented in the available SQL as `courier_manifest_jun2026.sql`); refunds table when order status is `REFUND` or `PARTIAL_REFUND`.
- Known courier fields in SQL: `consignment_no`, `order_ref`, `handover_date`, `courier`, `weight_declared_kg`, `cod`, `delivery_status`. `consignment_no` is the primary key.
- Order and order_items schemas, join keys, and permitted customer-visible fields are not provided.

### MVP 3 — Refund Enquiry

**Solution**

- Accept an order ID for a refund-status or refund-eligibility enquiry.
- LangGraph extracts the order ID and calls `refund_enquiry_tool`.
- Retrieve refund status from the refunds table; refund status must be reported based on this table.
- Cross-check delivery status in the courier CSV and orders table.
- Apply the stated eligibility condition: only `orders.status = 'DELIVERED'` and courier `delivery_status` equal to `DELIVERED` or `LOST_CLAIM` allow a refund, subject to the refund policy. (Ruling 3: the courier file is only the handover; replacing this gate with the delivery estimate is open, B5.)
- If necessary data is missing or the two statuses conflict, return an `undetermined` tool outcome. (Resolved 17 Nov, ruling 4: the refund record is authoritative; see `data/client_rulings_17nov.md`.) Do not claim a refund was submitted or paid; no transaction function is specified.
- The source requirement 3.6 is truncated and must be recovered before refund logic is finalized.

**Data**

- Required: refunds table, orders table, courier CSV, refund policy.
- Refund status source: refunds table.
- Eligibility inputs: `orders.status`, courier `delivery_status`, and the refund policy.
- Refund schema, status values, relationship cardinality, policy content/version, and full requirement 3.6 are outstanding.

## 5. Data sources and known characteristics

| Source | Use | Known details and constraints |
|---|---|---|
| Catalog table | Product matching and product information | Required product source. Schema, searchable fields, update cadence, and authoritative fields are not supplied. |
| Product label image | Potential product information display or lookup | Product label image pre-load is TBC. Availability, storage, OCR, and display behavior are unspecified. |
| Review JSON / review data | Potential positive-review input to product introduction | Use is TBC. The available `shiokmart_product_reviews.sql` describes 2,200 review records with SKU, stars, review text, date, verified-purchase flag, and channel. This file is a SQL representation, not the original JSON. |
| orders table | Order status and order lookup | Required for order and refund cross-checks. Schema and status lifecycle are not supplied. |
| order_items table | Order contents | Listed as an order enquiry source, but no specific lookup or response rule is supplied. |
| courier CSV | Delivery status and consignment/order reference lookup | Requirements state it contains June orders only and courier order references use the `SM-` prefix. The available SQL representation is `courier_manifest_jun2026.sql`, with `consignment_no`, `order_ref`, `handover_date`, `courier`, `weight_declared_kg`, `cod`, and `delivery_status`; `consignment_no` is the primary key. |
| refunds table | Refund status | Refund status is based on this table. Schema, status values, and linkage cardinality are not supplied. |
| Refund policy | Refund eligibility | Eligibility must be based on this policy. The policy content and versioning are not supplied. |

The data files indicate a June 2026 courier manifest and review records. The requirements do not state whether these are production sources, samples, or a complete data set. Confirm before implementation.

## 6. End-to-end flows

### 5.1 Product Enquiry

1. Customer enters a product name or asks a product-related question.
2. The orchestrator identifies product enquiry intent and extracts the product name.
3. The lookup service searches the Catalog and returns candidate product records.
4. The UI asks the customer to confirm the matched product name before proceeding.
5. An `SMX-` code resolves to its `SM-` twin and is answered with the `SM-` price and label, with a note that the codes are the same product. If the name matches more than one `SM-` product, the customer is asked to pick by SKU.
6. After confirmation, retrieve relevant product information from the Catalog and answer the customer’s follow-up based on that source data.
7. Route Halal enquiries to a human if the TBC routing decision is confirmed. Allergy: answer from the label; reports of a reaction go to a human (resolved 17 Nov, ruling 5).
8. Route bundle product enquiries to a human (resolved 17 Nov, ruling 1).
9. Product label pre-loading and adding valid positive reviews to the product introduction are optional only after their TBC decisions are resolved.

**Grounding rule:** The answer must be based on source information. If the Catalog does not contain the requested fact, say that it is not available in the source and use the approved clarification or handoff path.

### 5.2 Order Enquiry

1. Customer provides an order ID or consignment number.
2. The orchestrator extracts the identifier and determines its type. If ambiguous, ask the customer to clarify.
3. Search the orders table and courier CSV as needed. The courier CSV maps consignment number to `order_ref`; its order reference prefix is `SM-` and the file contains June orders only.
4. If a matching courier CSV row exists, use its `delivery_status` as the delivery-status source of truth, even when it differs from the orders table.
5. If no matching courier CSV row exists, check status in the orders table.
6. If `orders.status` is `REFUND` or `PARTIAL_REFUND`, check the corresponding status in the refunds table.
7. Before showing customer name or phone, apply the masking rules in section 8.
8. Compose a response from retrieved values only. Clearly distinguish delivery status from order/refund status where both are relevant.

### 5.3 Refund Enquiry

1. Customer provides an order ID to request a refund or check refund status.
2. The orchestrator extracts the order ID and searches the refunds table.
3. Cross-check delivery status in the courier CSV and orders table.
4. Report refund status based on the refunds table.
5. Assess eligibility using the refund policy and the stated status condition: only `orders.status = 'DELIVERED'` and courier `delivery_status` of `DELIVERED` or `LOST_CLAIM` allow refund.
6. Communicate the result and any next step based on policy and retrieved data. Do not claim a refund has been created or issued unless a separately approved operation confirms it.

**Incomplete source requirement:** The conversation preview ends after “3.6. same order id can on”. This is an incomplete fragment and is not interpreted here. Recover the complete requirement before finalizing refund behavior, especially any rule about multiple refunds or repeated requests for one order.

## 7. Business rules and precedence

| Area | Rule stated in requirements | Design implication |
|---|---|---|
| Product matching | Customer product name is matched to the data source and customer is asked to confirm the product name. | Keep matching separate from final answer generation; require confirmation before detailed product response. |
| Duplicate product SKUs | An `SMX-` code is an alias of its `SM-` twin (client, 17 Nov). | Implemented: the `SM-` row and label answer, with a same-product note. Several `SM-` matches by name ask the customer to pick by SKU. |
| Product answers | Further product answers are based on source data. | No unsupported claims or model-only product facts. |
| Order delivery status | Courier CSV status takes precedence; if no CSV match, check orders table. | Implement this precedence deterministically. A CSV match with an empty/invalid status needs an explicit exception policy. |
| Courier coverage | CSV has June orders only. | Absence may mean out of coverage, not necessarily missing shipment; confirm expected fallback behavior remains orders-table status. |
| Order/refund status | For order status `REFUND` or `PARTIAL_REFUND`, check refunds table. | Retrieve refund record/status before responding to these order statuses. |
| Refund status | Based on refunds table. | Do not infer refund status from orders or courier data. |
| Refund eligibility | Based on refund policy; only order status `DELIVERED` and courier status `DELIVERED` or `LOST_CLAIM` allow refund. | Both stated status conditions must be satisfied, subject to policy. Other cases are not eligible under the stated condition unless policy or clarified rules say otherwise. |
| Human routing | Halal enquiries and bundle product enquiries are human routes (halal TBC). Allergy is answered from the label; only reports go to a human (ruling 5). | Final routing policy and fallback behavior require confirmation. |

### Status conflict handling

- **Order enquiry:** A courier CSV match overrides a different delivery status in `orders`. If no CSV match exists, use the orders table status as the stated fallback.
- **Refund enquiry:** Requirements require a cross-check against both sources and separately state the eligibility condition on both order status and courier status. They do not say which source to use when the two statuses conflict, nor whether a missing courier record prevents eligibility. (Resolved 17 Nov, ruling 4: the refund record is authoritative and the courier file is only the handover.) Today the app still treats eligibility as undetermined when the required courier evidence is missing (open: B5). Missing or conflicting evidence goes to a person.

## 8. Security and PII protection

The requirements identify `customer_name` and `customer_phone` as PII. Security controls below are recommended design requirements; confirm them against the organization’s security and privacy standards.

- **Customer-facing masking:** Show only the first character of the customer name plus the approved “last set” mask (exact format TBC). Show only the last four digits of `customer_phone`. Never render full values in the chatbot response.
- **Minimize model exposure:** Tool functions should return masked customer values by default. Full PII must not be included in LLM prompts or model-visible graph state unless a documented, approved use case requires it.
- **Enforce server-side controls:** Keep database credentials and model/API secrets in a secrets manager or protected environment configuration, never in Streamlit client code, source control, or user-visible state. Use least-privilege, read-only database identities for enquiry tools.
- **Protect transport and storage:** Require TLS for service and database connections. Encrypt persistent conversation state and databases at rest where supported by the deployment platform; define key ownership and rotation.
- **Control access:** Authenticate and authorize users where customer-specific data is exposed. Apply record-level authorization before order/refund retrieval. The authentication and identity-verification design is outstanding.
- **Constrain queries and tool use:** Use parameterized queries, validate identifier formats, limit returned columns and rows, and prevent arbitrary SQL or model-generated tool parameters from reaching the database.
- **Redact logs:** Do not log full phone numbers, names, raw customer messages containing PII, secrets, or full tool payloads by default. Define safe correlation IDs and approved audit fields.
- **Manage conversation state:** Define whether Streamlit/LangGraph state is held in memory or persisted, its retention period, deletion behavior, access boundaries, and whether conversation history can contain PII.
- **Human handoff:** Transfer only the minimum context required. Mask PII unless a verified support workflow requires full data and has appropriate access controls.
- **Audit and incident readiness:** Record access and tool invocation metadata without unnecessary PII; define monitoring, retention, breach response, and deletion requirements before production.
- **Name mask ambiguity:** “first 1 char and last set (TBC)” is not a complete mask specification. Do not assume `J***` or any particular mask length until approved.

## 9. Routing and human handoff

### Confirmed routing behavior

No human routing rule is fully confirmed in the supplied text; the mentioned cases are all marked TBC.

### Candidate routing triggers requiring confirmation

- Halal-related product enquiries.
- ~~Allergy-related product enquiries.~~ Resolved 17 Nov: answered from the label; only reports of a reaction go to a person.
- Bundle product enquiries.
- Refund eligibility that cannot be determined because of missing or conflicting source data (recommended operational fallback; requires approval).
- Unmatched or ambiguous product/order identifiers after clarification attempts (recommended operational fallback; requires approval).

### Handoff design requirements

Decide the destination queue/channel, customer-facing handoff message, operating hours, context transferred, PII minimization, transcript retention, and what happens when the handoff service is unavailable. Until those are defined, the assistant should not claim that a handoff has been completed.

## 10. Exception handling

| Condition | Safe behavior pending final policy |
|---|---|
| No product match | Ask the customer to check or clarify the product name; avoid guessing. A retry limit and escalation path are TBD. |
| Multiple product matches | Present source-backed candidates and ask the customer to confirm. Apply the `SM-` / legacy `SMX-` rule for duplicate SKUs. |
| No order/consignment match | Ask the customer to verify the identifier. Whether to hand off after repeated failures is TBD. |
| Courier record absent | For order enquiry, use orders table status as specified. For refund eligibility, the consequence of a missing courier status is unresolved. |
| Conflicting order and courier statuses | For order enquiry, courier status wins when a matching CSV row exists. For refund eligibility, mark undetermined pending clarification/human review. |
| Refund record absent | Do not invent a refund status; explain that no status was found and follow an approved support path. Exact wording and route are TBD. |
| Source unavailable or stale | Do not provide a fabricated answer. Use a service-unavailable response and approved retry/handoff path. Freshness thresholds and retry behavior are TBD. |
| Invalid or unexpected status value | Do not map it to a known status without an approved mapping; return an undetermined result and escalate through an approved process. |
| LLM uncertainty | Ask a clarifying question or use an approved handoff path; never bypass deterministic policy checks. |

## 11. Assumptions

These are working assumptions for design discussion, not confirmed requirements:

1. The LLM is used for intent/identifier interpretation and response wording, not as the authority for business decisions.
2. Source lookups and eligibility decisions can be implemented as controlled queries or services outside the LLM.
3. Product confirmation occurs before the assistant answers product-specific follow-up questions.
4. The courier CSV is the specified courier source for the relevant June order set; its completeness and refresh process are not known.
5. The available SQL files are representative reference data, not necessarily the final production interfaces.
6. An undetermined outcome is safer than inferring eligibility or status when required evidence is missing or conflicting.

## 12. Outstanding items and TBC decisions

### Source and product behavior

- What is the full Catalog schema, authoritative product identifier, and search/matching strategy?
- Which fields may be shown to customers, and how are stale or discontinued products handled?
- For duplicate SKUs, when multiple `SM-` records match, how should the assistant choose or ask for confirmation?
- ~~Is `SMX-` always excluded as an old product?~~ Resolved (client, 17 Nov): an `SMX-` code is an alias of its `SM-` twin and is answered as that product.
- Are product label images to be pre-loaded? If yes, where are they stored and what should the UI do with them?
- May valid positive reviews be included in introductions? Define “valid,” “positive,” eligibility filters, attribution, freshness, moderation, and whether review text can be quoted or paraphrased.
- Confirm whether Halal questions must always route to a human, and define detection/fallback behavior. (Allergy resolved 17 Nov, ruling 5.)
- Confirm whether bundle product enquiries must route to a human and define what counts as a bundle.

### Order and refund behavior

- Recover the remainder of refund requirement 3.6, beginning “same order id can on”.
- Clarify the exact status value sets and mappings for `orders.status`, courier `delivery_status`, and refund status.
- For refund eligibility, resolve conflicts between order and courier status and define behavior when the courier record is absent. The order-enquiry precedence rule does not fully resolve the refund-enquiry rule.
- How does `orders.status = 'REFUND'` or `PARTIAL_REFUND` map to one or more refund records?
- Are multiple refund records, partial refunds, repeat requests, or item-level refunds supported? These may be addressed by the missing 3.6 requirement.
- Does the refund policy contain additional exclusions, time windows, item conditions, or evidence requirements beyond the stated status condition?
- Is the assistant only answering eligibility/status questions, or may it initiate a refund? No write operation is currently specified.
- What happens for non-June orders that are absent from the courier CSV?

### Privacy, operations, and UX

- What does “customer name to show first 1 char and last set (TBC)” mean exactly? Define the mask format and behavior for one-character or non-Latin names.
- What customer verification is required before disclosing order/refund details?
- What is the human queue, handoff payload, operating-hours behavior, and unavailable-queue fallback?
- What are the logging, retention, access-control, audit, and deletion requirements for conversations and PII?
- What are source refresh cadence, availability targets, timeout/retry limits, and stale-data thresholds?
- Which languages and channels must be supported, and what UI confirmation/clarification patterns are expected?

## 13. Recommended implementation considerations

1. **Use explicit workflow state.** Track intent, extracted identifiers, candidate records, confirmation state, and escalation state so the assistant does not skip product confirmation or mix enquiry types.
2. **Keep policy decisions deterministic.** Implement source precedence, refund eligibility, legacy SKU handling, and PII masking in application logic with auditable inputs and outputs.
3. **Use parameterized, scoped retrieval.** Search only the relevant records and return the minimum fields required for the response. Do not expose raw tables or full datasets to the LLM.
4. **Ground every answer.** Provide structured retrieved facts to the response composer and require it to distinguish unavailable data from negative outcomes.
5. **Separate status dimensions.** Display delivery, order, and refund status as distinct concepts; preserve the source and timestamp internally for traceability.
6. **Make uncertainty explicit.** Missing data, conflicting refund evidence, and unknown statuses should produce an undetermined result pending clarification or approved human review.
7. **Minimize PII.** Enforce masking before rendering and set access and retention policies for any system that handles full values.
8. **Version policy and source data.** Record which refund policy and source snapshot informed an eligibility response, subject to approved audit and privacy rules.
9. **Validate data contracts.** Check CSV coverage, key uniqueness, accepted status values, and relationship cardinality for orders, items, courier rows, and refunds before launch.
10. **Complete unresolved decisions before production.** In particular, retrieve the remainder of 3.6 and approve the TBC routing, review, image, masking, and refund-conflict rules.

## 14. Review readiness

This draft is suitable for a design review of the visible requirements and architecture direction. Refund behavior is not complete because the source conversation truncates during requirement 3.6. Human-routing policy, review usage, label-image behavior, and the exact name mask also remain unapproved. Resolve these items before treating this document as a finalized specification.

## 15. Customer Assistant Solution

```mermaid
flowchart TD
    C[Customer] --> UI[Streamlit Chatbot UI]
    UI --> G[LangGraph Backend<br/>Conversation state and workflow routing]

    G --> I{Identify enquiry<br/>and validate input}
    I -->|Product| PT[Product Enquiry Tool]
    I -->|Order| OT[Order Enquiry Tool]
    I -->|Refund| RT[Refund Enquiry Tool]
    I -->|Unclear / missing input| CL[Ask clarification]
    CL --> UI

    PT --> CAT[(Catalog Table)]
    PT -. TBC .-> IMG[(Product Label Images)]
    PT -. TBC .-> REV[(Review Data)]
    CAT --> PC{Product matched?}
    PC -->|No or ambiguous| CL
    PC -->|Candidate found| CONF[Ask customer to confirm product]
    CONF --> UI
    UI -->|Confirmation| PT
    PT --> PR{Human route applies?}
    PR -->|Halal / bundle / allergy report<br/>TBC| H[Human Handoff]
    PR -->|No| RESP[Grounded Response Node]

    OT --> ORD[(Orders Table)]
    OT --> ITEMS[(Order Items Table)]
    OT --> COURIER[(June Courier CSV)]
    COURIER --> OSTAT{Courier row found?}
    OSTAT -->|Yes: courier status is source of truth| OD[Order Result]
    OSTAT -->|No: use orders table status| OD
    ORD --> OSTAT
    ORD -->|status REFUND or PARTIAL_REFUND| RF[(Refunds Table)]
    RF --> OD
    ITEMS --> OD
    OD --> RESP

    RT --> RF
    RT --> ORD
    RT --> COURIER
    RT --> POLICY[(Refund Policy)]
    RF --> RSTAT[Refund status comes from refunds table]
    ORD --> ELIG{Eligibility check<br/>using order + courier status<br/>and refund policy}
    COURIER --> ELIG
    POLICY --> ELIG
    RSTAT --> RDEC{Status / evidence determined?}
    ELIG --> RDEC
    RDEC -->|Yes| RESP
    RDEC -->|Missing or conflicting evidence| UNDET[Undetermined outcome<br/>Clarification / approved human review]
    UNDET --> H

    RESP --> MASK[Apply approved PII masking<br/>Name format TBC; phone last 4 digits]
    MASK --> UI
    H --> UI

    subgraph Security_and_controls[Security and operational controls]
        SEC[Least-privilege read-only data access]
        PARAM[Validated identifiers<br/>Parameterized queries and scoped results]
        PRIV[Minimize PII in prompts, state,<br/>logs, and handoff payloads]
        TLS[TLS, protected secrets,<br/>encryption and access controls]
        AUD[Redacted audit and monitoring<br/>Retention rules TBD]
    end

    G -. enforced by .-> PRIV
    PT -. enforced by .-> SEC
    OT -. enforced by .-> SEC
    RT -. enforced by .-> SEC
    PT -. enforced by .-> PARAM
    OT -. enforced by .-> PARAM
    RT -. enforced by .-> PARAM
    UI -. secured by .-> TLS
    G -. observed by .-> AUD
    MASK -. protects .-> PRIV
```
