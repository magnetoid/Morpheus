---
summary: Holds every product, its photos, variants, categories, collections and tags, and sets how product photos look store-wide.
---

## What it's for

Your products live here: names, descriptions, prices, photos, variants (size, colour and so on), categories, collections and tags. It also decides the shape, crop and file format of every product photo in the store.

## Set it up

Open [](settings:catalog) to choose the frame every product photo is shown in ([](field:catalog.image_aspect_ratio)), whether a photo fills that frame or sits inside it with margins ([](field:catalog.image_fit)), and the quality and file format generated for each upload ([](field:catalog.image_quality), [](field:catalog.default_image_format)). [](field:catalog.pdp_image_width) and [](field:catalog.pdp_image_height) set the size of the photo on a product's own page. [](field:catalog.enable_avif_variant) also generates a second, smaller file for browsers that support it. If you make or label what you sell, enter the brand in [](field:catalog.default_brand): product pages and every shopping feed name it, unless an app knows better (a book's publisher). With neither, they name no brand.

## Common tasks

- Add, edit, archive or delete a product, its photos and its variants, from [](section:products).
- See each product's categories, collections, type and date added in the product list, sort by date added, and hide columns with Columns (your browser remembers).
- Give a product its sizes and colours at once: set its type to Variable, then choose From options on the Variants card. Every combination becomes a variant with its own SKU, price and stock, and shoppers can filter by them.
- Duplicate a product from its page: the copy is a draft, without stock or barcode.
- Change many at once: tick them in the list and choose Edit… to move prices by a percentage, or change tags and categories.
- Set a date and time on a draft, and it publishes itself.
- Build a category tree; opening a category also lists every product in the categories beneath it.
- Group products into a collection to feature together.
- Ask Linda to do any of this, or for a product's price history.

## Good to know

A download priced 0 (a PDF, say) is free and says so. On a variant that ships, 0 means the product's price; with [](field:catalog.give_away_print) on, a printed copy of a product priced 0 is free too, and shipping is still charged.

Coming back to From options later makes only the combinations that are missing. The variants you have are kept as they are, except that a new option gives them its first value. A variant is never deleted there.

Every price change is recorded, however it was made. When a product is on sale (its compare-at price is higher than its price), its page shows the lowest price it had in the 30 days before the reduction, as EU law requires; the line appears only when the recorded prices prove it. 

Your active top-level categories and their subcategories build the storefront's main navigation menu automatically. Switching a category off removes it from the menu along with everything beneath it. A variant's size, and a variant attribute named colour, material or pattern, tell search engines how the variants differ.
