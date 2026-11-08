# Data audit

Every file in `data/`, opened, with its row or page count.

| File | What it is | Count |
|---|---|---|
| `sql/shiokmart_commerce.sql`, table `orders` | One row per order | 10,931 rows |
| table `order_items` | One row per item line | 20,834 rows |
| table `refunds` | At most one refund per order | 1,310 rows |
| table `catalog` | Product list | 70 rows |
| `images/product_labels/` | Product label photos | 64 photos |
| `tabular/3pl_stock_on_hand.xlsx` | Warehouse stock list (ACE Fulfilment) | 62 rows |
| `tabular/courier_manifest_jun2026.csv` | Courier shipments | 724 rows |
| `docs/reviews/product_reviews.jsonl` | Customer reviews | 2,200 rows |
| `docs/policies/returns_policy_v3_draft.txt` | Returns policy draft | 1 file |
| `docs/emails/2026-06-25_founder_brief.txt` | Email from the client | 1 file |

Problems found in these files are in `data_quality_report.md`.
