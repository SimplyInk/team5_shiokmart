# Data audit: customer reviews

File: `data/docs/reviews/product_reviews.jsonl`. Checked 5 Nov 2026. Counts come from a full read of the file.

## Structure (clean)

- 2,200 rows, all valid JSON, one set of seven fields: `review_id`, `sku`, `stars`, `review`, `date`, `verified_purchase`, `channel`.
- `review_id` runs 60000–62199, with no duplicates or gaps.
- Types are consistent: IDs and stars are integers, `verified_purchase` is a boolean, `date` is a valid ISO date.
- Dates run from 2025-06-01 to 2026-06-30. No empty review text, no null SKUs.
- No `order_id` field. A review links to a product (SKU), not to an order.

## Values

- Stars: 1★ 628, 2★ 377, 3★ 180, 4★ 405, 5★ 610.
- Channels: LAZADA 595, SHOPEE 561, WEB 549, APP 495.
- Verified purchase: 1,781 true, 419 false.

## SKUs

- 2,030 rows use `SM-` and 170 use `SMX-` (three-digit codes).
- All 70 distinct SKUs match the catalogue. None is a bundle (`BND-*`), and no review refers to one.
- The `SMX-` to `SM-` mapping is confirmed (client, 17 Nov: an `SMX-` code is an alias of its `SM-` twin; see `domain_model.md`). Reviews are still kept under their raw SKU.

## Duplicates

- **One exact duplicate:** reviews 60589 and 62060 (SM-1064, LAZADA, 27 Jan 2026) have identical text. Dedupe on text, channel, date **and** SKU.
- **Same text on the same day, different products:** 99 more groups share text, channel and date but have different SKUs. Example: review 60005 (SM-1056) and review 61314 (SM-1050), both "nice but portion quite small for the price lah". These are generic phrases, not duplicates. Do not drop them when deduping on text, channel and date alone; that key would wrongly merge them.
- **Repeated text overall:** 226 distinct texts. 87 repeat, covering 2,061 rows. The most repeated text appears 217 times. Treat these as low-information when counting sentiment or themes.

## Content that needs care

- **Weight claims:** 382 gram mentions across 191 rows. Example: review 60006 (SM-1034), "packaging says 320g ... weighed it only 233g". Compare with the catalogue in grams, and report it as the customer's claim.
- **Allergy mentions (safety-critical):** 213 rows mention shellfish or prawn. Example: review 60018 (SM-1046) says the customer found prawn in the packet. Reviews are never the source for an allergy answer.
- **Halal mentions:** 186 rows. Example: review 60015 (SM-1010) asks whether the product is halal. Reviews are customer views, never a certification source.
- **Conflict found:** SM-1046 (Ondeh Ondeh Cake Mix) is labelled "Certified – MUIS" with gluten and milk. Neither reading of the label shows shellfish. Review 60018 says prawn was in the packet. This is flagged for a human photo check (`.review/manual_flags.json`).
- **Non-ASCII and emoji:** 220 rows. Keep as is.

## Personal data

- No phone numbers, email addresses or long numeric IDs in the text. This is a pattern check only; names would need a separate check.
- Do not quote reviewer names in outputs or screenshots.

## Handling rules for the app

- Cite `review_id` in every answer that uses a review.
- Report weight, allergy and halal mentions as customer claims, never as facts.
- Use the dedupe key text + channel + date + SKU.
- Mark generic repeats as low-information.

## Corrections to earlier notes

- The duplicate is confirmed on the four-field key (text, channel, date, SKU). On the three-field key there are 100 groups, not one.
- The earlier advice to dedupe on text, channel and date would merge unrelated reviews. Use the four-field key instead.
