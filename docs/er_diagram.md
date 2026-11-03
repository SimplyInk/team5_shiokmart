# ER diagram

The four tables as loaded from the client's SQL file (`data/sql/shiokmart_commerce.sql`). Drawn by Ling Ling.

```mermaid
erDiagram
    catalog o|--o{ order_items : "may include (optional link)"
    orders ||--o{ order_items : contains
    orders ||--|| refunds : "has"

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
```
