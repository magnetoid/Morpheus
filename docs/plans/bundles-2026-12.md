# R9 — Bundles (v0.232.0)

Roadmap row R9 (`docs/plans/completion-roadmap-2026-12.md`). A bundle is a product sold at its
own price whose stock is the stock of the products inside it.

## Today

`Product.product_type` already offers `bundle`, but nothing says what is inside one: it is sold
like a simple product, holds no stock (`orders/_is_inventoried` skips it) and the pages call it in
stock whatever its contents hold.

## Decisions

- **Fixed contents only.** A bundle lists products (a variant, or the product's own stock variant)
  with a quantity each. No "pick three", no bundle inside a bundle, no service, at most 20 lines.
- **Price = the bundle's own price** (roadmap). Promotions, price lists and the price filter treat
  it like any other product.
- **Stock is the components'.** One order line for the bundle; inventory expands it when it holds,
  sells, releases and restocks (`_line_stock`). A bundle with no contents is sold as itself, as today.
- **Availability** (pages, feeds, JSON-LD) is the components': out of stock when any tracked
  component cannot cover one bundle, backorder when one takes backorders. A component whose
  tracking is off counts as in stock.
- No new setting: a component's own backorder policy decides, as for a single product.

## Pieces

| Where | What |
|---|---|
| `catalog/models.py` | `BundleComponent(bundle, product, variant?, quantity, position)` + migration |
| `catalog/bundles.py` | `components`, `set_components` (validates, replaces atomically), `stock_lines` |
| `inventory/services.py` | `_line_stock(item)` for reserve and restock; bundle availability |
| `catalog` editor card | "In this bundle" on the product form (`PRODUCT_FORM_CARDS` / `_SAVED`), bundle type only |
| `catalog` storefront block | `pdp_below_price`: what is inside, linked |
| Linda | `products.bundle` (read) and `products.set_bundle` (write, `catalog.write`) |
| docs | catalog `help.md`, `CLAUDE.md` convention, release notes |

## Tests

`catalog/tests/test_bundles.py` (validation, replace, no nesting, no self), `inventory/tests/test_bundle_stock.py`
(a bundle order holds, sells, releases and restocks each component; short component refuses the
order; availability), editor card round-trip, PDP block, the two tools.

## Later

Cart-time hold for bundles (Redis), GraphQL `bundleComponents`, mix-and-match bundles.
