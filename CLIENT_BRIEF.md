# Client Brief — ShiokMart Pte Ltd

*From: Jason Ho, Founder (your client contact)*

We sell local snacks online. 60% of CS tickets are "is this halal / what's inside / when does it
expire / where's my refund". Here's the problem: our website listings are incomplete — the truth
about ingredients, allergens, halal certification and expiry lives on the physical labels, which
we photograph every batch (`images/product_labels/`).

**What we want:** a CS assistant that answers product questions from the ACTUAL labels, checks
order/refund status from the database, and applies our returns policy correctly (note: v3 draft
vs v2 still on the website — honour the more generous one). Bonus my CFO will pay for: surface
refunds that exceed the original order value, and reconcile our double-listed SKUs.

**Known landmines:**
- After replatforming, some products exist twice (SM- and SMX- SKUs) at different prices.
- Bundle SKUs (BND-*) appear in orders but not in the catalog.
- Catalog weights in grams; 3PL report in kg; reviews complain in grams. Don't mix up.
- Allergy questions are safety-critical — wrong answer is worse than no answer.

**Data manifest:** `sql/shiokmart_commerce.sql` (11k orders), `tabular/` (3PL stock xlsx, courier
manifest CSV), `images/product_labels/`, `docs/` (2.2k reviews JSONL, returns policies, emails).

---

## Engagement rules (same for all teams)

You are a squad of **forward deployed engineers**. The client is non-technical.
A panel of judges will role-play your client contact at the demo.

**You must deliver, on presentation day (Sat 21 Nov 2026; per team: 5-minute pitch, 5-minute live demo, then Q&A from the panel; time slots to be scheduled):**

1. A working AI application using the LLM API endpoint provided in class (open API, key issued per team). No other paid AI services.
2. Ingestion of ALL data source types in this package (SQL, tabular, images, documents). The app must answer from *this* data, not model memory.
3. An architecture diagram and at least two Mermaid diagrams (e.g. data flow, sequence diagram of one query, ER diagram of your cleaned schema).
4. A one-page data quality report: what was wrong with the client's data and what you did about it.
5. A live demo in which the client (the judging panel) will ask unscripted questions.

**Constraints:**
- The raw data is too large to paste into a prompt. You are expected to build retrieval / pipelines, not a mega-prompt.
- Answers must cite their source (table, file, or image) so the client can verify.
- If the data cannot answer a question, the app must say so instead of guessing.
- Handle the data-protection issues you find. You may be asked about PDPA on demo day.

**Marking signal (what the client cares about):** correct answers on messy cross-source questions,
graceful handling of contradictions and missing data, clear architecture, and a demo that survives
questions you did not rehearse.
