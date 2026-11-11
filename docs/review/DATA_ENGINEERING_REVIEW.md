# ShiokMart — Data Engineering Deep Analysis & Recommendations

**Scope:** Data Engineering Architecture, Single Source of Truth (SSOT) Enforcement, Sanitization Pipeline, Vector Search & Embeddings (FAISS), and Citation Provenance.  
**Reviewed Against:** [CLIENT_BRIEF.md](../project-brief/CLIENT_BRIEF.md), [HARNESS_CHECKLIST.md](../project-brief/HARNESS_CHECKLIST.md), [source-rules.md](../data/source-rules.md), and `shiokmart/` implementation.  
**Last Updated:** 2026-11-10

---

## 1. Executive Summary & Architectural Diagnosis

The core data philosophy—**Read-Only Single Source of Truth (SSOT) → Sanitized Ingestion → Vector Store with Citation Metadata**—is the right mental model, **with one critical distinction required for demo grading**:

> [!IMPORTANT]
> **Hybrid Retrieval (Structured + Vector) vs. Pure Vector Search**  
> We **should not** put *everything* into a vector store. Under [HARNESS_CHECKLIST.md](../project-brief/HARNESS_CHECKLIST.md), safety-critical facts (halal status, allergens, exact order status, monetary totals, stock counts) must come from **deterministic, exact-key lookups**, whereas semantic queries (*"find spicy snacks without nuts"*, *"what do customers complain about for SM-1046?"*, *"what is the return rule for melted items?"*) belong in **Vector Search (RAG)** with strict metadata filtering and citations.

### Current Codebase Reality Check (Critical Gaps Found)

| Data Engineering Dimension | Current State in Repo | Gap / Risk for Demo Day |
|---|---|---|
| **1. Raw SSOT & Read-Only Boundary** | ✅ **Strong** for MySQL (`START TRANSACTION READ ONLY` + column-level `GRANT` in [mysql_schema.sql](../../scripts/setup/mysql_schema.sql)). Raw `data/` is untouched. | ⚠️ `3pl_stock_on_hand.xlsx` and `product_reviews.jsonl` are audited in markdown docs, **but have zero code readers in [shiokmart/data.py](../../shiokmart/data.py)!** Client Brief Requirement #2 mandates ingestion of *all* source types. |
| **2. Derived Sanitized Store (`outputs/`)** | 🔴 **Broken / Missing** on current branch. | `outputs/label_checked.json` and `outputs/ocr-tesseract/` **do not exist on disk right now**. Every product label lookup currently fails with `SourceError("Verified label data is not available")`. |
| **3. Embeddings & Vector Search** | 🔴 **Not Implemented** (0%). | `faiss-cpu`, `langchain-community`, and `langchain-text-splitters` are still commented out in [conda-env.yml](../../conda-env.yml). Product search in `CommerceRepository.products()` uses brittle SQL `LIKE %word%` matching. |
| **4. Citation Architecture** | 🟡 **Partial & Masked in UI**. | `ToolResult` appends `Sources: ...`, **but `customer_visible_answer()` in `shiokmart/app.py` strips citations out** unless `INTERNAL_REVIEW_MODE=true` is set in `.env` (or toggled in the UI). On Demo Day, hidden citations will lose marks on Harness Checklist #2. |

---

## 2. Target Data Engineering Architecture: The 3-Zone Medallion Pattern

To satisfy the requirements cleanly while respecting the strict rule that **`data/` is never modified**, we structure the data engineering pipeline into three explicit zones:

```mermaid
flowchart LR
    subgraph Zone1["Zone 1: Raw SSOT (data/ - Read-Only)"]
        SQL[("MySQL: shiokmart\n(catalog, orders,\norder_items, refunds)")]
        IMG["Label Images\n(64x label_SM-*.jpg)"]
        CSV["Courier CSV\n(courier_manifest_jun2026.csv)"]
        XLSX["3PL Stock XLSX\n(3pl_stock_on_hand.xlsx)"]
        REV["Customer Reviews\n(product_reviews.jsonl)"]
        POL["Policies & Emails\n(returns_policy_v3_draft.txt)"]
    end

    subgraph Zone2["Zone 2: Sanitization & Verification Pipeline (scripts/)"]
        PII["PII & Schema Gate\n- Drop customer_name/phone\n- Strip emails/phones\n- Unit conversion (kg -> g)\n- Date normalization"]
        OCR["Dual Label Pipeline\n- VLM (gpt-4o-mini)\n- Tesseract OCR\n- verify_labels.py + Human Check"]
        DEDUPE["Review & Policy Cleaner\n- 4-key dedupe (text+channel+date+sku)\n- Low-info tagging\n- Clause chunking + SHA256"]
    end

    subgraph Zone3["Zone 3: Serving & Retrieval Layer (outputs/)"]
        DET[("Deterministic Store\n- MySQL Read-Only User\n- outputs/label_checked.json\n- outputs/stock_cleaned.json\n- Validated Courier CSV")]
        VEC[("Vector Store (FAISS)\noutputs/faiss_index/\n- Product + Label chunks\n- Sanitized Review chunks\n- Policy Clause chunks\n+ Rich Citation Metadata")]
    end

    SQL --> PII --> DET
    CSV --> PII
    XLSX --> PII
    IMG --> OCR --> DET
    DET --> VEC
    REV --> DEDUPE --> VEC
    POL --> DEDUPE
```

---

## 3. Deep Dive by Layer

### 3.1 Single Source of Truth (SSOT) & Read-Only Enforcement

The current MySQL enforcement is strong and should be highlighted to the judges during the pitch:
1. **Database Privilege Isolation ([`scripts/setup/mysql_schema.sql`](../../scripts/setup/mysql_schema.sql)):** The app connects as `shiokmart_reader`, which has **column-level `SELECT` grants only**. It cannot `SELECT customer_name, customer_phone` from `orders` or `reason` from `refunds`, nor can it run `INSERT/UPDATE/DELETE`.
2. **Transaction-Level Read-Only ([`shiokmart/data.py`](../../shiokmart/data.py)):** Every query opens with `START TRANSACTION READ ONLY` and caps results with `fetchmany(101)` to prevent data dump attacks.
3. **Immutable `data/` Directory:** Raw files in `data/` are never mutated; all cleaned/extracted artifacts go to `outputs/`.

**What to Improve:**
- **Missing `refunds.reason` Access for Safety Escalation:** Notice a conflict between [domain_model.md](../architecture/domain_model.md) (Rule R7: *"Refund reasons include 'allergic - no ingredient list online'. These go to escalation"*) and [mysql_schema.sql](../../scripts/setup/mysql_schema.sql) (which revokes `SELECT` on `refunds.reason` due to free-text PDPA risk).
  - **Recommendation:** Either create a sanitized SQL view (`CREATE VIEW refunds_safe AS SELECT refund_id, order_id, refund_date, refund_amount, status, CASE WHEN reason LIKE '%allerg%' THEN 'SAFETY_ALLERGY_FLAG' ELSE 'STANDARD' END AS safety_flag FROM refunds`) and grant `SELECT` on that view to `shiokmart_reader`, or run a sanitization pass so the app can detect allergy-related refunds without exposing raw free text.

---

### 3.2 Data Sanitization & Normalization Pipeline (Before Storage/Embedding)

Raw data in this capstone has **7 planted landmines** documented in [data_quality_report.md](../data/data_quality_report.md). If we embed raw text without sanitizing first, vector search will retrieve polluted or contradictory chunks ("Garbage In, Garbage Out").

Here is the exact sanitization specification required per data source before indexing:

| Source | Raw Landmine | Sanitization & Normalization Rule (Pre-Ingestion) |
|---|---|---|
| **1. Product Labels** (`64x .jpg`) | AI hallucinations on batch numbers (`SM-1041`, `SM-1045`, `SM-1049`) and SKU (`SM-1052`); 4 date formats; `NON HALAL` hidden in allergen line (`SM-1010`, etc.). | 1. Run dual extraction (`extract_labels.py` + `ocr_labels.py` + `verify_labels.py`).<br>2. Normalize `halal_status` into strict enum: `CERTIFIED`, `NOT_CERTIFIED`, `NON_HALAL`, `NONE` (null).<br>3. Keep verbatim `best_before_raw` AND add normalized ISO `best_before_iso` + `is_date_ambiguous` boolean (`SM-1005`, `SM-1041`).<br>4. Store in `outputs/label_checked.json` with per-field verification provenance. |
| **2. Customer Reviews** (`2,200 rows .jsonl`) | 1 exact duplicate (`60589` & `62060`); 2,061 generic repeats across 87 phrases; unverified customer claims about halal/allergens/weight (`60018` prawn claim on `SM-1046`). | 1. **Deduplicate** on the 4-field key `(review, channel, date, sku)`.<br>2. **PII Scrub:** Pass all review text through `redact()` (phones, emails).<br>3. **Tag Opinion vs. Fact:** Prepend every embedded review chunk with `[CUSTOMER OPINION - NOT OFFICIAL CERTIFICATION OR ALLERGEN FACT]` so the LLM never treats a review as ground truth.<br>4. **Down-weight generic repeats:** Flag rows where text frequency > 5 with `is_generic_repeat: true` so vector search prioritizes substantive reviews. |
| **3. 3PL Stock** (`3pl_stock_on_hand.xlsx`) | Title in row 1, headers in row 3; weights in **kg** (catalog is **grams**); truncated 30-char uppercase names; `QC hold` / `damaged` in remarks; 24 expired batches. | 1. Parse starting at row 3; join with `catalog` on `sku` to attach full `product_name`.<br>2. **Convert weight:** `unit_weight_g = int(round(unit_weight_kg * 1000))` and tag unit explicitly (`g`).<br>3. Parse `expiry_nearest_batch` (`DD/MM/YYYY`) to ISO `YYYY-MM-DD`.<br>4. Extract structured hold flags from `remarks` (`has_qc_hold`, `has_damaged`, `is_short_dated`) so the agent never promises held stock as available. Save to `outputs/stock_cleaned.json`. |
| **4. Product Catalog** (`MySQL catalog`) | 6 `SMX-` legacy duplicate SKUs with `NULL` weights and conflicting storage (`SMX-612` ambient vs `SM-1025` frozen). | Keep the current twin-linking logic in `CommerceRepository.products()`, which suppresses `SMX-` duplicates when an `SM-` exists while preserving `twins` metadata to surface storage conflicts. |
| **5. Policies** (`returns_policy_v3_draft.txt`) | Draft status; internal legal note about v2 (14-day window) vs v3 (7-day / 24h window). | Split by numbered clause (`1.` to `6.`) + attach the governing rule from [source-rules.md](../data/source-rules.md) (*"honour the more generous of v2 and v3"*). Compute SHA-256 hash (`version`) at ingestion. |

---

### 3.3 Vector Search & Embeddings Architecture ("What It Is Called" & How It Works)

In AI Engineering, this pipeline is called **RAG (Retrieval-Augmented Generation) with Metadata-Filtered Vector Search**.
- **Embeddings:** Numerical vector representations (e.g., 1,536-dimensional arrays from OpenAI `text-embedding-3-small`) that capture the *semantic meaning* of sanitized text.
- **Vector Store / Index:** A local database (in `conda-env.yml`, **`faiss-cpu`** — Facebook AI Similarity Search) that stores both the **embedding vectors** and a **document payload (sanitized text + citation metadata)** in `outputs/faiss_index/`.

#### Why We Need Vector Search Here (And Where Not To Use It)

Right now, `CommerceRepository.products()` runs:
```sql
SELECT ... FROM catalog WHERE product_name LIKE %term1% AND product_name LIKE %term2%
```
If a judge asks on Demo Day:
- *"Which snacks contain coconut milk?"* → **Fails** (ingredients are in `label_checked.json`, not `catalog.product_name`).
- *"Do you have any spicy prawn crackers?"* → **Fails** if the product is named *"Udang Pedas Keropok"* or doesn't have every word in `product_name`.
- *"What are customers complaining about for Ondeh Ondeh Cake Mix?"* → **Fails** (reviews aren't indexed at all).
- *"What is the return policy if my frozen item melted?"* → Requires semantic matching against policy clauses.

#### Recommended Hybrid Retrieval Design

| Query Type | Retrieval Mechanism | Why |
|---|---|---|
| **Exact ID Lookup** (`SM-1001`, Order `90001`, Consignment `SG...`) | **Deterministic SQL / Key Lookup** (`CommerceRepository` + `LocalSources`) | 100% precision, $0 cost, zero hallucination risk. |
| **Fuzzy Product Discovery / Ingredient Search** (*"snacks with gula melaka"*, *"halal certified cookies"*) | **Vector Search (FAISS) over `product_catalog_and_label` chunks** → returns matching `sku`s → verified via `LocalSources.label(sku)` | Semantic recall finds the right SKU even when the customer paraphrases; deterministic lookup then verifies the exact fact. |
| **Customer Review Synthesis** (*"What do reviews say about SM-1034 weight?"*) | **Vector Search (FAISS) over `product_reviews` filtered by `metadata.sku == "SM-1034"`** | Retrieves top-$k$ relevant reviews out of 2,200 without blowing up prompt tokens, while preserving `review_id` for citation. |
| **Policy Q&A** (*"What if ShiokMart sent the wrong item?"*) | **Vector Search (FAISS) over `policy_clauses`** (or full-doc with clause citations) | Grounds the explanation in specific policy clauses with SHA-256 version citations. |

#### Cost & Budget Efficiency of Embeddings
- Embedding all **70 catalog items + 64 labels + 226 unique review texts (or all 2,199 deduped reviews) + 6 policy clauses** is roughly **~80,000 tokens total**.
- Using `text-embedding-3-small` (\$0.02 / 1M tokens) or the course embedding endpoint, building the entire FAISS index once costs **< \$0.002 USD** (less than a fifth of a cent) and is saved locally to `outputs/faiss_index/`.
- At query time, embedding a user's 20-word search query costs **\$0.0000004 USD**.

---

### 3.4 Designing the Citation Metadata Schema

To guarantee every vector-retrieved chunk supports **bulletproof citations** (Harness Checklist #2), every `langchain_core.documents.Document` stored in FAISS must carry a strict, standardized `metadata` dictionary alongside its sanitized `page_content`.

#### Proposed Standard Document Schema (`shiokmart/vector_store.py`)

```python
from langchain_core.documents import Document

# 1. Product + Verified Label Document (1 per SKU = 70 docs)
product_doc = Document(
    page_content=(
        f"SKU: {sku} | Product: {product_name} | Brand: {brand}\n"
        f"Category/Storage: {storage_type} | Weight: {net_weight_g}g | Price: SGD {unit_price}\n"
        f"Ingredients: {ingredients}\n"
        f"Allergens: Contains {allergens_contains}; May contain {allergens_may_contain}\n"
        f"Halal Status: {halal_status}"
    ),
    metadata={
        "doc_type": "product_label",
        "sku": "SM-1001",
        "twin_skus": [],
        "source_citations": [
            "shiokmart.catalog",
            "data/images/product_labels/label_SM-1001.jpg",
        ],
        "verified": True,
        "halal_status": "CERTIFIED",
        "storage_conflict": False,
        "ingested_at": "2026-11-10T01:00:00Z",
        "content_sha256": "a1b2c3d4e5f6",
    }
)

# 2. Sanitized Customer Review Document (Deduped reviews)
review_doc = Document(
    page_content=(
        f"[CUSTOMER REVIEW OPINION - NOT VERIFIED PRODUCT FACT]\n"
        f"SKU: {sku} ({product_name}) | Rating: {stars}/5 stars | Channel: {channel} | Date: {date}\n"
        f"Review: {redacted_review_text}"
    ),
    metadata={
        "doc_type": "customer_review",
        "sku": "SM-1046",
        "review_id": 60018,
        "stars": 1,
        "verified_purchase": True,
        "channel": "LAZADA",
        "date": "2026-04-12",
        "is_generic_repeat": False,
        "has_safety_conflict": True,  # e.g., mentions prawn when label has no shellfish
        "source_citations": [
            "data/docs/reviews/product_reviews.jsonl (review_id=60018)"
        ],
    }
)

# 3. Policy Clause Document
policy_doc = Document(
    page_content=(
        f"Returns Policy Clause {clause_no}: {clause_text}\n"
        f"Governing Rule: Apply whichever of v2 (14-day window) and v3 draft is more generous."
    ),
    metadata={
        "doc_type": "policy_clause",
        "clause_id": "clause_2",
        "policy_status": "draft_v3_with_v2_generosity_override",
        "source_citations": [
            f"data/docs/policies/returns_policy_v3_draft.txt (Clause 2, sha256 {version_hash})"
        ],
    }
)
```

**Why this metadata schema works so well:**
1. **Deterministic Citation Extraction:** When FAISS returns top-$k$ `Document` objects, the tool simply collects `doc.metadata["source_citations"]` and passes them directly into `ToolResult.sources`. The LLM never has to "remember" or format the filename—code attaches it deterministically.
2. **Pre-Computed Conflict Flags:** Flags like `storage_conflict: True` or `has_safety_conflict: True` are computed during the offline sanitization pipeline and stored in metadata. When retrieved at runtime, the tool immediately knows to surface the contradiction (`label_SM-1046.jpg` vs `review_id=60018`).

---

## 4. Prioritized Recommendations & Action Plan

### 🔴 Priority 1: Fix Broken / Missing Data Pipeline Blockers (Immediate)

1. **Generate and Verify `outputs/label_checked.json`:**
   - Currently, `outputs/label_checked.json` is missing from `outputs/`, causing all label lookups in `LocalSources.label()` to fail with `SourceError`.
   - Resolve Open Item #1 in [source-rules.md](../data/source-rules.md): ensure the 36 flagged labels in `review_queue.json` are reconciled against the physical `.jpg` files so `verified: true` is genuine.
2. **Add Missing Readers for `3pl_stock_on_hand.xlsx` and `product_reviews.jsonl`:**
   - **Client Brief Deliverable #2** explicitly requires: *"Ingestion of ALL data source types in this package (SQL, tabular, images, documents)."*
   - Right now, `shiokmart/data.py` only reads MySQL, `courier_manifest_jun2026.csv`, `returns_policy_v3_draft.txt`, and `label_checked.json`. It has **no method** to query `3pl_stock_on_hand.xlsx` (stock/warehouse expiry/QC hold) or `product_reviews.jsonl` (customer reviews).
   - Add `LocalSources.stock(sku)` and `LocalSources.reviews(sku, query)` to `shiokmart/data.py` so the agent can answer stock and review questions with proper unit conversions (`kg` → `g`) and conflict warnings.
3. **Make Citations Visible by Default in Streamlit UI:**
   - In `shiokmart/app.py`, `customer_visible_answer()` strips `\n\nSources: ...` unless `INTERNAL_REVIEW_MODE` is enabled.
   - **Recommendation:** Always show citations in the UI (or default to showing them clearly) so judges grading against [HARNESS_CHECKLIST.md](../project-brief/HARNESS_CHECKLIST.md) Criterion #2 (*"three demo answers with visible citations"*) always see them.

### 🟡 Priority 2: Build the Sanitized Ingestion & FAISS Vector Pipeline (This Week)

1. **Uncomment RAG Dependencies in [`conda-env.yml`](../../conda-env.yml):**
   - Uncomment `faiss-cpu>=1.7.4`, `langchain-community>=0.3.0`, and `langchain-text-splitters>=0.3.0`.
2. **Create `scripts/ingest/build_vector_store.py`:**
   - Reads read-only sources from `data/` and verified labels from `outputs/label_checked.json`.
   - Applies deterministic sanitization (PII redaction via `shiokmart.guardrails.redact`, 4-key review deduplication, unit normalization `kg` → `g`, opinion framing).
   - Builds the local FAISS index with rich citation metadata and saves to `outputs/faiss_index/`.
   - Logs exact embedding token usage and cost to `outputs/traces.sqlite` (`llm_calls` table) so observability remains 100% accurate.
3. **Integrate Hybrid Search into `shiokmart/data.py` & `shiokmart/tools.py`:**
   - In `product_enquiry_tool`: Try exact SKU/name SQL lookup first (`0 ms`, `\$0`). If 0 matches (or if the user asks a semantic/ingredient/review question like *"which products have shrimp paste?"* or *"what do reviews say about SM-1046?"*), fall back to FAISS similarity search, retrieve the candidate SKUs or review chunks, and attach `doc.metadata["source_citations"]` to `ToolResult.sources`.

### 🟢 Priority 3: Reconcile Documentation Contradictions Before Demo Day

As noted in [source-rules.md](../data/source-rules.md), the judging panel will look for consistency across docs and code:
1. **Unify the "Refunds Exceeding Order Value" Count:**
   - `domain_model.md` says **29**, `refund_exceeds_order_report.md` says **26** (or **22** with shipping, **36** with rejected), and `RISK_LOG.md` says **3**.
   - **Recommendation:** Standardize all docs to quote the exact breakdown from [refund_exceeds_order_report.md](../data/refund_exceeds_order_report.md): **26 non-rejected refunds exceed `order_total` (22 exceed `order_total + shipping_fee`; 36 total if including rejected; 29 if comparing all 1,310 refunds against `order_total + shipping_fee`)**.
2. **Fix Policy Rule in `ARCHITECTURE.md`:**
   - Line 80 of [ARCHITECTURE.md](../architecture/ARCHITECTURE.md) says *"Policies are versioned; system uses latest"*. Update it to match the Client Brief: *"System honours whichever of v2 (website) and v3 (draft) is more generous to the customer."*
3. **Update `ARCHITECTURE.md` Schema Names:**
   - Lines 280–295 of [ARCHITECTURE.md](../architecture/ARCHITECTURE.md) list table `products` with `weight_g` and `price_sgd`, whereas the actual SQL dump and `er_diagram.md` use table `catalog` with `net_weight_g` and `unit_price`. Align `ARCHITECTURE.md` with `er_diagram.md`.

