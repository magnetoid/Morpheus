# Catalogue 2 (R8): CSV with variants and images, and variants from options

Roadmap row R8 (`completion-roadmap-2026-12.md`). Target v0.227.0, no migration.

| Part | Where | Linda |
|---|---|---|
| Variants from options (Size: S, M × Colour: Red) | `catalog/options.py:create_variants`, page "Variants from options" off the product's Variants card | `products.create_variants` (approval) |
| CSV import: several rows per product, with variants and image addresses | `importers/adapters/csv_products.py`, photos by `importers.fetch_images` | none: a file is uploaded on the page, and Linda's chat takes no files |
| CSV export in the same columns | same module | none, a read |

Decisions:
- **Rows.** Rows with the same `slug` (else `sku`) are one product. A row with a `variant_…` or `option…`
  value is also a variant; a row with `image_url` is also a photo. A product row works as before.
- **Blank means "leave it".** A blank cell, or a column the file does not have, leaves what the product has.
  Before, a price-only file blanked the description and took the product off sale (status → draft).
- **Amounts.** A price that is no number is an error on that product, no longer 0. No currency in the file
  means the product's own, else the store's, no longer USD.
- **Nothing is deleted** by a file or by the options page: variants and photos they do not name stay.
- **Each product imports whole or not at all** (its own transaction); the rest of the file carries on.
- **Photos** are fetched after the import by a background task through `core.net.outbound_request`, so a
  slow host does not hold the page. A photo fetched once is remembered (`SourceMapping`), and an address
  that is this product's own photo is linked, so importing the export adds nothing twice. Failures show on the page
  under recent imports.
- **Options** are catalog's `Attribute` / `AttributeValue` (marked for variants), which the shop filter and
  the product markup already read. At most 3 options and 100 variants, as in Shopify.
- Existing combinations are kept as they are. An option added later gives the variants there are its first
  value (Shopify's rule). An option the variants already use cannot be left out.
- A product sold in one form has a hidden "Default" variant that counts its stock. Once it has real
  variants, that one is switched off, never deleted.
- New variants get a price of their own: saving a variable product sets the product's price to 0.
- Stock stays out of the export (importing it later would overwrite newer counts) and may be set by the
  `stock` column, now for a variant row too.
