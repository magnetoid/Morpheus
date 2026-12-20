# Morpheus completion roadmap — what is missing, in build order (Dec 2026)

## Context

The owner asked what the whole platform still lacks and for a detailed plan to build it. The plan
of record (`docs/plans/platform-gap-analysis-2026-11.md`) is a month old, so three read-only passes
checked every open gap against today's code (v0.216.0). They confirmed the gaps and found bugs the
old plan does not list. Owner's decisions for this roadmap (2026-12-15):

- cover **all** missing items, in order, one release each;
- **skip payment-provider work for now**: the regional card gateway (F4), checkout in the visitor's
  currency (markets R2) and editing a paid order (A10c) wait for the owner's word.

Outcome: 22 releases, v0.217.0 onward. The first six are specified to code level here; each later
one gets its own short plan file when it starts (the code will have moved by then).

## Rules every release follows

- One release in flight. Branch off `origin/main` in `/Users/magnetoid/coding/morph` (no worktrees).
- Tests first, watched failing. Then the code.
- Every new choice is a setting in the owning app (default = today's behaviour) with its reader, a
  hook where another app may decide, and a Linda tool (`AGENT_TOOLS` map; baseline only shrinks).
- The app's `help.md` and `CLAUDE.md` change in the same commit; `manage.py release`; PR.
- Merge only on the owner's yes, then Croatia by API and wait for all six stores.
- Migrations obey `core/migration_safety.py` (new NOT NULL columns need `db_default`).

## Bugs found while checking (fixed inside the release named)

| Bug | Where | Fixed in |
|---|---|---|
| Displayed price passes no `customer` to the price filter; charged price does | `catalog/graphql/types.py:161,416` vs `orders/services.py:337` | R5 |
| Linda's `subscriptions.pause/resume/cancel` change only the local row, never Stripe | `subscriptions/agent_tools.py:73-115` | R1 |
| Renewal and dunning emails say cancel and pause are at `/membership/`; they are not | `subscriptions/tasks.py:74` | R1 |
| B2B account lookup filters a field that does not exist, error swallowed, so no price-list price ever applies | `b2b/views_bulk_order.py:83` | R6 |
| B2B bulk order writes `CartItem` rows directly (no stock hold, no currency check) | `b2b/services_bulk_order.py:apply_to_cart` | R6 |
| A merchant's reply to a review is saved and never shown | `reviews/dashboard.py:87`, `storefront/views/catalog.py:838` | R7 |
| ACP manifest lists a Stripe payment token while payments are off; `enabled` setting has no reader | `agentic_checkout/well_known.py`, `app.py` | R2 |
| `IdempotencyMiddleware` exists, is in no middleware list | `api/idempotency.py` | R3 |
| A `core.APIKey` gets no scopes on `/graphql/`; the REST orders API-key branch is unreachable | `api/graphql_permissions.py:93`, `api/rest.py:109` | R3 |
| Roles page says "grant via the Django admin"; no admin registration exists | `rbac/dashboard.py:12` | R4 |
| Storefront MCP tools return drafts, vendor, per-warehouse stock and revenue | `agent_mcp/servers.py STOREFRONT_TOOLS` | R14 |

## The order

| # | Release | Row | Size |
|---|---|---|---|
| R1 | Subscription cancel and pause by the customer | F6 | S–M |
| R2 | Store facts for agents | D3 | M |
| R3 | API contract repair and webhook hardening | B1, B5 | M |
| R4 | Role grants and an enforce dry-run | E1 | M |
| R5 | One pricing order | A6 | M |
| R6 | B2B at checkout (no VAT ID in the first cut) | A9 | L |
| R7 | Catalogue 1, in two releases: duplicate, bulk edit, scheduled publish, review replies (v0.225.0); then customs fields and parcel sizes (F7, v0.226.0) | cat. | M |
| R8 | Catalogue 2: CSV with variants and images, option matrix (v0.227.0, `catalogue-2-2026-12.md`) | cat. | M |
| — | Quote requests app (owner's ask for hyper.aispona.com, v0.228.0), then the Hyper theme (v0.229.0, `hyper-theme-2026-12.md`) | new | M |
| R9 | Bundles | cat. | L |
| R10 | Browser tests of checkout in CI | tests | M |
| R11 | Paginated catalogue and facets over GraphQL | B2 | M |
| R12 | Customer identity and a cart token over GraphQL | B3 | M |
| R13 | OpenAPI and REST parity | B4 | S |
| R14 | Anonymous read-only storefront MCP | D1 | M |
| R15 | UCP cart transfer | D2 | M |
| R16 | Full-text search by default | E2 | M |
| R17 | Off-site backups | E5 | S–M |
| R18–R20 | Half-built apps: lookbook + quiz + drops; stylist + rails + 3D + motion; personalisation + wishlist screens | C5–C7 | M each |
| R21 | Linda tool batches (192 → 0), interleaved between the rows above, one app family per patch | P10 | many S |
| R22 | psycopg 3 (own release, deploy-critical) | E6 | S |
| held | Regional card gateway; visitor's currency at checkout; editing a paid order | F4, markets R2, A10c | owner's word |

## R1 — Subscription cancel and pause by the customer (v0.217.0)

- **New** `subscriptions/self_service.py`: `cancel(subscription, *, by, at_period_end)`,
  `pause(...)`, `resume(...)`. One path for the account page, staff and Linda. Each locks the row,
  calls the existing unused `billing/stripe_adapter.py` (`cancel_subscription` :272,
  `pause_subscription` :314, `resume_subscription` :320) when the row has a provider id, then
  writes the local state; a provider failure changes nothing and says so. Fires
  `SUBSCRIPTION_CANCELLED` / `_PAUSED` / `_RESUMED` after commit (add to `core/hooks.py`).
- **Settings** (subscriptions `app.py:171`): `customer_can_cancel` (off = today), `customer_can_pause`
  (off), `cancel_takes_effect` (`period_end` | `now`), `pause_max_days`.
- **Storefront**: routes in `urls_storefront.py` + views in `views_storefront.py`; POST only,
  `data-confirm`-style two-step in `membership.html`; an `account_summary` tile through the
  existing `ACCOUNT_SUMMARY_FIELDS` filter. Emails keep `_manage_url`, which is now true.
- **Linda**: `subscriptions/agent_tools.py` tools call `self_service` (cancel keeps `requires_approval`).
- **Tests** `subscriptions/tests/test_self_service.py`: adapter called with the right mode; provider
  failure leaves the row; settings off → 404; another customer's subscription → 404; entitlement
  (`membership.entitling_subscriptions`) ends at the right moment. Adapter is mocked; a live Stripe
  check is not run (owner: no payment testing now) and the PR says so.

## R2 — Store facts for agents (v0.218.0)

- **New** `core/store_facts.py`: `collect(request=None) -> list[Fact]` fires a new
  `STORE_FACTS` filter; a `Fact` is `{key, label, value, source_app}`. Core adds contact
  (`core/utils/site.py:85`), name and currency only.
- **Answers** (each owner, registered with `self.register_hook`): returns_portal (window, fees,
  from `seo_graph.py:157`), shipping (destinations + estimated days, `seo_graph.py:41,343`),
  payments (`services/routing.py:49 picker_gateways`), orders (guest checkout, cancel rule),
  tax (prices include tax or not). An unset source gives no fact (never a default).
- **Readers**: seo `crawler_files.py` adds a "Store policies" section to `llms.txt` and
  `agents.md` (through the existing `SEO_LLMS_SECTIONS` / `AGENT_READINESS_SECTIONS` hooks, answered
  by a new `seo/store_facts_sections.py`); `agent_mcp/well_known.py` UCP profile claims only what is
  live; openai_shopping's feed takes returns and countries from the facts, not its own settings
  (its settings stay as an override).
- **Fix**: ACP manifest advertises a payment handler only while `payments_enabled`; remove the
  unread `enabled` key (`test_settings_keys_have_readers`).
- **Feed re-push**: `openai_shopping` subscribes `PRODUCT_UPDATED` and queues one debounced push
  (cache key, 10 min), only when its endpoint and token are set.
- **Setting** (seo): `crawler_classes` — search, assistant fetch, training, each allow/deny —
  compiled into the existing per-bot `ai_crawler_policy`.
- **Linda**: `store.facts` (read, scope `system.read`).
- **Tests**: `core/tests/test_store_facts.py`, `seo/tests/test_llms_store_facts.py` (both
  directions: configured → published; unconfigured → absent), `agent_mcp/tests/test_ucp_profile.py`.

**Built in v0.218.0 (ruling, 2026-12-15):** the facts seam, the four owners' answers (tax left out: not a
priority), the llms.txt and agents.md section, `store.facts` and the ACP manifest fix. Moved to a later
patch, **R2b**: the feed re-push on product change, the crawler-class setting, openai_shopping reading
returns and countries from the facts, and UCP profile hygiene. They are independent and each changes
what is sent to an outside service. The ACP `enabled` key stays: the readers test accepts it.

## R3 — API contract repair and webhook hardening (v0.219.0)

- **SDL in CI**: new `manage.py dump_graphql_schema` (uses `api/schema.py:get_schema()` +
  Strawberry's printer) writes `api/schema.graphql`, committed. `scripts/check_api_stability.py`
  gains an `sdl` section in `snapshot()`: a removed type, field or argument fails; `--save` adds.
- **Doc**: `docs/API_STABILITY.md` and `docs/HEADLESS.md` name the real operations
  (`addToCart`, `updateCartItem`, `removeCartItem`, `completeOrder`) and routes (`/graphql/`,
  `/healthz`, `/readyz`). No alias is added for names that never existed.
- **Idempotency**: add `api.idempotency.IdempotencyMiddleware` to `MIDDLEWARE`, scoped to
  `/graphql/` and `/v1/` POSTs carrying `Idempotency-Key`; test with `enforce_csrf_checks=True`.
- **API keys**: `has_scope` reads a `core.APIKey` on `/graphql/` (set `_morpheus_api_key` in
  `graphql_view.dispatch`); `OrderViewSet` gets a permission class that admits a key with
  `read:orders`.
- **Webhooks** (`webhooks_ui/services.py:31`, `tasks.py:16`, `core/tasks.py:27`): signature base
  becomes `"<timestamp>.<body>"` with header `X-Morpheus-Timestamp`; the old body-only signature
  stays in `X-Morpheus-Signature-V0` for one release (documented in `docs/MIGRATING.md`). Retry
  schedule 1 m, 5 m, 30 m, 2 h, 6 h, 12 h, 24 h, then DLQ (a setting `retry_schedule` keeps the
  list). Endpoint save validates event names against `MorpheusEvents` (unknown name → form error;
  existing rows untouched). Bulk replay of a DLQ filter.
- **Tests**: `api/tests_sdl_baseline.py`, `api/tests_idempotency.py`,
  `webhooks_ui/tests/test_signature_timestamp.py`, `test_retry_schedule.py`, `test_event_names.py`.

**Built in v0.219.0 (rulings, 2026-12-15).** (1) The timestamped signature is a header of its own:
`X-Morpheus-Signature` is listed as stable, and changing what it covers would break every receiver.
(2) The schema lives in `docs/sdk-baseline.json` with the other surfaces, not in a second committed file;
`dump_graphql_schema` prints it. (3) Retries are sent by a beat sweep, not by long countdowns.

## R4 — Role grants and an enforce dry-run (v0.220.0)

- **Grant screen** in `rbac/dashboard.py` (DashboardPage stays under Settings → Team & security):
  staff list with their roles; grant and revoke forms through existing `rbac/services.py`
  `grant` / `revoke` (already audited); custom role editor (capability checklist from the
  vocabulary `CapabilityVocabularyTests` scans). Gated on a new `team.manage` capability added to
  `_DEFAULT_TEMPLATES['admin']` in the same change.
- **Dry-run report**: new `rbac/report.py:would_deny(days=7)` groups `AuditEvent`
  (`authz.would_deny`) by user and capability; page shows who loses what if enforcement goes on,
  and refuses the switch to `enforce` while any active staff member has no role (override tick).
- **Noise fix**: one `would_deny` row per user+capability per day (cache key), not per request.
- **Linda**: `rbac.list_roles` stays; grant/revoke stay out of Linda (`NOT_LINDAS`) — mapped as
  `none: who signs in and what they may do is the merchant's`.
- **Tests**: new `rbac/tests/` (≥ 20: grant, revoke, channel binding, report grouping, the enforce
  guard, permission boundary tests per view). Shrink `plugin_standard_baseline.json`.

## R5 — One pricing order (v0.221.0)

- `core/pricing.py:apply_price_filter(price, *, product, customer, variant=None, quantity=1,
  request=None, currency=None)`; old call shape keeps working. Documented order by handler
  priority: market price (10) → price list (20) → merchant rules (ai_assistant dynamic, 50).
- **Subscribers**: markets (`markets/pricing.py:57 market_price`, only when the request's market
  uses the store currency — foreign-currency checkout is held) and b2b (new
  `b2b/pricing.py:price_for(account, product, variant, quantity)` reading `PriceListItem`).
- **Display = charge**: `catalog/graphql/types.py:161,416` pass `customer`, `variant` and
  `request` from `info.context`; `orders/services.py:337` passes `quantity`. Pages that vary by
  customer answer `Cache-Control: private` through `core.storefront_cache.keep_private`.
- **Minor units**: a `core.pricing.quantize(money)` used by both ends.
- **Tests**: extend `core/tests/test_price_filter.py` (kwargs, order, fail-soft),
  `catalog/tests/test_display_equals_charge.py` (a signed-in B2B buyer sees and pays one price).

## R6 — B2B at checkout (v0.222.0)

- Fix `_resolve_account_for` (Account ↔ customers M2M, `crm/models.py:127`); bulk order goes
  through `CartService.add_item` (stock, currency, price filter).
- **Quotes**: dashboard list + editor (b2b tab under Products → Price lists becomes a B2B group:
  Price lists, Quotes); `send_quote` emails a token link (`core.emails` template);
  storefront `/quotes/<token>/` shows it, POST accepts; `accept_quote` builds a draft and calls
  `draft_orders/services.py:37 convert_to_order`, sets `Quote.converted_order`, then
  `payments/pay_link.py:58 send` unless the account has net terms.
- **Net terms**: a payments gateway `net_terms` (offline, in `OFFLINE_GATEWAYS`), offered through
  the `CHECKOUT_GATEWAYS` filter only to a buyer whose account has an active
  `NetTermsAgreement` within its credit limit; b2b answers `PAYMENT_LINK_DEADLINE` with the due date.
- **Settings**: `quotes_enabled`, `quote_valid_days`, `net_terms_enabled` (all off).
- **Linda**: `b2b.create_quote`, `b2b.send_quote` (approval), `b2b.set_price`.
- **Tests**: `b2b/tests/` to ≥ 25 (quote → order totals, expiry, limit exceeded, another buyer's token).

## R7–R22 — scope of each (detailed plan written when it starts)

- **R7 Catalogue 1.** `catalog/duplicate.py:duplicate_product` (new random image names, draft
  status) + view + `catalog.duplicate_product`; bulk price %, tag and category in
  `products.py:913 products_bulk`; `Product.publish_at` (nullable) + beat task copying
  `inventory.apply_price_schedules`; review reply shown in `_published_reviews` + `reviews.reply`
  tool; `hs_code`, `country_of_origin`, dimensions on Product/Variant (nullable, F7).
- **R8 Catalogue 2.** `importers/adapters/csv_products.py`: variant rows keyed by handle, image
  URLs through `core.net.outbound_request`, export symmetric; option-matrix screen that creates
  variants from axes (`catalog.variants.variant_axes`).
- **R9 Bundles.** `catalog.BundleComponent`; cart and order expand to component stock through
  `ORDER_RESERVE_STOCK`; price = own price; `shoppable()` and feeds list the bundle.
- **R10 Browser tests.** Playwright job in `ci.yml` against a seeded `runserver` (sqlite + Redis):
  browse → cart → checkout with cash on delivery under each theme; payment-page CSP asserted.
- **R11 GraphQL catalogue.** `productsConnection(first, after, sort, filter)` + `facets`, built on
  the `LISTING_FACETS` seam with a QueryDict; flat `products` stays.
- **R12 Identity.** `customerRequestCode` / `customerVerifyCode` on `core/auth/services.py`
  (`AUTH_SECOND_FACTOR` fired before `login()`), `me`, `myOrders`, addresses; signed `cartToken`
  beside the session cart (`_ownership.may_access_cart`).
- **R13 OpenAPI.** `drf-spectacular` (+ lock regenerated), `/api/schema/`, cursor pagination on `/v1/`.
- **R14 Storefront MCP.** New shopper-safe tool set (`shoppable()` only, no vendor/stock/revenue),
  anonymous `tools/call` on `/mcp/storefront/v1/` and `/mcp/cart/v1/`, per-IP and per-verified-agent
  limits, setting `public_storefront_mcp` (off).
- **R15 UCP cart transfer.** Agent builds a cart, store returns a checkout URL with the signed
  cart token (R12); profile claims `cart` only.
- **R16 Search.** Stored `SearchVector` + GIN + `unaccent` (migration with `CreateExtension`,
  Postgres only; sqlite keeps `icontains`), one dispatcher for storefront, quick search and GraphQL;
  Typesense code removed or wired (decided there). Postgres CI job runs the search tests.
- **R17 Backups.** `morph_backup --upload` to `STORAGES['backups']` (boto3 is already locked),
  encrypted with the bucket's SSE; nightly; health check "last off-site copy < 36 h"; settings are
  the merchant's (`x-agent-writable: false`).
- **R18–R20 Half-built apps.** Each app gets the editor and the surface its `help.md` says is
  missing, or (owner's call per app at that time) leaves by the two-release recipe.
- **R21 Linda batches.** Baseline order: products editor (17), seo (14), affiliates (8),
  book_product (7), then the rest; each patch maps views to tools that do the same thing.
- **R22 psycopg 3.** Own release; lock regenerated; Postgres rehearsal before merge.

## Verification (every release)

- New tests fail first, then pass; then the full serial suite with CI's app list
  (`MORPHEUS_EXTRA_APPS=…booking_marketplace,dsers,zendrop,cjdropshipping,aliexpress`,
  `DATABASE_URL='sqlite:///:memory:'`), run in the background.
- `ruff check`, `ruff format --check`, `manage.py check`, `makemigrations --check --dry-run`, the
  four ratchet scripts, `release --check`; templates compiled with `get_template()`; Tailwind
  rebuilt when a class is added.
- Migration releases: rehearsal on Postgres 16 (recipe in the memory notes).
- Dashboard and storefront changes looked at in the local preview (`dash-local`).
- After the owner's yes: merge, Croatia by API, all six stores on the commit (`/readyz`), then one
  read-only check of the new surface per store.

## First step on approval

Commit this roadmap as `docs/plans/completion-roadmap-2026-12.md` (docs only), mark the superseded
rows in `platform-gap-analysis-2026-11.md`, and start R1 on branch `feat/subscription-self-service`.
