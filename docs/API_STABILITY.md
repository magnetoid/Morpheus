# API stability contract

> *"You can't build a third-party app on us if we don't tell you what won't move."*

This document is the stability commitment we make for surfaces that integrators build against. Read it before assuming a method, field, or URL is safe to depend on.

## Surfaces and their status

| Surface | Status | What that means |
|---|---|---|
| **GraphQL `Query.cartTotals`** | **STABLE** | Field set, input types, error shape: frozen. Additions only; removals require a deprecation cycle. |
| **GraphQL `Query.product*`, `Query.products`, `Query.category*`, `Query.collection*`** | **STABLE** | Catalog read surface that the storefront depends on. |
| **GraphQL `Mutation.completeOrder`, `addToCart`, `updateCartItem`, `removeCartItem`** | **STABLE** | Checkout state machine. The state names + transitions are frozen. |
| **`/graphql/` and `/graphql/agent/`** | **STABLE** | Endpoint URL + auth header + content-type. |
| **REST `/v1/products/`, `/v1/categories/`, `/v1/orders/`** | **STABLE**, gated in CI (since v0.235.0) | Paths, query parameters and answer fields, as `/api/schema/` describes them. `scripts/check_api_stability.py` fails on one that goes, and on a new required parameter. |
| **`/healthz`, `/readyz`** | **STABLE** | For load balancers and uptime monitors. |
| **MCP server at `/mcp/v1/`** | **STABLE** | JSON-RPC 2.0 shape, bearer auth, tool/resource registry. Tool *names* are stable; tool descriptions can be edited. |
| **Janus for external agents: MCP `janus.ask` / `janus.reply`, GraphQL `askJanus` / `janusTurn`, scope `janus.chat`** | **STABLE** (since v0.96.0) | Names, arguments and the answer fields (`turn`, `conversation`, `status`, `reply`, `error`, `toolCalls`) are frozen; new statuses or fields may be added. Limits (wait time, rate, concurrency) may change. See [`MCP_SERVER.md`](MCP_SERVER.md#external-agents-talk-to-janus-janusask-askjanus). |
| **Webhook payloads (`order.paid`, `order.cancelled`, …)** | **STABLE** | Event types, top-level keys, HMAC-SHA256 signing (`X-Morpheus-Signature` over the body; since v0.219.0 also `X-Morpheus-Signature-Timestamped` over `<X-Morpheus-Timestamp>.<body>`). |
| **`Idempotency-Key` on `/graphql/` and `/v1/` writes** | **STABLE** (since v0.219.0) | The header, the 24-hour window, 409 while the first runs, 422 for a different request, `Idempotency-Replayed`. |
| **`core.hooks.MorpheusEvents.*` constants** | **STABLE** | Plugin hooks the platform fires. Removing one is a breaking change. |
| **Plugin manifest fields (`name`, `version`, `requires`, `min_morpheus`, `max_morpheus`, `on_upgrade`, `contribute_*`)** | **STABLE** | The plugin contract. |
| **Python SDK doors (`morpheus`, `morpheus.app` and its submodules, `morpheus.core`, `morpheus.theme`), agent tool names, `MorpheusEvents` values, contribution fields, the app base class** | **STABLE**, gated in CI | `scripts/check_api_stability.py` compares each with `docs/sdk-baseline.json` (all five surfaces since v0.179.0) and fails on a removal; additions pass. |
| **`/llms.txt`, `/llms-full.txt`, `/md/products/<slug>`** | **STABLE** | AI-crawler discovery surface. Schema additions only. |
| **Internal Python imports (`plugins.installed.<x>.services.*`)** | **NOT STABLE** | Subject to refactor. Cross-plugin imports should go through `core.hooks` or `core.agents` instead. |
| **`agent_metadata` schema on Product/Category/etc.** | **NOT STABLE** | Free-form `JSONField` today. Will gain a schema once the surface is exercised by enough integrators. |
| **`/dashboard/*` URL paths** | **NOT STABLE** | Admin UI URLs can move (e.g. `/dashboard/start/` → `/dashboard/apps/store_bootstrap/start/` in v0.49). Build dashboard customisations on the plugin contribution APIs, not URL scraping. |

CI compares the whole GraphQL schema with `docs/sdk-baseline.json` (`scripts/check_api_stability.py`): a field,
argument or type that goes, or changes type, fails the build, and so does a new argument old calls do not send.
The v0.219.0 edit of this table corrected names and addresses that had never existed; no surface moved.

## Versioning policy

- Major version bumps signal breaking changes to **STABLE** surfaces.
- Minor versions add capabilities; never remove.
- Patches are backwards-compatible bug fixes only.
- Deprecation cycle: an entire minor version with both the old + new surface live, the old one returning `Deprecation` header + a `deprecated: true` field in GraphQL responses.

## Breaking-change announcement

Anything that breaks a **STABLE** surface ships with:

1. A `CHANGELOG.md` entry tagged `[BREAKING]`.
2. A migration script (`manage.py migrate_<name>` or equivalent) when DB data moves.
3. A grep-template integrators can run on their codebase to find references.
4. The previous minor version stays on a security-only branch for at least 90 days after the major bump.

## Breaking changes shipped

| Version | Surface | What broke | Migration |
|---|---|---|---|
| **v0.226.1** | GraphQL `completeOrder`; ACP sessions | An order that ships needs a `shippingRateId` the store prices for the address, where the store has rates (error code `DELIVERY_CHOICE`). ACP sessions list `fulfillment_options` and their totals include delivery. | [`MIGRATING.md`](MIGRATING.md#v02261--an-api-order-that-ships-names-its-delivery-choice) |
| **v0.202.0** | Brand images | `StoreSettings.logo` / `favicon` are `FileField`s (no `.width` / `.height`; may be SVG); a theme writes its icons with `{% brand_icons %}` and the PWA block no longer writes `rel="icon"`. | [`MIGRATING.md`](MIGRATING.md#v02020--the-stores-logo-symbol-and-icons-come-from-its-settings) |
| **v0.201.0** | Stock references of an edited order | An order whose lines were edited holds its stock under `<number>#e<n>` in `StockMovement.reference`, not its bare number (nothing else changes; `ORDER_EDIT_BLOCKERS` and `ORDER_EDITED` are new). | [`MIGRATING.md`](MIGRATING.md#v02010--an-orders-lines-can-be-edited) |
| **v0.200.0** | MCP tools for tokens; self-update; proposals; async hooks | An API token is no longer offered `run_python`; `apply_platform_update` / `apply_component_update` answer `backup_failed` when the backup taken first fails (`allow_without_backup`) and `busy` during another apply; `OpsProposal.approve()` needs the change's capability while roles are enforced; `i18n.translate_product` refuses a language the page is never shown in; a `mode='async'` hook handler now runs, with JSON arguments. | [`MIGRATING.md`](MIGRATING.md#v02000--tokens-lose-run_python-and-an-update-needs-its-backup) |
| **v0.199.0** | Agent events — tool names; the Worker's tools | `TOOL_CALLING` / `TOOL_CALLED` / `TOOL_FAILED` / `STEP_REJECTED` / `STEP_APPROVAL_REQUIRED` always carry the tool's registered (dotted) name, never the provider-safe `__` spelling; the Worker is no longer offered `fs.*`, `logs.search` or `system.disk_usage` / `git_log` / `server_info`. | [`MIGRATING.md`](MIGRATING.md#v01990--a-tool-has-one-name-in-events-and-the-worker-has-no-server-tools) |
| **v0.197.0** | MCP tools — consent and `delegate.*`; ops — `morph_backup` | A proposed write is approved only by the merchant's first message after it, and an amended yes is not an approval; the four `delegate.*` tools are no longer offered to an API token; an external agent's Janus turn has no memory tool; `morph_backup` refuses a folder inside `MEDIA_ROOT` or `STATIC_ROOT`. | [`MIGRATING.md`](MIGRATING.md#v01970--consent-answers-one-proposal-tokens-cannot-start-the-worker) |
| **v0.182.0** | GraphQL `markOrderFulfilled` / `markOrderShipped`, MCP `orders.mark_fulfilled` / `orders.mark_shipped` | They record a parcel holding every unit still to send, as the fulfil form does; an order with nothing that ships (downloads only) is refused. | [`MIGRATING.md`](MIGRATING.md#v01820--marking-an-order-fulfilled-or-shipped-records-its-parcel) |
| **v0.179.0** | App authoring — `requires`, the manifest, `morpheus.__version__` | An app whose `requires` names an app that is missing or not running is no longer started (it was, with an ERROR in the log); an app outside its new `min_morpheus` / `max_morpheus` range is not started; `morpheus.__version__` is the running release instead of `'0.1.0'`. | [`MIGRATING.md`](MIGRATING.md#v01790--an-app-that-cannot-run-is-not-started) |
| **v0.173.0** | MCP tools — `settings.set`; app authoring — settings schemas | `settings.set` refuses a value that does not fit its declared setting, a secret, and a setting marked `x-agent-writable: false`; `set_config` logs a warning for a value that does not fit. | [`MIGRATING.md`](MIGRATING.md#v01730--one-reading-of-a-settings-schema) |
| **v0.172.0** | MCP tools — `plugins.toggle` / `plugins.enable` / `plugins.disable`; app authoring — `ready()` / `on_disable()` | The switch tools refuse an app another app that is on needs, an app whose requirements are off, a conflict and a system app; a switch applies in every worker, so `ready()` can run at request time and `on_disable()` runs only where the switch was flipped. | [`MIGRATING.md`](MIGRATING.md#v01720--an-app-switch-reaches-every-process) |
| **v0.165.0** | MCP tools — markets | `markets.list` declares the new scope `markets.read` (was `system.read`), so a token without it no longer sees the tool; a market publishes no `?market=` hreflang alternate. | [`MIGRATING.md`](MIGRATING.md#v01650--marketslist-reads-with-marketsread) |
| **v0.164.0** | Theme authoring — the legacy `{% seo_* %}` head tags | The 24 per-tag head helpers deprecated in v0.46.0 (`{% seo_meta %}`, `{% seo_*_jsonld %}`, `{% seo_*_og %}`, `{% seo_verification_metas %}`, `{% seo_llms_link %}`, `{% seo_hreflang %}`, `{% seo_pagination_links %}`, `{% seo_preconnect %}`, `{% seo_product_md_link %}`) are deleted: a template that calls one no longer compiles. The graph drops `speakable`. A theme must declare `head_contract = 1`. | [`MIGRATING.md`](MIGRATING.md#v01640--the-legacy-seo-head-tags-are-gone) |
| **v0.152.0** | GraphQL `setStock` / `adjustStock`, MCP `inventory.set_stock` | A product with several variants named by `productSlug` is refused (its first variant was written); no warehouse means the default one, not the lowest id. agent_core no longer ships `inventory.set_stock`; the inventory app does, under the same name and arguments. | [`MIGRATING.md`](MIGRATING.md#v01520--stock-writes-name-one-variant-and-agent_core-has-no-stock-tool) |
| **v0.137.0** | Theme and app authoring — scripts on payment pages | The cart, checkout, saved-card and membership card pages enforce a nonce-based CSP: a `<script>` without `nonce="{{ csp_nonce }}"` and an inline `on…=` handler no longer run there. | [`MIGRATING.md`](MIGRATING.md#v01370--scripts-on-the-payment-pages-carry-the-pages-nonce) |
| **v0.136.0** | App authoring — dashboard styling | The dashboard links a Tailwind stylesheet built from this repository's sources instead of the Play CDN, and its CSP drops `'unsafe-eval'` and `cdn.tailwindcss.com`. An out-of-tree app's dashboard pages get only the utilities the stylesheet already has. | [`MIGRATING.md`](MIGRATING.md#v01360--the-dashboards-tailwind-is-a-built-stylesheet) |
| **v0.125.0** | Theme authoring — `listing_facets` | A facet may be `lazy`: its options are the chosen ones only (`count` None) and the full list comes from `options_url` (`?facet_panel=<key>`, JSON) when its panel opens. | [`MIGRATING.md`](MIGRATING.md#v01250--a-theme-renders-lazy-filter-panels) |
| **v0.124.0** | MCP tools — loyalty, reviews, subscriptions, shop memory | `loyalty.adjust_points`, `reviews.delete` and `subscriptions.cancel` are protected (a token needs the merchant's tick); `memory.remember` and `memory.forget` are no longer offered to a token. | [`MIGRATING.md`](MIGRATING.md#v01240--three-more-protected-tools-the-shop-memory-is-lindas-own) |
| **v0.122.0** | GraphQL — functions, environments | Removed the `functions`, `currentEnvironment`, `environments` and `deployments` queries and the `testRunFunction` mutation, with the two apps behind them | None: neither app held a row on any of our stores; see `docs/MIGRATING.md` |
| **v0.113.0** | Merchant webhooks | One POST per event after commit (was two, one possibly before commit); the body is the bare payload (the `{"event","data"}` envelope is gone); redirects are not followed and private hosts are refused. | [`MIGRATING.md`](MIGRATING.md#v01130--one-webhook-per-event-in-one-shape) |
| **v0.80.0** | Theme authoring — sign-in frame, head contract, sitemap sources | `account/base.html` extends the theme; its children fill `auth_form` (was `content`) and `head_title` is not rendered. Contract themes fail the head-contract test on a `{% block %}` no base renders (all `{% block title %}` overrides removed), on raw JSON-LD / hreflang, and on a hardcoded `<html lang="en">`. The storefront's index and policy pages left seo's native `iter_sitemap_entries()` for the storefront's `SITEMAP_URLS` contribution, and empty listings are no longer in any sitemap. | [`MIGRATING.md`](MIGRATING.md#v0800--pages-answer-for-what-is-on-them) |
| **v0.77.0** | GraphQL — observability | Removed `metricSeries` and `supportedMetrics`, with the `MerchantMetric` table and the hourly/daily `rollup_metrics` beat jobs behind them; the `read:metrics` scope no longer gates anything. | [`MIGRATING.md`](MIGRATING.md#v0770--the-metrics-rollup-is-retired) |
| **v0.65.0** | Assistant HTTP + Python surface | Removed `/api/agent-tools/{openai,anthropic}.json`, `/api/mcp/tools/{list,call}`, `/dashboard/assistant/invoke/`, the self-coding dashboard and code-proposal actions, `core.assistant.run_assistant`, `Assistant(provider=…, tools=…)`, the `code.*` drafting tools, `run_assistant_evals`, `selfdev_approve`, and the `LINDA_ENGINE` / `LINDA_MCP_TOKEN` settings. Linda runs only on Janus. | [`MIGRATING.md`](MIGRATING.md#v0650--janus-is-lindas-only-engine) |
| **v0.50.0** | Storefront listings — pagination and canonicals | An out-of-range or non-numeric `?page=` now returns **404** instead of rendering page 1, and `?page=1` is **301**'d to the clean URL. The canonical trusts `?page=` only when the view exposes a real paginator as `page_obj`, so a paginated listing that does not put `page_obj` in its template context will canonicalise every page onto page 1. Query-parameter policy moved from `SiteSeoSettings.noindex_query_params` (still read as a fallback) to `IndexRule` rows, and a no-indexed parameter page is now canonical to **itself** rather than to the bare path. `/cart/`, `/checkout/` and `/auth/` in robots.txt are contributed by `storefront` via `SEO_ROBOTS_RULES` (`value` is a `core.robots.RobotsDocument`). | [`MIGRATING.md`](MIGRATING.md#v0500--index-rules-and-pagination-that-tells-the-truth) |
| **v0.48.0** | Storefront Product JSON-LD | `offers.shippingDetails` and `offers.hasMerchantReturnPolicy` are no longer synthesised by the seo app; they are contributed by `shipping` and `returns_portal` and are ABSENT when unconfigured (they were previously always present, with invented values including free shipping on everything). `offers.availability` now reflects real stock. `plugins.feed_mapping.availability_to_schema` consults `inventory`. | [`MIGRATING.md`](MIGRATING.md#v0480--product-markup-states-only-what-is-true) |\n| **v0.47.0** | App authoring — per-entity SEO storage | `catalog.Product`'s native SEO columns (`meta_title`, `meta_description`, `focus_keyword`, `canonical_url`, `og_*`, `twitter_*`, `noindex`/`nofollow`) and `Category`/`Collection.meta_*` are deprecated in favour of `SeoMeta`; they are still READ as a fallback but the dashboard no longer writes them. The `seo.ai_answer` metafield moved to `SeoMeta.ai_answer` (still read as a fallback). `SeoPage` moved to `core.seo_page`. `Redirect.from_path` is unique per `match_type` rather than globally, and a redirect target must be site-relative. | [`MIGRATING.md`](MIGRATING.md#v0470--per-entity-seo-has-one-owner-and-one-editor) |
| **v0.46.0** | Theme authoring — the `<head>` contract | The per-tag SEO helpers (`{% seo_meta %}`, `{% seo_*_jsonld %}`, `{% seo_*_og %}`, `{% seo_verification_metas %}`, `{% seo_llms_link %}`, `{% seo_hreflang %}`, `{% seo_pagination_links %}`, `{% seo_preconnect %}`) are deprecated in favour of one core tag, `{% storefront_head %}`. They still work, and go silent on a page that used the new tag. Discovery files (robots.txt, sitemaps, llms.txt, feeds) are no longer language-prefixed. | [`MIGRATING.md`](MIGRATING.md#v0460--the-head-is-rendered-by-one-core-tag) |
| **v0.42.0** | App (plugin) authoring — the manifest **filename** and the **import path**, not the manifest *fields* | `plugin.py` → `app.py`; `morpheus.plugin` → `morpheus.app`; `plugin_registry`/`PluginRegistry` → `app_registry`/`AppRegistry`; `MORPHEUS_DEFAULT_PLUGINS` / `MORPHEUS_EXTRA_PLUGINS` / `MORPHEUS_PLUGINS_DIR` → `…_APPS` / `MORPHEUS_APPS_DIR` | [`MIGRATING.md`](MIGRATING.md#v0420--apps-not-plugins) — grep template included |

Notes on v0.42.0, because the row above is narrower than it looks:

- The **manifest fields** (`name`, `version`, `requires`, `contribute_*`) are unchanged and remain STABLE. Only the file it lives in and the module you import from moved.
- **No STABLE runtime surface changed**: GraphQL, REST, MCP, webhooks and `MorpheusEvents.*` are all untouched.
- The `MORPHEUS_EXTRA_PLUGINS` **environment variable** still works. It lives in the deployment environment rather than the repo, so it gets a permanent fallback instead of a rename.
- Under 0.x, a break like this ships as a MINOR bump. The "major version signals breaking changes" rule above starts applying at 1.0.0.

**Not yet stable, and known to be so:** app and theme *update channels*. There is
no per-component update source; the platform updater is whole-platform and
git-based, and it is inert on container deployments. Do not build against it
yet — see [`UPDATING.md`](UPDATING.md).

## What's NOT covered

- Themes — they're freeform templates; we don't promise template tags or CSS class names won't change.
- Storefront URLs (`/products/<slug>/`, `/journal/<slug>/`) — themable, merchant-controlled.
- Internal plugin services. If you import `from plugins.installed.orders.services import OrderService`, you're on your own.

## Where to file API concerns

Open an issue tagged `api-stability` with a concrete usage example and the version you're integrating against. Stability is a contract we owe integrators — call us on it.
