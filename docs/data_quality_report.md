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

## 3PL stock file (`tabular/3pl_stock_on_hand.xlsx`)

Snapshot generated 30/06/2026, not live stock. 62 products: 54 `SM-`, 5 `SMX-`, 3 `BND-`. No duplicate SKUs and no zero or negative stock.

| # | Problem | Example | What it means for the app |
|---|---|---|---|
| 1 | Weight is in kg, the catalog is in grams | `SM-1025`: 0.4 kg here, 400 g in the catalog | Convert before comparing. For the 54 SKUs with both, kg x 1000 matches the catalog exactly. |
| 2 | `SMX-` SKUs hold separate stock with different weights | `SMX-612`: 568 units at 0.21 kg. `SM-1025`: 52 units at 0.4 kg. | Stock for one product is split across two SKUs, and the twins may not be the same pack. |
| 3 | Catalog weight is blank for 5 `SMX-` SKUs, but the 3PL file has one | `SMX-612` | The 3PL weight could fill the gap, but see problem 3. |
| 4 | Bundles have no weight or expiry | `BND-CNY-01` (43 units): "BUNDLE - SEE PACKLIST" | Contents unknown. See bundle problem above. |
| 5 | 11 catalog SKUs have no stock row | `SM-1012`, `1017`, `1018`, `1022`, `1033`, `1034`, `1042`, `1047`, `1063`, `1064`, `SMX-672` | The app cannot say whether these are in stock. |
| 6 | Descriptions are cut at 30 characters, in capitals | "KAMPONG KITCHEN ASSAM LAKSA PA" | Use the catalog name. |
| 7 | Expiry is text in DD/MM/YYYY and only the nearest batch | `08/10/2026`. 24 of 59 dates are before 4 Nov 2026. | Needs the same date conversion as the labels. |
| 8 | Free-text remarks | "QC hold 12 units" (11 rows), "short-dated - promo?" (7), "damaged ctn x1" (4) | Unclear whether stock includes held or damaged units, so "available stock" cannot be stated safely. |

## Customer reviews (`docs/reviews/product_reviews.jsonl`)

2,200 reviews, valid JSON, all 70 SKUs match the catalog. Full checks are in [review_data_audit.md](review_data_audit.md).

| # | Problem | Example | How we handle it |
|---|---|---|---|
| 1 | Reviews quote weights in grams, which can disagree with the catalog | 191 reviews, 382 mentions. Review 60006 (SM-1034): "packaging says 320g ... weighed it only 233g" | Report as the customer's claim, not a fact. Compare with the catalog weight in grams. |
| 2 | A review contradicts the label | Review 60018 (SM-1046) says there was prawn in the packet. The photo (`label_SM-1046.jpg`) says "Contains gluten, milk. May contain traces of nuts, sesame and gluten." and lists no shellfish. | The label is the source, and our data matches the photo. We cannot tell whether the review is wrong or about another batch. If asked about shellfish, give the label text, say a customer report disagrees, and refer to a person. Never answer an allergy question from a review alone. |
| 3 | Repeated and duplicate text | 226 distinct texts across 2,200 reviews. Reviews 60589 and 62060 (SM-1064, LAZADA, 27 Jan 2026) are identical. | Dedupe on text, channel, date and SKU. Treat generic repeats as low-information. |
| 4 | Halal and allergy mentions are opinions, not certification | 186 reviews mention halal. 213 mention prawn or shellfish. | Cite the `review_id` and say it is a customer review. Halal and allergen answers come from the label only. |
