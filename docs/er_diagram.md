# ER diagram

The four tables as loaded from the client's SQL file (`data/sql/shiokmart_commerce.sql`). Drawn by Ling Ling.

Include all data resource from sql, csv, excel, image, and json files.
- courier: courier_manifest_jun2026.csv
- product_reviews: product_reviews.jsonl
- 3PL_stocks: 3pl_stock_on_hand.xlsx
- product_label: images of product labels
  
```mermaid
erDiagram
    catalog o|--o{ order_items : "optional SKU link"
    orders ||--o{ order_items : "contains"
    orders ||--|| refunds : "has"
    orders o|--o| courier : "optional shipment"
    catalog o|--o| PL_stocks : "optional SKU match"
    PL_stocks o|--o{ order_items : "optional SKU match"
    catalog ||--|| product_label : "SKU match"
    catalog o|--o{ product_reviews : "reviews by SKU"

    catalog {
        string sku PK
        string product_name
        string brand
        decimal unit_price
        int net_weight_g
        string storage_type
        string status
    }

    orders {
        int order_id PK
        date order_date
        string customer_name
        string customer_phone
        decimal order_total
        decimal shipping_fee
        string channel
        string status
    }

    order_items {
        int line_id PK
        int order_id FK
        string sku FK
        int qty
        decimal unit_price
    }

    refunds {
        int refund_id PK
        int order_id FK
        date refund_date
        decimal refund_amount
        string reason
        string status
    }

    courier {
        string consignment_no PK
        string order_ref FK
        date handover_date
        string courier
        decimal weight_declared_kg
        decimal cod
        string delivery_status
    }

    PL_stocks["3PL_stocks"] {
        string sku PK
        string description_3pl
        int qoh
        decimal unit_weight_kg
        string location
        date expiry_nearest_batch
        string remarks
    }

    product_label {
        string sku PK
        string brand
        string product_name
        int net_weight_g
        string ingredients
        string allergen_info
        string halal_cert_ind
        date best_before
        string batch_no
        string storage
        string manufactured
    }

    product_reviews {
        int review_id PK
        string sku FK
        int stars
        string review
        date date
        string verified_purchase
        string channel
    }
```
## Notes

- `product_reviews.sku` logically references `catalog.sku`. Each catalog SKU may have zero or many reviews; each review should reference one catalog SKU.
- `PL_stocks` is a Mermaid-safe identifier displayed as `3PL_stocks`.
- Courier `order_ref` may require transformation to match numeric `orders.order_id` (for example, `SM-100586` to `100586`).
- Types for external-source columns are inferred and should be checked against the physical schema.
