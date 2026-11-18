# Domain model

Status: DRAFT. Two views of the same business model. Both use facts checked against the data on 4 Nov 2026.

- **Section 1** covers the four SQL tables: business concepts, rules, and which rules the data breaks.
- **Section 2** covers every data format in the client package, with the join keys between them.

Companion ERDs: `docs/er_diagram.md` (tables and keys). The cleaned-schema proposal (`sku_alias`) is on hold. Its draft is kept outside the repo.

## 1. SQL dump only

### Concepts

```mermaid
classDiagram
    direction LR
    class Product {
        <<MySQL: catalog>>
        +sku : SM- code; an SMX- code is an alias of its SM- twin (client, 17 Nov)
        +name
        +brand
        +unitPriceSGD
        +netWeightGrams
        +storageType : ambient|chilled|frozen
        +isActive
        +note name and brand also on label photo
    }
    class Bundle {
        <<MySQL: order_items, BND rows>>
        +bundleSku : BND-*
        +note : BND SKU in order_items; not in catalogue; contents in packlist, not in data
    }
    class Order {
        <<MySQL: orders>>
        +orderId
        +placedOn
        +channel : APP|LAZADA|SHOPEE|WEB
        +totalSGD
        +shippingSGD
        +status
    }
    class OrderLine {
        <<MySQL: order_items>>
        +lineId
        +qty
        +unitPriceSGD
    }
    class Refund {
        <<MySQL: refunds>>
        +refundId
        +amountSGD
        +reason : free text
        +status : APPROVED|REJECTED|PENDING
        +refundDate
    }

    Product "0..1" <-- "0..*" OrderLine : sold as
    Bundle "0..1" <-- "0..*" OrderLine : sold as
    Order "1" *-- "1..*" OrderLine
    Order "1" -- "0..1" Refund : may have

```

`OrderLine` points at either a `Product` or a `Bundle`, never both. `Bundle` is not in the catalogue. That is the BND trap.

### Rules

| # | Rule | Data status (dump, 4 Nov 2026) | Checked against |
|---|---|---|---|
| R1 | A product has one canonical SKU. `SMX-` codes are aliases for an `SM-` product. | Catalogue has no duplicate SKUs. Six `SMX-` rows exist in the catalogue and 1,797 order lines use `SMX-`. The six pairs were matched by name only; the client confirmed on 17 Nov that each `SMX-` code is the same product as its `SM-` twin, and that the `SM-` price and label are correct ([client rulings](../data/client_rulings_17nov.md), ruling 6). | `catalog`, `order_items` |
| R2 | Every order line refers to a product or a bundle. | 429 lines use `BND-*` (3 codes), none in the catalogue. No line is orphaned from its order. | `order_items`, `catalog` |
| R3 | A refund is at most one per order. | Holds: 1,310 refunds, at most one per order. | `refunds` |
| R4 | A refund should not exceed what was paid (`order_total`, or `order_total + shipping_fee`). | Broken in **26 non-rejected refunds** vs `order_total` (**22** vs `order_total + shipping_fee`; **36** total if including rejected refunds; **29** across all 1,310 refunds vs `order_total + shipping_fee`). See `docs/data/refund_exceeds_order_report.md`. Surface to the CFO; do not silently cap. | `refunds`, `orders` |
| R5 | Weights are grams in the catalogue and kg in the 3PL report. Keep units separate. | Catalogue weight is in grams; the 6 `SMX-` rows have NULL weight. | `catalog`, 3PL xlsx |
| R6 | Customer PII stays out of prompts and outputs. | `customer_name` and `customer_phone` sit on `orders`. | `orders` |
| R7 | Refund reasons can be safety-critical. | Reasons include "allergic - no ingredient list online". These go to escalation, not the standard refund flow (policy v3 point 6). | `refunds`, policy v3 txt |
| R8 | An order marked `REFUNDED` or `PARTIAL_REFUND` has a refund record; `refunds` is authoritative. | All 1,310 refund-status orders have a refund row, but 516 are `REJECTED` or `PENDING` (`PARTIAL_REFUND`: 126 `REJECTED`, 122 `PENDING`; `REFUNDED`: 150 `REJECTED`, 118 `PENDING`). Per Jason Ho (17 Nov 2026), tell the customer the `refunds` status and date; put order-vs-refund mismatches with amounts in Staff mode / the staff list. | `orders`, `refunds` |

### Status vocabularies (observed)

- `orders.status`: DELIVERED 9,197 · PARTIAL_REFUND 631 · REFUNDED 679 · CANCELLED 424
- `refunds.status`: APPROVED 794 · REJECTED 276 · PENDING 240
- `orders.channel`: APP 4,371 · LAZADA 2,236 · SHOPEE 2,166 · WEB 2,158
- `catalog.storage_type`: ambient 50 · frozen 13 · chilled 7

Store status values as enums in the cleaned schema, and test them against the observed lists.

### Open questions (SQL)

- ~~Does the `SMX-` to `SM-` mapping hold?~~ Resolved (client, 17 Nov): yes, each `SMX-` code is an alias of its `SM-` twin. The client also wants a list of the twins with both prices.
- A refund has no link to order lines, so the model cannot say which items were refunded or prove a partial refund's value. Ask the client whether a refund-to-line link exists in 3PL, courier or email records. Otherwise, partial refunds are reported at order level only.

## 2. All data formats

### Formats and what they contain

| Format | File | Shape | Notes |
|---|---|---|---|
| SQL dump | `data/sql/shiokmart_commerce.sql` | 4 tables, about 33,000 rows | Parsed with a quote-aware parser. See section 1. |
| Spreadsheet (xlsx) | `data/tabular/3pl_stock_on_hand.xlsx` | Sheet "Stock On Hand", title in row 1, header in row 3, 62 SKU rows | 3PL stock report. Unit weight in **kg**. Expiry stored as text `dd/mm/yyyy`. Includes 3 `BND-*` rows. |
| CSV | `data/tabular/courier_manifest_jun2026.csv` | 724 rows, 7 columns | Courier handover. `order_ref` is `SM-NNNNNN`, not the SQL integer. `weight_declared_kg` in kg. `delivery_status` is DELIVERED, RTS or LOST_CLAIM. `cod` is N in all rows. |
| JSONL | `data/docs/reviews/product_reviews.jsonl` | 2,200 lines | Fields: review_id, sku, stars, review, date, verified_purchase, channel. All SKUs match the catalogue. Review text quotes weights in **grams**. |
| Plain text (policy) | `data/docs/policies/returns_policy_v3_draft.txt` | 6 numbered rules and an internal note | v3 draft. The note says v2 is still on the website, and legal says honour the more generous one. |
| Plain text (email) | `data/docs/emails/2026-06-25_founder_brief.txt` | Email headers and body | Client brief. Contains email addresses; do not copy them into outputs. |
| Images | `data/images/product_labels/label_<SKU>.jpg` | 772 × 968 RGB JPEG; 64 files, all `SM-` | Physical label photos. Source of truth for ingredients, allergens, halal and expiry. Extracted with `scripts/extract_labels.py` (gpt-4o-mini, saved in `.vlm-gpt-4o-mini/`) and by Tesseract OCR (`.ocr-tesseract/`). |

### Domain model across sources

```mermaid
classDiagram
    direction LR
    class Product {
        <<MySQL: catalog>>
        +sku SM-NNNN, default
        +name
        +brand
        +storageType
    }
    class Bundle {
        <<MySQL: order_items; file: 3pl_stock_on_hand.xlsx>>
        +bundleSku BND-*
        +note packlist missing, contents unknown
    }
    class Order {
        <<MySQL: orders>>
        +orderId int
        +channel
        +status
        +totalSGD
    }
    class OrderLine {
        <<MySQL: order_items>>
        +qty
        +unitPriceSGD
    }
    class Shipment {
        <<file: courier_manifest_jun2026.csv>>
        +consignmentNo
        +orderRef SM-NNNNNN
        +courier
        +deliveryStatus
        +weightKg
    }
    class StockPosition {
        <<file: 3pl_stock_on_hand.xlsx>>
        +sku
        +qoh
        +unitWeightKg
        +location
        +nearestExpiry
        +remarks
    }
    class Review {
        <<file: product_reviews.jsonl>>
        +reviewId
        +stars
        +text
        +date
        +verified
        +channel
    }
    class PolicyVersion {
        <<file: returns_policy_v3_draft.txt>>
        +version v2|v3-draft
        +rules
        +status
    }
    class LabelImage {
        <<file: label_SKU.jpg, extract_labels.py and OCR>>
        +sku SM- only
        +brand
        +productName
        +netWeightGrams
        +ingredients
        +allergensContains
        +allergensMayContain
        +halalStatus coded
        +halalText verbatim
        +bestBefore text
        +batchNo
        +storage
        +manufacturer
    }
    class Refund {
        <<MySQL: refunds>>
        +amountSGD
        +reason
        +status
    }

    Product "0..1" <-- "0..*" OrderLine : sold as
    Bundle "0..1" <-- "0..*" OrderLine : sold as
    Order "1" *-- "1..*" OrderLine
    Order "1" -- "0..1" Shipment : joined via orderRef
    Product "0..1" -- "0..1" StockPosition : stocked as
    Product "1" -- "0..*" Review : reviewed as
    Product "1" -- "0..1" LabelImage : labelled by
    Order "1" -- "0..1" Refund : may have
    Refund "0..*" -- "1" PolicyVersion : judged under

```

### Join keys and how to make them

| Join | Key in source A | Key in source B | Transform needed |
|---|---|---|---|
| Order to shipment | `orders.order_id` (int 90001–100931) | `courier.order_ref` `SM-NNNNNN` | Strip `SM-`, cast to int. All 724 courier rows match an order after this. |
| Product to stock | `catalog.sku` | 3PL `SKU` | Normalise SMX-/SM- first. 59 of 62 match; the 3 `BND-*` rows have no catalogue product. |
| Product to review | `catalog.sku` | `review.sku` | All 2,200 reviews match a catalogue SKU. Normalise SMX-/SM- for aggregation. The audit notes report 87 repeated texts (not re-checked). |
| Product to label | `catalog.sku` | `label_<SKU>.jpg` | 64 labels for 70 catalogue SKUs. The 6 without labels are exactly the `SMX-` codes, so their lookups use the `SM-` twin's label (client ruling, 17 Nov: `SMX-` is an alias of `SM-`). |
| Refund to policy | `refund` + channel + order date | policy version | The more generous rule, clause by clause (client, 17 Nov). |

### Unit rules

- Catalogue weight: grams (`net_weight_g`).
- 3PL unit weight: kilograms (`Unit Wt (kg)`).
- Courier declared weight: kilograms (`weight_declared_kg`).
- Review weight mentions: grams.
- Label net weight: grams. Matches the catalogue for all 64 labels.

Convert only inside a named function, and tag every number with its unit before it reaches a prompt.

### Label checks (status)

- Net weight matches the catalogue for all 64 labels (`extract_labels.py` output).
- Tesseract OCR agrees with the `extract_labels.py` output on the non-halal statement for all 64 labels. Net weight appears in the OCR text for 59 of 64; the other 5 need checking against the image.
- Image spot-checks: SM-1003, SM-1005 and SM-1010 match their transcriptions. SM-1001 and the rest are not yet checked.

### Gaps to verify

- ~~Expiry date formats on the label images.~~ Resolved (client, 17 Nov): dates are day first (12/01/27 is 12 Jan 2027), and a two-number date with a four-digit year is month and year.
- Whether any shipment `order_ref` is repeated. All 724 rows have distinct refs.
- ~~Which of the 6 `SMX-` alias pairs the client confirms.~~ Resolved (client, 17 Nov): all six.
