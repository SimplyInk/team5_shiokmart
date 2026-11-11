# ER diagram

Two views of the same data. Both use the corrected cardinalities checked against the dump.

## 1. SQL dump only (verified)

Each table label names its source: `MySQL:` for the four dump tables, `file:` for the other sources in the all-sources view.

The four tables as loaded from `data/sql/shiokmart_commerce.sql`. The dump declares no foreign keys, so the relationships are logical.

```mermaid
erDiagram
    direction LR
    catalog |o--o{ order_items : "sold as (SM-/SMX-; BND-* has no catalog row)"
    orders ||--|{ order_items : "contains (one or more)"
    orders |o--o| refunds : "has (zero or one)"

    catalog["MySQL: catalog"] {
        string sku PK "SM-NNNN or SMX-NNN; no duplicates"
        string product_name
        string brand
        decimal unit_price "SGD"
        int net_weight_g "grams; NULL for all SMX- rows"
        string storage_type "ambient | chilled | frozen"
        string status
    }

    orders["MySQL: orders"] {
        int order_id PK "90001-100931"
        date order_date
        string customer_name "PII - need masking/sanitisation"
        string customer_phone "PII - need masking/sanitisation"
        decimal order_total "SGD"
        decimal shipping_fee "SGD"
        string channel "APP | LAZADA | SHOPEE | WEB"
        string status "DELIVERED | PARTIAL_REFUND | REFUNDED | CANCELLED"
    }

    order_items["MySQL: order_items"] {
        int line_id PK
        int order_id FK
        string sku FK "SM-, SMX- or BND-*"
        int qty
        decimal unit_price "SGD"
    }

    refunds["MySQL: refunds"] {
        int refund_id PK
        int order_id FK "at most one per order"
        date refund_date
        decimal refund_amount "SGD; 29 exceed order_total + shipping_fee"
        string reason "free text"
        string status "APPROVED | REJECTED | PENDING"
    }
```

## 2. All sources

Include all data resource from sql, csv, excel, image, and json files.
- courier: courier_manifest_jun2026.csv
- product_reviews: product_reviews.jsonl
- PL_stocks (3PL stock): 3pl_stock_on_hand.xlsx
- product_label: images of product labels

```mermaid
erDiagram
    direction LR
    catalog o|--o{ order_items : "optional SKU link"
    orders ||--|{ order_items : "each order contains one or more order_items"
    orders |o--o| refunds : "each order could have zero or one refund"
    orders o|--o| courier : "optional shipment"
    catalog o|--o| PL_stocks : "optional SKU match (3 BND-* rows have no catalog SKU)"
    catalog |o--o| product_label : "SKU match: label photo (zero or one)"
    catalog ||--o{ product_reviews : "each review has exactly one SKU (all 2,200 match)"

    catalog["MySQL: catalog"] {
        string sku PK
        string product_name
        string brand
        decimal unit_price
        int net_weight_g
        string storage_type
        string status
    }

    orders["MySQL: orders"] {
        int order_id PK
        date order_date
        string customer_name
        string customer_phone
        decimal order_total
        decimal shipping_fee
        string channel
        string status
    }

    order_items["MySQL: order_items"] {
        int line_id PK
        int order_id FK
        string sku FK
        int qty
        decimal unit_price
    }

    refunds["MySQL: refunds"] {
        int refund_id PK
        int order_id FK
        date refund_date
        decimal refund_amount
        string reason
        string status
    }

    courier["file: courier_manifest_jun2026.csv"] {
        string consignment_no PK
        string order_ref FK
        date handover_date
        string courier
        decimal weight_declared_kg
        string cod "N in all rows"
        string delivery_status
    }

    PL_stocks["file: 3pl_stock_on_hand.xlsx"] {
        string sku PK
        string description_3pl
        int qoh
        decimal unit_weight_kg
        string location
        string expiry_nearest_batch "dd/mm/yyyy text in source; one batch per SKU only, no batch list"
        string remarks
    }

    product_label["file: label_SKU.jpg"] {
        string sku PK "SM- only; source image is label_SKU.jpg"
        string brand
        string product_name
        int net_weight_g "grams; matches catalog for all 64"
        string ingredients
        string allergens_contains
        string allergens_may_contain
        string halal_status "CERTIFIED | NOT_CERTIFIED | NON_HALAL | NONE (coded)"
        string halal_text "verbatim halal wording"
        string best_before "text; formats vary"
        string batch_no PK "a SKU can have several batches; label facts are keyed by sku + batch_no"
        string storage
        string manufacturer
    }

    product_reviews["file: product_reviews.jsonl"] {
        int review_id PK
        string sku FK
        int stars
        string review
        date date
        boolean verified_purchase
        string channel
    }
    policy_clause["file: returns_policy_v3_draft.txt (v3 DRAFT, Mar 2026)"] {
        string policy_version "v3_draft; v2 is on the website but not in our data"
        int clause_no PK "1-6 plus the internal note"
        string applies_to "storage_type or channel, where the clause says so"
        string rule_kind "window | refund | expiry | method | escalation | note"
        string text "verbatim clause"
    }

    founder_brief["file: 2026-06-25_founder_brief.txt"] {
        date sent_date
        string subject
        string body_summary "our summary only; sender and recipient addresses are not stored"
    }

    catalog }o--o{ policy_clause : "clauses apply by storage_type (chilled, frozen, ambient)"

## Notes

- `product_reviews.sku` logically references `catalog.sku`. Each review references exactly one catalog SKU (all 2,200 do). Every catalog SKU has at least one review (70 of 70), though the cardinality is kept as zero or many.
- `PL_stocks` is the 3PL stock report (`3pl_stock_on_hand.xlsx`). It is the internal name in the diagram, because Mermaid entity names cannot start with a digit; the label shows the file name.
- Courier `order_ref` has an `SM-` prefix and must be converted to the numeric `orders.order_id` before joining (for example, `SM-100586` becomes `100586`). This works for all 724 rows. Do not confuse the prefix with product SKUs, which also start with `SM-`.
- Types for the non-SQL sources are our choice, not a schema from the client. They come from sampling the files, and the checks are: `cod` is `N` in every courier row, so it's a string; `expiry_nearest_batch` is `dd/mm/yyyy` text in the 3PL file; `verified_purchase` is a JSON boolean; `weight_declared_kg` and `unit_weight_kg` are kilograms and label net weight is grams. Confirm each type by parsing every row before the schema is used.
- Cardinalities for the SQL tables were checked against the dump: every order has 1–5 lines; no order has more than one refund; 9,621 of 10,931 orders have no refund.
- `product_label` covers 64 label images for 70 catalog SKUs, so the link is zero or one. Fields come from `scripts/extract_labels.py`, saved by Whale as `data/images/product_labels/.vlm-gpt-4o-mini/label_checked.json`. The script calls gpt-4o-mini (the course model); the file does not record the model or run settings, so Whale should confirm them. Our own 5-label run matched it except for wording. Net weight matches the catalog for all 64. Spot-checked against the images: SM-1003, SM-1005, SM-1010 (the three non-halal ones); SM-1001 is unchecked. An independent Tesseract OCR run (`scripts/ocr_labels.py`) agrees with the transcription on the non-halal statement for all 64 labels; net weight appears in the OCR text for 59 of 64, and those five need checking against the image.
- Halal is safety-critical: store it as a coded `halal_status`, never as free text. Labels say "NON HALAL" or "NOT CERTIFIED HALAL", or have no halal statement at all. "No halal information on the label" must not be answered as halal.
- `PL_stocks`: 62 rows, of which 59 match a catalog SKU; the other 3 are `BND-*` bundles. There is no direct link from `PL_stocks` to `order_items`, because that would duplicate the path through `catalog` and add no fact.
- Batch is part of the key for label facts. One SKU can have several batches with different expiry dates, and a new batch can reuse the SKU code. A photo is evidence only for the batch printed on it. The 3PL file gives one expiry per SKU, so it cannot list batches.
- `policy_clause` comes from `data/docs/policies/returns_policy_v3_draft.txt`. The file is a DRAFT (Mar 2026, pending legal review). Its own note says the v2 policy, still on the website, gives a 14-day window for everything. Legal's instruction is to honour whichever version is more generous until the website changes. v2 is not in our data, so the policy answer must say which version it used.
- `founder_brief` is the client's email of 25 Jun 2026. It is the source of the questions and the traps (halal, ingredients, expiry, refunds, double-listed SKUs, bundles). The email carries personal data in its headers (sender and recipient addresses). We store only the date, the subject and our summary, and never the addresses.
- The 6 catalog SKUs with no label photo are exactly the `SMX-` codes (`SMX-205`, `SMX-357`, `SMX-612`, `SMX-672`, `SMX-727`, `SMX-971`). Label lookups for these products must go through their `SM-` alias. The proposed `sku_alias` table is on hold. Its draft is archived in `.ai/archive/erd_sql_verified.md`, and it needs client confirmation.

## Architecture layers: source, inferred relationships, implementation (added 12 Nov 2026)

Four layers. Each arrow is a one-way build step. Nothing writes back to a layer below it.

```mermaid
flowchart TB
  subgraph SSOT["1. Source of truth (read-only)"]
    MYSQL[(MySQL shiokmart: catalog, orders, order_items, refunds)]
    FILES[/3PL xlsx, courier CSV, reviews JSONL, policy TXT, emails/]
    PHOTOS[/label photos: data/images/product_labels/]
  end
  subgraph REL["2. Inferred relationships (checked, not assumed)"]
    R1[catalog.sku = order_items.sku]
    R2[orders.order_id = refunds.order_id]
    R3[courier order_ref SM-NNNNNN = orders.order_id]
    R4[label photo SKU = catalog.sku]
    R5[SMX-nnn twin of SM-nnnn by identical name: candidate only]
    R6[BND-* in order_items, absent from catalog: gap]
  end
  subgraph IMPL["3. Implementation"]
    SQLITE[(db/product_labels.db: stages 1 to 3 workspace, SQLite)]
    FACTS[(verified_facts.fact / gap, MySQL)]
    IDC[(verified_facts.identity_candidate, MySQL)]
  end
  subgraph SERVE["4. Chatbot (serving)"]
    TOOLS[tools: live queries to MySQL for orders, refunds, catalog, 3PL]
    LABEL[label answers: from fact only, with citation]
  end
  PHOTOS -->|stages 1 to 3, human decisions| SQLITE
  SQLITE -->|stage 4 distil| FACTS
  MYSQL --> R1 & R2 & R3 & R4 & R5 & R6
  MYSQL -->|stage 4 candidates, read-only| IDC
  FACTS --> LABEL
  MYSQL --> TOOLS
  R5 -.->|unconfirmed, not used| IDC
```

Notes:
- Facts are kept only where a person has reviewed and chosen the statement (label fields). Live orders, refunds and stock are read from MySQL at question time, not copied.
- The reader account cannot read `catalog.price`. That is a column grant on purpose, so prices are not used in answers.
- Identity candidates (SMX twins, bundle codes) are recorded, not decided. They wait for a client or team confirmation.
