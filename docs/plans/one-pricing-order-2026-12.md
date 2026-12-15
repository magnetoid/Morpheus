# R5: one pricing order (v0.222.0)

Row A6 of `platform-gap-analysis-2026-11.md`, release R5 of `completion-roadmap-2026-12.md`.

**Goal.** A signed-in customer sees the price they will be charged, on every page, and a company's
price list can set that price.

## What is wrong today

- The cart passes the customer to `PRODUCT_CALCULATE_PRICE`; the product page, home, quick search and
  GraphQL do not. A rule that looks at the customer is charged and never shown.
- Some cards print `product.display_price` or `product.price` raw and skip the filter: the travel
  themes' product card, vendor page and wishlist; the recently viewed, dynamics, live-commerce and
  bookstore cards.
- A variable product's "From" price filters only the cheapest edition. A rule for one edition can
  make another one the cheapest.
- A cart filled before signing in keeps the public prices after it.
- No page links a price list to a company, so `PriceList` never changed a price.
- The bulk reorder looks its account up by a field that does not exist, and takes prices its own way.

## Decisions

1. **One function for shoppers:** `catalog/shopper_price.py:shopper_price(product, *, variant=None,
   customer=None)`. Every page and GraphQL ask it. The cart keeps `_resolve_unit_price` (it also knows
   per-currency prices) and passes the same `variant` and `customer` to the same filter.
2. **`apply_price_filter` gains `variant`, nothing else.** The roadmap also named `quantity`, `request`
   and `currency`. Nothing would read them: a list has no quantity breaks, and checkout in the
   visitor's currency is held.
3. **Order by priority:** merchant rules (ai_assistant, 50), then the company's price list (b2b, 90).
   The roadmap had the list first. An agreed price has to be the last word, or the hourly stock rule
   would add 15 % to it.
4. **No markets handler.** `market_price` already answers the store price for a market in the store
   currency, so a handler would do nothing until markets R2, which is held.
5. **One b2b setting, `price_lists`:** `off` (default, as today), `lowest` (the list price when it is
   lower) or `agreed` (the list price whatever the shop asks).
6. **Within lists:** an edition's own row beats the product's row; between several lists the lowest
   wins. The default list serves a company that has none of its own. A row priced 0, or in another
   currency, is ignored. A copy given away stays free.
7. **Signing in:** a cart line that still has the public price takes the customer's. Any other price
   is left alone.
8. **Feeds, sitemaps and the site audit** pass no customer and keep the public price.

## Tasks (each: failing test, code, passing test)

1. `core/pricing.py`: `variant` keyword. `catalog/shopper_price.py`. Test `catalog/tests/test_shopper_price.py`.
2. GraphQL `price` (product, variant, agent metadata), home, quick search, `{% storefront_price %}`,
   and the cards named above. Test `storefront/tests/test_customer_price_shown.py`.
3. `orders/services.py`: `variant` to the filter; `reprice_for_customer` on sign-in.
   Test `orders/tests/test_customer_price_cart.py`.
4. `b2b/pricing.py` with the handler and the setting; bulk reorder uses the same price.
   Test `b2b/tests/test_price_lists.py`.
5. Price-list page: link companies, pick an edition, store currency, refuse 0, replace a row instead of
   adding a second. Linda: `b2b.price_lists` (read), `b2b.set_price`, `b2b.link_price_list`.
   Test `b2b/tests/test_price_list_page.py`.
6. `b2b/help.md`, CLAUDE.md, release notes, v0.222.0.

## Not in this release

Quotes and net terms at checkout, and the bulk reorder's stock hold (R6). Sorting and filtering a
listing by price still use the shop price.
