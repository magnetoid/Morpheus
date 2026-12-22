# R11 — Paginated catalogue and filters over GraphQL (v0.233.0)

Roadmap row R11 (`completion-roadmap-2026-12.md`). GraphQL's `products(first, featured, search,
category)` returns at most 100 products with no way to the next ones, no filters beyond a category
and no sort. A headless shop or an agent cannot list a catalogue of 340 books, nor offer the filters
the shop's own product list offers (genre, author, format, size, price).

## One rule for both doors

The shop's product list (`storefront/views/catalog.py:product_list`) holds the filter rules inline.
They move to the app that owns products, `catalog/listing.py`:

- `narrow(qs, params) -> Listing`: category (its subtree), collection, tag, price range, attribute
  values (`attr_<slug>`), then `LISTING_FACETS` (the book app's genre, topic, author, format,
  length), then the sort (`newest`, `oldest`, `name`, `price_asc`, `price_desc`, plus each app's).
  `Listing` holds the queryset, the attribute facets, the app facets, the sorts, the chosen values
  and the tag's profile.
- The shop view calls it with `request.GET`; its search, the book publisher filter, pagination,
  chips, titles and the `facet_panel` JSON stay in the view. Its pages render as before (the
  existing listing tests are the guard).

## GraphQL

`productsConnection(first = 24, after, sort, filter, expandFacet)`:

- `filter: ProductListingFilter` — `search`, `category`, `collection`, `tag`, `featured`,
  `priceMin`, `priceMax`, `choices: [FacetChoiceInput!]` (`key`, `values`; a key is an attribute as
  `attr_<slug>` or an app's facet key as the facets list names it).
- Returns `ProductConnection`: `edges { cursor node }`, `nodes`, `pageInfo { hasNextPage
  hasPreviousPage startCursor endCursor }`, `totalCount`, `facets { key label lazy options { value
  label count selected } }`, `sorts { key label }`.
- Cursors are opaque offsets (base64 of `o:<n>`); an unreadable cursor starts at 0. `first` is
  clamped to 1–100. Offset, not keyset, because an app's sort (author) is not a unique key.
- A lazy facet (the book app's topic and author) carries only its chosen options; `expandFacet:
  "author"` returns that one in full, as the shop's panel does.
- Same scope as `products`: `shoppable()`, the request's channel, review annotations, prefetches.
- The flat `products` field stays as it is.

No new merchant action, so no agent tool: Linda's product tools already search the catalogue.

## Tests

- `catalog/tests/test_listing.py`: each filter, subtree, price, attributes, sorts, an app's facet
  through the hook.
- `api` or `catalog/tests/test_products_connection.py`: pages walk the whole catalogue with no
  repeat or gap; `totalCount`; filters; a book facet when the book app is on; the lazy facet expands;
  channel scope; a service is never listed; `first` clamped; bad cursor.
- Existing storefront listing tests pass unchanged.
- `docs/sdk-baseline.json` refreshed (additions only); `docs/HEADLESS.md` documents the query.
