# Refunds larger than the order total

A short list of refunds where the refund amount is more than the order total, taken from the client's SQL data (`refunds` joined to `orders`).

## What counts

- `refund_amount` is more than `order_total`.
- Refunds with status `REJECTED` are left out, because no money was paid out.
- Each order has only one refund, so one refund row is one order.

## Result

- **26 refunds** on 26 orders. Together they are 1,219.40 refunded, which is 124.84 more than the order totals.
- 20 are `APPROVED` and 6 are `PENDING`.
- `order_total` may not include shipping. If a refund is allowed to cover the shipping fee too, 22 of the 26 are still over.
- Counting rejected refunds as well gives 36 orders. We use the stricter 26.
- 6 of the 26 refunds are allergy complaints ("allergic - no ingredient list online").

## The refunds

| Refund | Order | Order total | Shipping | Refunded | Over by | Status | Reason | Still over with shipping |
|---|---|---|---|---|---|---|---|---|
| 7781 | 96817 | 45.57 | 0.00 | 53.46 | 7.89 | Pending | expiry too near | Yes |
| 8188 | 99897 | 45.57 | 0.00 | 53.35 | 7.78 | Approved | item missing from parcel | Yes |
| 7019 | 90119 | 13.08 | 3.90 | 20.33 | 7.25 | Approved | item melted on arrival | Yes |
| 7830 | 97192 | 34.76 | 3.90 | 41.95 | 7.19 | Approved | allergic - no ingredient list online | Yes |
| 7440 | 93815 | 36.17 | 3.90 | 43.34 | 7.17 | Pending | item melted on arrival | Yes |
| 7833 | 97205 | 50.18 | 0.00 | 57.18 | 7.00 | Approved | damaged packaging | Yes |
| 7866 | 97465 | 87.10 | 0.00 | 94.01 | 6.91 | Approved | halal status unclear | Yes |
| 7463 | 93983 | 14.96 | 3.90 | 21.60 | 6.64 | Approved | customer changed mind | Yes |
| 8260 | 100487 | 53.58 | 0.00 | 59.63 | 6.05 | Approved | customer changed mind | Yes |
| 8238 | 100350 | 53.33 | 0.00 | 59.30 | 5.97 | Approved | item missing from parcel | Yes |
| 7116 | 90886 | 72.69 | 0.00 | 78.48 | 5.79 | Approved | allergic - no ingredient list online | Yes |
| 7190 | 91563 | 18.98 | 3.90 | 24.52 | 5.54 | Approved | damaged packaging | Yes |
| 8038 | 98670 | 8.60 | 3.90 | 14.05 | 5.45 | Approved | allergic - no ingredient list online | Yes |
| 7150 | 91215 | 18.78 | 3.90 | 24.09 | 5.31 | Approved | item missing from parcel | Yes |
| 7839 | 97257 | 16.91 | 3.90 | 22.10 | 5.19 | Approved | item missing from parcel | Yes |
| 7248 | 92135 | 105.47 | 0.00 | 109.91 | 4.44 | Pending | item melted on arrival | Yes |
| 7261 | 92229 | 22.44 | 3.90 | 26.67 | 4.23 | Pending | wrong item sent | Yes |
| 8133 | 99510 | 64.01 | 0.00 | 67.30 | 3.29 | Approved | customer changed mind | Yes |
| 7250 | 92163 | 44.70 | 0.00 | 47.77 | 3.07 | Approved | halal status unclear | Yes |
| 7227 | 91986 | 8.07 | 3.90 | 10.44 | 2.37 | Pending | halal status unclear | No |
| 8024 | 98594 | 12.82 | 3.90 | 14.94 | 2.12 | Approved | damaged packaging | No |
| 7114 | 90867 | 80.64 | 0.00 | 82.54 | 1.90 | Approved | allergic - no ingredient list online | Yes |
| 7583 | 94963 | 6.07 | 3.90 | 7.88 | 1.81 | Approved | wrong item sent | No |
| 7816 | 97128 | 82.98 | 0.00 | 84.60 | 1.62 | Pending | allergic - no ingredient list online | Yes |
| 7715 | 96199 | 11.30 | 3.90 | 12.76 | 1.46 | Approved | expiry too near | No |
| 7982 | 98230 | 85.80 | 0.00 | 87.20 | 1.40 | Approved | allergic - no ingredient list online | Yes |

## How to get the list

```sql
SELECT a.*, b.order_total, b.shipping_fee
FROM refunds a
JOIN orders b ON a.order_id = b.order_id
WHERE a.refund_amount > b.order_total
  AND a.status != 'REJECTED';
```

Customer names and phone numbers are in the `orders` table. They are left out of this report on purpose.

## Still to decide

- Whether a refund may include the shipping fee. This changes the count from 26 to 22.
