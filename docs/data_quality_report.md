# Data quality report

What was wrong with the client's data, and what we did about it.

## Product label images (64 photos)

| # | Problem | Where | Example | How we handled it |
|---|---|---|---|---|
| 1 | Best-before dates use four formats | `images/product_labels/` | `06/2027`, `04/07/2027`, `04 Jul 2027`, `11/12/26` | Label JSON keeps the date as printed. When loading into the database, parse all four and store as `YYYY-MM-DD` (team standard). Assume DD/MM (Singapore). Month-only dates become the last day of the month. Flag any other format. |
| 2 | Ambiguous day/month order | SM-1005, SM-1041 | `12/01/27` (12 Jan or 1 Dec?), `11/12/26` (11 Dec or 12 Nov?) | The label alone cannot settle it. Read as DD/MM/YY and record the assumption. |
| 3 | "NON HALAL" is only in the allergen line, with no halal mark | SM-1010, 1018, 1023, 1033, 1041, 1060 | "Contains pork - NON HALAL, soy, ..." | Stored as `NON HALAL`, so the app can say what the label states. |
| 4 | Label contradicts itself | SM-1014 | Name says "frozen", storage says "Keep refrigerated 0-4°C" | Report both and cite the label. Do not pick one. |
| 5 | AI reading errors | SM-1041, 1045, 1049 (batch), SM-1052 (SKU) | Batch `D8092` read instead of `D8902` | Corrected from the photos. Only checked rows are used (`verified` flag). |

## Product catalog and SKUs

| # | Problem | Where | Example | How we handled it |
|---|---|---|---|---|
| 1 | No labels for the 6 `SMX-` SKUs | `SMX-205`, `357`, `612`, `672`, `727`, `971` | `SMX-612` has no label. Its `SM-` twin `SM-1025` has the same name, but the price differs, the weight is blank, and the catalog says ambient while the twin's label says "Keep frozen -18°C" | Use the twin's label and say the facts come from the `SM-` product. Storage conflicts are shown, not hidden. (Team to confirm.) |
| 2 | Bundle SKUs are sold but not in the catalog | `order_items.sku` | `BND-CNY-01`, `BND-NDP-08`, `BND-RAYA-03`: 429 order lines, none in `catalog` | Found with `SELECT DISTINCT sku FROM order_items WHERE sku LIKE 'BND%'`. The catalog has no name, price or contents for them, so the app cannot say what a bundle contains. Ask the client. |

`SMX-` twins (matched by identical product name): SMX-205 / SM-1032, SMX-357 / SM-1028, SMX-612 / SM-1025, SMX-672 / SM-1011, SMX-727 / SM-1036, SMX-971 / SM-1010.

## Orders and refunds

| # | Problem | Where | Example | How we handled it |
|---|---|---|---|---|
| 1 | Some refunds are larger than the order total | `refunds`, `orders` | 26 refunds (not rejected), e.g. order 96817: total 45.57, refunded 53.46 | Listed in [refund_exceeds_order_report.md](refund_exceeds_order_report.md). |
