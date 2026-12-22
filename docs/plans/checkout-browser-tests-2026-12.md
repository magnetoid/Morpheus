# R10 — Browser tests of checkout in CI (v0.232.1)

Roadmap row R10 (`completion-roadmap-2026-12.md`). The suite renders checkout pages with Django's
test client, which runs no script, applies no Content-Security-Policy and submits no real form. A
theme whose checkout script throws, a script the payment-page CSP blocks, or a form whose fields
the view does not read passes every test today and fails a real shopper.

## What it does

- `plugins/installed/storefront/tests/test_browser_checkout.py`: a `StaticLiveServerTestCase`
  driving Chromium through Python Playwright. Under each goods theme (dot_books,
  supernatural_shop, dawnchild, hyper, irving_survival) it opens a product page, adds the product
  with the page's own button, opens the cart, goes to checkout from the cart's own link, fills the
  address by field name, picks cash on delivery, places the order and lands on the confirmation.
- Every page on the way records page errors and `securitypolicyviolation` events; any of either
  fails the test (the cart and checkout steps carry the enforced payment-page CSP).
- The order exists afterwards, paid by `cod`, with the line and the delivery price.
- Data is made in the test (one product, a flat rate for the country, cash on delivery on).

## Running it

- Skipped unless `MORPHEUS_BROWSER_TESTS=1`. With it set and Playwright missing, the test fails
  rather than skips.
- Locally: `uv pip install playwright`, then `MORPHEUS_BROWSER_TESTS=1 PLAYWRIGHT_CHANNEL=chrome`
  (uses the installed Chrome) or `playwright install chromium`, with a file or Postgres database: an in-memory sqlite one is not shared with the thread Playwright runs in.
- CI job `browser-checkout`: installs the lock plus pinned `playwright`, `playwright install
  --with-deps chromium`, runs the module, fails on a skip (like `janus-conformance`).

## Not in this release

- The travel themes (their goods shop is the booking app's, opt-in).
- Stripe's card form (no live payment calls; owner, 2026-12).
