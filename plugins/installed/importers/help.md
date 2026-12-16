---
summary: Brings products in from a CSV file or a Shopify store, and exports your products back out.
---

## What it's for
This brings product data into the store two ways: from a CSV spreadsheet, or directly from a Shopify store using an admin API token. Products come in and go out with their variants and photos. Running an import again with the same file, or the same shop, does not create duplicates.

## Set it up
Nothing to switch on. For a Shopify move, you will need the shop's name and an admin API token from Shopify, with read access to whichever of products, customers and orders you want to bring over.

## Common tasks
- Upload a CSV file of products to create or update them in [](page:csv). The page lists every column.
- Give each variant a row of its own: repeat the product's `slug`, then fill `option1_name` and `option1_value` (Size, M) and the `variant_…` columns.
- Put a photo's web address in `image_url`, or in `variant_image_url` for one variant. For more photos, add rows with only `slug` and `image_url`.
- Add a `stock` column, and optionally `warehouse_code`, to set units on hand at the same time.
- Download your current products as a CSV file from the same page, change it, and bring it back in.
- Enter a shop name and admin API token to bring products, customers and orders in from Shopify, in [](page:shopify).
- Choose which of products, customers and orders to bring over, using the checkboxes on that page.

## Good to know
A blank cell, or a column your file does not have, leaves what the product has, so a file with only `sku` and `price` changes only prices. Nothing is deleted: variants and photos the file does not name stay. A product with a mistake on one of its rows is left out whole, the rest still comes in, and the page says why.

Photos are fetched after the import, from addresses that start with https, and each one only once. Any that fail are listed under Recent imports. An audiobook edition is left out of the download, because it is narrated for its own book.

The CSV tool covers products only, not customers or orders. On a product with variants, put `stock` on each variant's row; the download leaves stock out. A larger Shopify store — more than a few thousand products — may need a developer to run the move from the server instead of this page, since this page works through the browser and waits for it to finish. Bringing in a WooCommerce store is possible but only from the server's command line today; there is no dashboard page for it yet.
