# Catalogue 1 (R7): duplicate, bulk edit, scheduled publishing, replies to reviews

Roadmap row R7 (`completion-roadmap-2026-12.md`), in two releases. This file is the first one, v0.225.0.
Customs fields and parcel sizes (gap row F7) ship next on their own: a field needs a reader in the same
change, and theirs are the carrier quotes and labels.

| Part | Where | Linda |
|---|---|---|
| Reply to a review, shown under it | `catalog.Review.merchant_reply`, `reviews/replies.py`, `storefront/_review_reply.html` in every theme | `reviews.reply` (approval) |
| Publish a draft at a date and time | `catalog.Product.publish_at`, `catalog.publish_due` every minute | `products.schedule_publish` (approval) |
| Duplicate a product | `catalog/duplicate.py`, `PRODUCT_DUPLICATED` for each app's own data | `products.duplicate` |
| Bulk edit of price, tags, categories | `catalog/bulk_edit.py`, one page | `products.bulk_edit` (approval, price cap) |

Decisions:
- A reply is a column on `Review`, not a metafield: the shop's page reads `Review` already, and a store
  without the metafields app would lose its replies. Migration 0024 copies the replies typed so far.
- A copy is a draft with its own address, SKU and photo files. It takes no barcode or product code
  (they name one product), no stock, no "was" price (it never sold at one), no canonical address and no
  publish date. A booking listing cannot be copied here: its dates live in the booking app.
- Publishing at a time is for drafts only. Any other status clears the date, so a draft made later from
  an archived product is not published by an old date.
- Bulk price change is a percentage of the price each product and variant has; 0 stays 0, and a price
  never rounds down to 0. The form carries a stamp of the prices it was opened
  on, and a percentage is refused once they moved, so a double click changes them once.
