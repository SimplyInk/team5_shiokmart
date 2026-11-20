# Data quality report

What was wrong with the client's data, and what we did about it. Figures rechecked on 13 Nov 2026; implementation status synced on 20 Nov 2026.

| Source | What was wrong | What we did |
|---|---|---|
| **Labels** (64 photos) | Best-before dates use three formats; 8 can be read two ways (`12/01/27` is 12 Jan or 1 Dec). | Read day first, as the client ruled on 17 Nov (`12/01/27` is 12 Jan 2027). The answer gives the date, shows what the label printed, and cites the photo. |
| | 7 labels say "NON HALAL" in the allergen line; for 6 (e.g. SM-1010) it is the only halal wording. | Those 6 are stored as NON HALAL (SM-1005 has its own NOT CERTIFIED HALAL line). |
| | SM-1014 is named "frozen" but its label says "Keep refrigerated 0-4°C". | Storage comes from the label (client ruling, 17 Nov): the answer gives the label line and cites the photo. The catalog storage column is not shown as storage. |
| | AI reading errors (batch `D8092` for `D8902`, a wrong SKU). | Corrected from the photos. Only rows a person checked are used. |
| **Catalog** | 6 `SMX-` SKUs repeat an `SM-` product at another price, with no label (SMX-612 SGD 11.74, SM-1025 SGD 13.04). | An `SMX-` code is the same product as its `SM-` twin (client ruling, 17 Nov: the `SMX-` price is a stale promotion). The answer uses the `SM-` price and label and says so. It never mentions a price difference ([source-rules.md](source-rules.md)). |
| | 429 order lines for 3 bundle SKUs (`BND-*`) missing from the catalog. | They are real gift bundles (client, 17 Nov). Answers show the festival name (`Chinese New Year`, `National Day`, `Hari Raya`) and confirm `BND-RAYA-03` is halal (`C7`, PR `#87`); contents/allergens go to a person until pack lists arrive. |
| **Orders and refunds** | 26 refunds (not rejected) exceed the order total, by SGD 124.84 in all (36 with rejected ones, 22 if shipping may be refunded). | Customers see status and amount only. Staff mode shows the finding ([report](refund_exceeds_order_report.md)) and applies the shipping-fault distinction (`B12`, PR `#88`). |
| | 516 of 1,310 refunds on refunded orders are not approved (126 `PARTIAL_REFUND` orders have a `REJECTED` refund). | The refund record is authoritative (client, 17 Nov). The customer sees its status, amount and date; Staff mode shows the order-against-refund mismatch ([domain model](../architecture/domain_model.md) R8). Client/CFO lists are exported via `scripts/monitoring/export_client_lists.py` (`F10`, PR `#88`). |
| **Courier file** | June 2026 only (724 of 10,931 orders). The order reference has an `SM-` prefix (`SM-100208`). | Strip the prefix to join. The client confirmed it is the courier handover, not proof of delivery, and no delivery data exists for any month ([er_diagram.md](er_diagram.md)). When no courier handover row exists, the app falls back to the delivery estimate (`order_date + 3 working days`, `B5`, PR `#73`). |
| | Only 306 of 724 match the order status (163 DELIVERED orders show RTS, 148 LOST_CLAIM). | The courier file takes precedence, and the answer says so. |
| **3PL stock** | A 30/06/2026 snapshot. Weights in kg (catalog in g). Nearest-batch expiry only. QC-hold notes. 11 catalog SKUs have no row. | Convert kg to g (matches all 54 SKUs with both). Show the snapshot date and hold notes. Say "no stock record" when missing. |
| **Reviews** (2,200) | 226 distinct texts, 1 exact duplicate. 191 quote weights. Review 60018 (SM-1046) reports prawn that the label does not list. | Dedupe on text, channel, date and SKU. Show as customer opinion. Never answer allergy or halal from a review ([audit](review_data_audit.md)). |
| **Returns policy** | Draft v3 says 7 days for ambient items, website v2 says 14, and legal says to honour the more generous. | Applied clause by clause (client, 17 Nov): ambient 14 days unopened, plus v3's expiry, wrong-item and 24-hour perishable rules. Clear cases say "qualifies under clause X", never "approved"; the rest go to a person. Customers see a plain summary; the draft clauses stay in Staff mode ([client rulings](client_rulings_17nov.md)). |
| **Personal data** (PDPA) | Orders hold `customer_name` and `customer_phone`. Refunds hold a free-text reason. | The app's database account cannot read them. Phones, emails, NRIC and FIN numbers and self-introduced names are redacted. Private-data questions are refused ([PDPA note](pdpa_note.md)). |

**Client rulings (17 Nov)** ([full record](client_rulings_17nov.md))
- A SKU has several batches at once and a new batch never gets a new SKU, so a date is for the batch in the photo.
- An `SMX-` code is the same product as its `SM-` twin; the `SM-` price and label are correct.
- Bundles are real gift bundles; the client will send the contents. Shipping is refunded only when the fault is ours.
