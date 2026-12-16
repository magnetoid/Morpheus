# Migrating between Morpheus versions

One section per release that breaks something an integrator depends on, newest
first. If a version isn't listed, it shipped no breaking change to a surface in
[`docs/API_STABILITY.md`](API_STABILITY.md).

---

## v0.226.1 — an API order that ships names its delivery choice

For a headless checkout or an agent that places orders. A store with no shipping rates is unchanged,
and so is an order of downloads only.

- **`completeOrder` needs `shippingRateId`** when the cart ships and the store has rates for the
  address. Ask `shippingRates(cartId, address)`, show the choices, and send the chosen `rateId`.
  Without one the answer is the error code `DELIVERY_CHOICE`, no order is placed and the cart is kept.
- **Send the country as a two-letter code.** Common names ('United Kingdom', 'Germany') are read as
  their code; one nobody can read is refused with the same error where the store has rates.
- **An ACP session lists `fulfillment_options`** once it has an address, and its totals include the
  first one. Choose another with `selected_fulfillment_options` (one option for the whole order). A
  session whose address no rate can price is `not_ready_for_payment`.
- **`CHECKOUT_SHIPPING_RATES` may carry `for_order=True`**; a handler that takes `**kwargs` needs
  nothing.

## v0.202.0 — the store's logo, symbol and icons come from its settings

For a theme outside this repository. Nothing breaks if you do nothing; a store's uploaded logo
simply does not show in your theme until you read it.

- **Write the page's icons with `{% brand_icons %}`** (core's `morph` library) and remove your own
  `<link rel="icon">` and `apple-touch-icon` lines. Pass `fallback="<static path>"` to keep your
  theme's own icon until the store has one. Two icon links compete in the browser.
- **Read `STORE_LOGO_URL` and `STORE_SYMBOL_URL`** from the context where you draw the store's name
  or a mark (`docs/THEME_DEVELOPMENT.md`, "Show the store's logo, symbol and icons").
  `STORE_FAVICON_URL` is now the tab icon as resolved (the upload, else the symbol).
- **`StoreSettings.logo` and `favicon` are `FileField`s**, not `ImageField`s: there is no `.width` or
  `.height` on them, and either may be an SVG. Ask `core.brand.pixel_size(stored)`.
- **The PWA block no longer writes `rel="icon"`**, and its apple-touch icon steps aside once the store
  has a symbol.

## v0.201.0 — an order's lines can be edited

Nothing breaks; three things are new for an app that keeps data about a placed order.

- **`ORDER_EDIT_BLOCKERS`** (filter, a list of reasons). An app whose records were sized to the
  order as it was placed (a tender spent, a share credited, a job sent to a supplier) appends a
  sentence for the merchant, and the order's lines then stay as they are. Without it your records
  can disagree with an order that was edited (`orders/editing.py`). Only an order nobody has paid
  and nothing was sent from can be edited at all.
- **`ORDER_EDITED`** (fire, after commit): `order`, `changes`, `previous_total`, `notify`, `note`,
  `actor`. Subscribe to it to follow an edit; `ORDER_PLACED` does not fire again.
- **An edited order's stock rows carry `<number>#e<n>`** in `StockMovement.reference`, not the bare
  order number. Code that finds an order's reservation by `reference=order.order_number` misses an
  edited order; ask `inventory.services._stock_reference(order)`.
- **Three keys in `Order.metadata` belong to this feature**; keep them when you write the metadata
  back: `line_edits` (the count of edits), `discounted_units` (how many units of each line the
  order's discount is spread over) and `payment_starting_at` (an online payment is being started).

## v0.200.0 — tokens lose `run_python`, and an update needs its backup

- **An API token is no longer offered `run_python`.** Its script could call every read tool in
  the catalogue whatever the token's scopes, so a token holding only `system.read` read orders,
  customers and the shop memory through it. `tools/list` leaves it out for a token and
  `tools/call` answers "not exposed". A client that used it makes the same calls itself, with
  the scopes they need. Linda keeps it in Developer mode.
- **A self-update stops when its backup fails.** `apply_platform_update` and
  `apply_component_update` answer `backup_failed` and change nothing; they used to note the
  failure and migrate anyway. Pass `allow_without_backup=True` (CLI `--allow-without-backup`) to
  update without one on purpose. A second apply on the same install answers `busy` while the
  first runs.
- **A staged proposal is approved by someone whose role allows the change**, while the store
  enforces roles: `OpsProposal.approve()` raises `PermissionError` for a staff member without the
  write capability of the app the proposal changes (`capabilities_needed()`). In "log only" it
  records the would-be denial and lets it through, like the dashboard. Approving twice raises
  `ValueError` the second time, and `reject()` (new) leaves a proposal that is no longer
  'proposed' as it is.
- **`i18n.translate_product` refuses a translation nobody would see**: the store's own language,
  or one the store does not have. `translation_problem()` also refuses an object its owner leaves
  out (`applies`), which it ignored.
- **`core.embeddings`**: a caller that keeps a vector, or ranks kept ones, uses
  `embed_comparable()`, which answers `None` while the provider cannot (store nothing, rank by
  keyword). `embed()` is unchanged. The OpenAI key comes from the environment, and from
  Settings → AI only while ai_assistant's `embeddings_use_store_key` is on (the
  `EMBEDDINGS_API_KEY` filter).
- **`core.net.outbound_request(max_redirects=N)`** follows up to N redirects, each checked like
  the first address, and only for a plain GET (a body, headers or a credential would go to every
  hop). The default is still none. catalog's `_download` goes through it, so a
  product file named by URL may redirect at most three times, to https public addresses only;
  `catalog.services._helpers._is_safe_remote_host` is gone.
- **A handler registered with `mode='async'` now runs.** It never did. It gets the event's
  arguments as JSON (a model instance as `{'id', 'model', …}`), so an out-of-tree handler that
  was registered async and written for objects must read the row by its id.
  `Plugin.register_hook` takes `mode`.
- **`core.restore._pg_connection` is `pg_connection`**, and it passes the database's TLS options
  (`sslmode`, `sslrootcert`, …) to `pg_dump` and `psql`.

## v0.199.0 — a tool has one name in events, and the Worker has no server tools

- **Agent events name a tool by its own name.** `TOOL_CALLING`, `TOOL_CALLED`, `TOOL_FAILED`,
  `STEP_REJECTED` and `STEP_APPROVAL_REQUIRED` carried the spelling the model answered with, which
  for most providers is the provider-safe one (`catalog__update_product`). They now always carry
  the tool's registered name (`catalog.update_product`), as do `AgentStep.name` and the
  `agents.decision` audit rows. A subscriber that matched on the `__` spelling must match on the
  dotted name.
- **The Worker is no longer offered the seven server tools** (`fs.list_dir`, `fs.read_file`,
  `fs.search_files`, `logs.search`, `system.disk_usage`, `system.git_log`, `system.server_info`).
  They stay Linda's in Developer mode. An automation, workflow or `invokeAgent` call that relied
  on the Worker reading files or logs gets "Unknown tool".
- **`agent_core.services._persist_step` is gone.** Steps and the end of a run are saved by
  `core.agents.run_store` (`StepMirror`, `finish`, `fail`). `AgentRuntime.run()` takes an optional
  `usage=RunUsage()` meter (`core/agents/usage.py`); a caller that keeps its own run row should
  pass one and save through the run store, or a run that times out is recorded as free.
- **`core.assistant.janus_engine` is split** into `janus_binary`, `janus_providers`, `janus_home`
  and `janus_sessions`. Every name is still importable from `janus_engine`; a test that patches a
  moved helper must patch it where it now lives.

## v0.198.0 — a Janus turn finishes on its own, and names its provider

- **A store provider Janus has no name for is refused.** With Janus set to use the store's
  provider and that provider being openrouter, apikey, packy, moonshot, ollama or hermes, every
  message now gets "Linda cannot run on <provider>. Choose a provider for her under Settings →
  AI → Janus." Those turns used to run on Janus's own `auto` choice, a model the store had not
  chosen and may not have priced. Pin a provider on that page.
- **One turn per conversation at a time.** A second message sent while the first is still being
  answered (also by `janus.ask` on one external conversation) gets "Linda is still working on your
  last message." instead of a second turn.
- **A turn the reader left still finishes**: its reply, usage and run are stored when Janus is done.
- **`janus_engine._session_usage` is gone**; a turn's usage is the conversation home's total over
  every session less what was already billed (`_home_usage`, `_bill`).

## v0.197.0 — consent answers one proposal, tokens cannot start the Worker

- **An approval is the merchant's first message after the proposal.** A write Janus proposed
  could be approved by any later "yes" for ten minutes, also one given to a different change
  after the merchant declined the first. A retry after any other message is refused and proposed
  again. A yes that amends the proposal ("yes, but not that one", "ok except the second",
  "yes, only the first") is not an approval.
- **MCP: `delegate.spawn_workers`, `delegate.invoke_agent`, `delegate.poll_workers` and
  `delegate.wait_for_workers` are no longer offered to an API token**, nor to Janus when it works
  for one (`janus.ask`). The Worker they start holds every merchant scope, so a token with
  `system.write` could make changes its own scopes forbid. A merchant's own chat keeps them.
- **An external agent's Janus turn has no memory tool** and neither reads nor writes what Janus
  has learned in the store.
- **`morph_backup` refuses a destination inside `MEDIA_ROOT` or `STATIC_ROOT`**, and a database
  engine it cannot dump (it used to write an archive without one and exit 0). A deployment whose
  `MORPHEUS_BACKUP_DIR` points inside its media folder must move it before deploying: the
  pre-deploy backup fails there, and the deploy stops before migrating.
- **The migration gate (`release --check`) flags two more operations**: an `AlterField` that
  changes `db_column`, and `AlterOrderWithRespectTo` turned on or off. It also reads every
  migration file Django loads, whatever its name.
- **Error groups re-form once.** A server error's group is now its class plus the three innermost
  frames of the store's own code, so groups made before this release stop collecting and new
  ones start.
- **Removed, unused in this repository**: `core.channels.price_for`, `listing_for` and
  `list_published_in_channel`; `core.money.is_zero` and `floor_at_zero`;
  `core.utils.cache.cache_graphql_query`; `core.circuit_breaker.LLM_BREAKER`, `WEBHOOK_BREAKER`
  and `CDN_BREAKER`; `core.assistant.consent.clear`; the `synonym` healer and the
  `self_improvement.digest_weekly` task (it sent nothing) with the `SELF_IMPROVEMENT_DIGEST_RECIPIENTS`
  setting. `SELF_IMPROVEMENT_TOKEN_BUDGET` is now read: once the nightly analyzer has spent it,
  the rest of the run writes plain advisories.

## v0.182.0 — marking an order fulfilled or shipped records its parcel

- **GraphQL `markOrderFulfilled` / `markOrderShipped` and MCP `orders.mark_fulfilled` /
  `orders.mark_shipped` record a parcel** with every unit still to send, through the same
  `orders/fulfilment.py:create_fulfillment` the dashboard's fulfil form uses. Until v0.182.0 they
  moved the order's status alone, so its lines said nothing had left. The parcel fires
  `FULFILLMENT_CREATED` after commit, like any other.
- **An order with nothing that ships is refused** (a download reaches the buyer by itself), with
  an error instead of a status change. Shipping an order whose units are all in parcels already
  ships it without a new parcel.
- The source statuses are unchanged: fulfilled from processing or partially fulfilled; shipped
  from those or fulfilled. An unpaid order is still not walked forward.

## v0.179.0 — an app that cannot run is not started

- **An app whose `requires` names an app that is missing, switched off or not started itself is
  not started** (a requirement whose `ready()` raised does not count). Until
  v0.179.0 the boot logged an ERROR and started it anyway. It is now left off in that process, the
  reason is kept in `app_registry.skipped[name]`, the Apps page shows it under the app and
  `plugins.list` returns it as `not_running`. Switch its requirement on, or ship it, and the app
  starts at the next switch-on. Protected and system apps still start, with the ERROR.
- **New manifest fields `min_morpheus` and `max_morpheus`** (optional, inclusive, `'0.179.0'` or
  `'v0.179'` for every 0.179.x). An app outside its range is not started and the merchant's switch
  refuses it with the reason. A value that is not a version fails at import with
  `PluginConfigurationError`.
- **New method `on_upgrade(previous)`.** It runs once per store after the deploy's migrations,
  when the app's `version` moved up since the store last ran it (`PluginConfig.installed_version`,
  which the platform now writes). `previous` is `''` for a store that never recorded one, which is
  every store on its first deploy of v0.179.0: an override must treat `''` as "unknown", not as
  "new install". It shares a transaction with the version write, so a step that raises (or a
  process killed while it runs) is tried again on the next deploy; it must be safe to run twice.
  A switch-off runs no `on_disable()` for an app the registry never started.
- **`morpheus.__version__` is the running release** (`'0.179.0'`), read from `MORPHEUS_VERSION`;
  it said `'0.1.0'` on every store.
- **`manage.py morph_create_plugin` scaffolds more**: `help.md` (the Help page and CI need one per
  app), `agent_tools.py` with `contribute_agent_tools`, and `migrations/__init__.py` even without
  models. Its smoke test imports `<app>.app`; the old one imported `<app>.plugin`, which does not
  exist since v0.42.0.
- **`scripts/check_api_stability.py` gates more surfaces**: the SDK doors (`morpheus.app` and its
  submodules, `morpheus.core`, `morpheus.theme`), every `MorpheusEvents` constant with its value,
  every agent tool name, the fields of every contribution class and the app base class's public
  names. Removing one fails CI; a release that removes one on purpose refreshes
  `docs/sdk-baseline.json` with `--save`.

---

## v0.173.0 — one reading of a settings schema

`plugins/config_schema.py` now reads every app's settings schema, and the agent's write is checked
against it.
- **`settings.set` refuses a value that does not fit its declared setting** (wrong type, outside
  `enum`, `minimum`/`maximum`, `maxLength`, a list item that does not fit `items`) and changes
  nothing; it used to store it. The value is still text: a list is JSON or comma-separated, a
  boolean `true`/`false`. A key the app does not declare is stored as before, with a warning in
  the tool's output.
- **`settings.set` refuses a secret** (`format: password`, an API key, or an undeclared key named
  like a token or secret), an undeclared key ending in `_url`, `_endpoint` or `_host`, and any
  setting marked `"x-agent-writable": false`. Mark a setting of yours that decides where the
  store sends a credential, its model traffic or its data, who can sign in, or a limit on agents;
  the flag on the whole schema covers every property that sets none, and on either your config
  schema or your panel's it wins for a key both declare. Declare a key an agent should be able to
  change.
- **`Plugin.set_config` logs a warning** (`settings: <app>.<key>: …`) when the value does not fit
  its declared setting, and still stores it. Fix the writer, or the schema, when you see one: a
  later release may refuse it.
- **The dashboard saves a list setting as a list**, typed as comma-separated text (it saved the
  text it rendered, `[60, 1440, 4320]`). A reader of a list setting should accept text stored
  before (`config_schema.coerce({'type': 'array'}, value)`) until the panel is saved again.
- **New read tool `settings.describe`** (`system.read`): an app's settings, with type, allowed
  values, default, current value (secrets redacted) and whether an agent may change it.

---

## v0.172.0 — an app switch reaches every process

Switching an app on or off now applies in every web and Celery worker, before its next request
or task (`AppRegistry.reconcile`), instead of only in the worker that took the click.
- **`ready()` can run at request time**, in a worker that started with the app off. Don't assume
  it runs at boot. When it raises, the app stays off in that worker and the error is logged.
- **`on_disable()` runs once**, in the process that took the click (also when the app's
  `ready()` failed there), never in the workers that follow. Store-wide tear-down belongs there; per-process state (a setting, a module flag) belongs
  behind `app_registry.is_active("<name>")`, which every worker answers for itself.
- **`app_registry.activate()` / `deactivate()` raise `DatabaseError`** when the switch cannot be
  stored, and leave the process as it was; they used to log the error and report the switch as
  done. `set_enabled` turns it into a refusal.
- **Switch an app with `plugins.services.set_enabled(name, enabled, actor)`**, never by writing
  `PluginConfig.is_enabled`: a stored switch without the token bump reaches the other workers only
  at their next timed re-read, within a minute.
- **The switch tools refuse more:** `plugins.toggle`, `plugins.enable`, `plugins.disable` and
  `manage.py morpheus enable|disable` refuse an app another app that is on needs, an app whose
  requirements are off, an app that conflicts with one that is on, and a system app. The tool
  error says why. Switch the dependants off first.
- **A beat schedule** an app adds in `ready()` still changes at the next restart, and so does
  the GraphQL schema, which each process builds once: a resolver of an app that can be switched
  off asks `is_active` first.

---

## v0.165.0 — `markets.list` reads with `markets.read`

Markets get their own scopes, `markets.read` and `markets.write`.
- **The agent tool `markets.list`** now declares `markets.read` instead of `system.read`. An API
  token that holds `system.read` but not `markets.read` no longer sees it: grant `markets.read` on
  such tokens, and `markets.write` for the new write tools (`markets.save`, `markets.delete`,
  `markets.set_product_price`, `markets.set_rate`, `markets.refresh_rates`, each needing the
  merchant's tick on a token).
- **Tokens that invoke the Worker agent:** the Worker now holds `markets.read` and `markets.write`,
  and a token must hold every scope the agent holds to invoke it. Grant both on such tokens.
- **hreflang:** a market no longer publishes a `?market=` alternate in the head; alternates are per
  language only. Nothing to change unless you parsed them.

---

## v0.164.0 — the legacy SEO head tags are gone

The per-tag head helpers deprecated in [v0.46.0](#v0460--the-head-is-rendered-by-one-core-tag)
are deleted, and with them the `seo.speakable` graph node. Under the head contract they had
rendered nothing since v0.46.0, so a page built only on `{% storefront_head %}` loses no tag:
each fact they carried is in the head's graph (`seo/schema/graph.py`) or written by the head
builder.
- **A theme or app template that still calls one** fails to compile (`Invalid block tag`), and
  every page using it answers 500. The removed tags: `seo_meta`, `seo_verification_metas`,
  `seo_llms_link`, `seo_hreflang`, `seo_pagination_links`, `seo_preconnect`, `seo_product_og`,
  `seo_article_og`, `seo_product_md_link`, and the JSON-LD tags `seo_website_jsonld`,
  `seo_organization_jsonld`, `seo_product_jsonld`, `seo_book_jsonld`, `seo_breadcrumb_jsonld`,
  `seo_collection_jsonld`, `seo_article_jsonld`, `seo_aboutpage_jsonld`,
  `seo_contactpage_jsonld`, `seo_person_jsonld`, `seo_faq_jsonld`, `seo_qa_jsonld`,
  `seo_video_jsonld`, `seo_search_results_jsonld`, `seo_speakable_jsonld`. Delete the call; the
  page needs nothing in its place. Find them with
  `grep -rnE "\{% *seo_[a-z_]*(jsonld|_og|meta|metas|link|links|hreflang|preconnect)\b" templates/`.
- **A page that passed its own title to `{% seo_meta fallback_title=… %}`** names itself to the
  head instead, as the affiliates, GDPR, eco-impact and lookbook pages now do:
  `{% block seo %}{% with seo_title="…" seo_description="…" %}{{ block.super }}{% endwith %}{% endblock %}`.
- **Kept, because they are not head tags:** `{% seo_title %}`, `{% seo_ai_answer_block %}`,
  `{% seo_meta_panel %}` (the dashboard editor) and `{% seo_responsive_image %}`.
- **A theme outside this repository** must declare `head_contract = 1`: the head guard
  (`themes/test_head_contract.py`) now renders every page kind under every registered theme and
  fails one that does not sign.
- **Speakable:** the `speakable` property and its `SpeakableSpecification` node left the product
  and article graphs. Google reads it only for topical news on English-language Google Home
  devices in the U.S., as a beta; nothing to change unless you parsed it.

---

## v0.152.0 — stock writes name one variant, and agent_core has no stock tool

Every stock write goes through the inventory app's `InventoryService`, which records a
`StockMovement` and fires `product.low_stock` / `product.out_of_stock`.
- **An API client calling `setStock` or `adjustStock` with `productSlug`** for a product with
  several variants gets an error now; pass that variant's `variantSku`. Until v0.152.0 the
  product's first variant (an arbitrary one) was written. A product sold in one form still
  works by slug: `setStock` gives it a default variant the first time.
- **No warehouse in the input** now means the store's default warehouse (it was the one with the
  lowest id), and `setStock` makes "Main warehouse" for a store that has none. `warehouse`
  matches a code as well as a name.
- **Code that imported `plugins.installed.agent_core.tools.inventory`**: the module is gone. The
  tool keeps its name, `inventory.set_stock`, and its arguments (`variant_sku`, `product_slug`,
  `warehouse` still work beside `sku` and `warehouse_code`); it lives in
  `plugins.installed.inventory.agent_tools`.

## v0.137.0 — scripts on the payment pages carry the page's nonce

The cart, the checkout steps, saved cards and the membership card form now enforce a
Content-Security-Policy (`core.security_headers.payment_page`). A script runs there only when its
tag carries the response's nonce. [`CHECKOUT_SCRIPTS.md`](CHECKOUT_SCRIPTS.md) lists what runs.
- **A theme outside this repository**: give every `<script>` in `storefront/base.html`, the
  templates it includes, and the cart, checkout, saved-card and membership templates
  `nonce="{{ csp_nonce }}"`. Until then its scripts on those pages do not run.
- **An app outside this repository** whose storefront block or template tag writes a script:
  add the nonce the same way. A tag takes the context
  (`@register.simple_tag(takes_context=True)`) and writes `<script{script_nonce(context)}>`
  (`from core.security_headers import script_nonce`).
- **An `onclick=`, `onchange=` or `onsubmit=` attribute**, or a `javascript:` link, does not run on
  those pages. Attach a listener from a nonced script instead.
- **A script from a new origin** (a chat widget, another pixel) still loads when a nonced script
  inserts it. Add the origin to `PAYMENT_PAGE_SCRIPT_ORIGINS` and to the inventory so it is on
  record.

---

## v0.136.0 — the dashboard's Tailwind is a built stylesheet

The dashboard no longer loads the Tailwind Play CDN, which compiled classes in the browser.
It links `admin_dashboard/tailwind.css`, built from the templates, Python and scripts in this
repository (`plugins/installed/admin_dashboard/frontend/`), and its CSP no longer allows
`'unsafe-eval'` or `cdn.tailwindcss.com`.
- **An app outside this repository** is not scanned. A Tailwind class its dashboard pages use
  renders only when the stylesheet already has it. Use the shell's own classes (`btn`, `card`,
  `pill`, …) and the utilities the stylesheet carries, or link a stylesheet of your own from
  your app's static files.
- **A script that loaded the Play CDN** on a dashboard page is refused by the CSP; remove it.
- **A class built from pieces** (`'bg-' + tone`, `text-{{ colour }}-600`) never had a rule the
  build can find. Map each value to a whole class name.

---

## v0.132.1 — the three removed payment and upsell apps leave no records

The switches and stored settings of `post_checkout_upsell`, `advanced_payments` and
`fraud_rules` are deleted; v0.132.0 had already copied the settings to `post_purchase` and
`payments`. None of the three had a migration. From v0.132.1 you can go back to v0.132.0; to go
further back, restore the pre-deploy backup first.

---

## v0.132.0 — post_checkout_upsell, advanced_payments and fraud_rules are part of post_purchase and payments

The three apps are removed; post_purchase and payments own what they did. None had a table, an
agent tool or a GraphQL field.
- **The confirmation-page suggestion** is post_purchase's block in `order_receipt_extra`. Its
  template is `post_purchase/blocks/post_order.html` and its tag library `post_purchase`
  (`{% load post_purchase %}`, `{% post_order_upsell_pick order as up %}`). A theme that overrode
  `post_checkout_upsell/blocks/post_order.html` moves the override to the new name. Its two
  settings (`post_order_upsell_slug`, `post_order_copy`) keep their keys, on Settings →
  Marketing → Post-purchase.
- **Cash on delivery and the test payment** are payments' gateways (`cod`, `test`), with
  `cod_enabled`, `cod_instructions` and `test_enabled` on Settings → Payments → Payment
  gateways. The gateway classes are importable from `plugins.installed.payments.gateways`.
- **The fraud score** is payments' (`plugins.installed.payments.risk`); `high_value_threshold`
  keeps its key. It is written to `order.metadata` under the same keys as before
  (`fraud_score`, `fraud_bucket`, `fraud_flags`, `fraud_detail`) and is now shown on the
  order's dashboard page and through the `payments.order_risk` agent tool.

The settings the three apps had stored are copied to their new owners when the release
migrates. `ORDER_DETAIL_PANELS` is a new filter: an app adds a card to the dashboard order page
by appending `{'label', 'html', 'priority'}`, like `CUSTOMER_DETAIL_PANELS`. An out-of-tree app
that lists any of the three in `requires` lists `post_purchase` or `payments` instead.

---

## v0.129.1 — ugc_reviews' tables are dropped; Morpheus says it is beta

`ugc_reviews_reviewmedia` and `ugc_reviews_creatorinvite` are dropped when they are empty; one
that still holds rows is kept, as in v0.123.1. Both apps' migration records and switches go
too. From v0.129.1 you can go back to v0.129.0; to go further back, restore the pre-deploy
backup first.

`settings.MORPHEUS_RELEASE_STAGE` (`'beta'`) and the `MORPHEUS_RELEASE_STAGE` template variable
are new. `MORPHEUS_VERSION` is unchanged in form (`vX.Y.Z`), so nothing that parses it changes.

---

## v0.129.0 — trust_signals and ugc_reviews are part of reviews

`trust_signals` and `ugc_reviews` are removed; reviews owns what they did.
- **The trust strip** (rating, verified-buyer share, recent purchases) is reviews' block in
  `pdp_below_price`. Its template is `reviews/blocks/trust_strip.html` and its tag library
  `review_trust` (`{% trust_data product as ts %}`). A theme that overrode
  `trust_signals/blocks/trust_strip.html` moves the override to the new name. The block's
  classes are now `review-signals` and `review-signals__*`, because supernatural's theme had
  its own `.trust-strip`.
- **Its six settings** are reviews' settings with the same keys (`show_rating`,
  `min_reviews_for_rating`, `show_verified_share`, `show_recent_purchases`,
  `recent_purchases_window_hours`, `min_recent_purchases`), on Settings → Storefront →
  Reviews. trust_signals' panel never showed its fields, so there was nothing to carry over.
- **ugc_reviews** never had a way to add a photo or video, and its two blocks rendered
  nothing. Its tables stay in this release; the next one drops them.

An out-of-tree app that lists either app in `requires` lists `reviews` instead.

---

## v0.127.0 — a theme no longer calls the GTM tags

The tracking app now puts its tags into the `global_head` and `global_below_body` slots
that every theme already emits. `{% gtm_consent_default %}`, `{% gtm_head %}` and
`{% gtm_noscript_body %}` render nothing from this release (so a theme that still calls
them neither fails nor loads Tag Manager twice) and go in the next minor release.
Delete those calls from your theme's base template. Nothing else changes: the
`{% dl_view_item %}`, `{% dl_view_item_list %}` and `{% dl_purchase %}` pushes stay where they are.

---

## v0.125.0 — a theme renders lazy filter panels

`LISTING_FACETS` facets may now be `lazy` (book_product's Topic and Author are). A lazy
facet's `options` hold only the chosen values, with `count` set to `None`, and it carries
`more_url` and `more_label` (a page listing every value) and, from the storefront view,
`options_url` (the listing with `?facet_panel=<key>`, which answers
`{"html": "<the panel's options>"}`). A theme that renders `listing_facets` should:

- render a facet's options with `{% include "storefront/_listing_facet_options.html" with facet=f %}`,
  which prints a count only when there is one;
- on a lazy facet, fetch `options_url` when its panel opens and replace the options with the
  returned `html` (dot_books: `static/dot_books/listing-filters.js`), and link to `more_url`
  for shoppers without JavaScript.

A theme that does neither still works: its Topic and Author panels show only what is chosen.

---

## v0.124.0 — three more protected tools; the shop memory is Linda's own

`loyalty.adjust_points`, `reviews.delete` and `subscriptions.cancel` now carry
`requires_approval=True`, like every other tool that deletes, cancels, refunds or creates value.
A token, or Janus answering on its behalf, runs one only once the merchant ticks it for that
token (Dashboard → Settings → Developer → MCP tokens); until then Janus answers
`external_needs_grant`. The store's own Workers no longer run them either.

`memory.remember` and `memory.forget` are no longer offered to an API token, directly or through
Janus: `tools/list` leaves them out and a call answers "tool not exposed". Linda's own chats keep
them. `memory.recall` is unchanged.

**What to do.** Ask the merchant to tick the three tools if your integration uses them. None of our
stores' tokens had called any of the five.

---

## v0.123.1 — save_for_later's tables are dropped

`save_for_later_saveditem`, `save_for_later_pricesnapshot` and `save_for_later_sharedwishlist`
are dropped when they are empty; one that still holds rows is kept, as in v0.122.1. The app's
migration record and switch go too. From v0.123.1 you can go back to v0.123.0; to go further
back, restore the pre-deploy backup first.

---

## v0.123.0 — save_for_later is gone

`save_for_later` is removed. It shipped switched off and never worked: its cart button had
nothing behind it, and no code read or wrote its three tables. Wishlist is the one owner of
saved and shared lists (`Wishlist.share_token`, `/wishlist/shared/<token>/`), and back-in-stock
alerts are inventory's. An out-of-tree app that lists `save_for_later` in `requires` must drop
it. Its tables stay in this release; v0.123.1 drops them the way v0.122.1 dropped Wave 1's.

---

## v0.122.1 — the tables they left are dropped

v0.122.1 drops the tables v0.122.0 left behind (listed below). The deploy backs the database
up first (`/app/backups/pre-deploy`, when the image's `safe_migrate` runs the migrations).

- A removed app's table goes only when it is empty. One that still holds rows is kept, the
  upgrade logs it, and on Postgres it loses its foreign keys, so deleting a customer, order or
  channel a kept row names still works. On SQLite it keeps them.
- The experiments app's own seed, a draft `checkout_flow` experiment that no visitor was ever
  assigned to or shown, is deleted first: on its own it does not keep the table.
- The dead models' tables in the apps that stay go whatever they hold.

**Going back.** These migrations assume the release before them is v0.122.0. From v0.122.1 you
can go back to v0.122.0, but not to v0.121.0 or older: those find the tables gone. A deployment
that goes from v0.121.0 or older straight to v0.122.1 (the self-updater fast-forwards to the
newest release) can go back only by restoring its pre-deploy backup, then deploying the older
version. Deploy v0.122.0 first to keep the way back.

---

## v0.122.0 — ten apps are gone

`one_click`, `rich_post_purchase`, `smart_shipping`, `referrals`, `experiments`, `functions`,
`environments`, `journal`, `brand_kit` and `lumina` are removed, with their settings panels,
storefront blocks and hooks. An out-of-tree app that lists one in `requires`, or imports from
one, must drop it. GraphQL loses the `functions` and `currentEnvironment`, `environments` and
`deployments` queries and the `testRunFunction` mutation. The
`--morpheus-color-*`, `--morpheus-font-*` and `--morpheus-radius` CSS variables brand_kit put in
every page head are gone: a theme that used them sets its own.

**Themes.** The experiments app's template tag library left with it: a template that still has
`{% load experiments %}` no longer compiles, and its page answers 500. The three themes in this
repository loaded it in `storefront/cart.html` without using its `{% variant %}` tag; a theme
copied from one of them before this release (`morph_create_theme --from dot_books`, say) must
delete that load. brand_kit's `tokens` and `brand_kit_settings` template variables are gone too,
and render empty.

These models leave the code too:
- `customers.WishList` and `WishListItem`;
- `ai_assistant.PromptTemplate`, `AIExperiment`, `DemandForecast`, `AgentMemory` and
  `AIInteraction.prompt_template`;
- `marketing.Redirect` (seo owns redirects) and `observability.ErrorEvent` (`core.errors` owns
  the log);
- `morpheus_brain.DailyReport` and `ReportReference`, and `loyalty_points.Referral`.

Every one of their tables stays in this release. v0.122.1 drops them: a removed app's table only
when it is empty (one that still holds rows is kept, and the migration logs it), and the dead
models' tables in the apps that stay whatever they hold, the old `observability_errorevent` rows
included. Export anything you keep in them before you upgrade to v0.122.1.

---

## v0.113.0 — one webhook per event, in one shape

A merchant webhook endpoint used to receive each event twice: once from core, as the bare payload,
and once from the Webhooks app, as `{"event": …, "data": …}`, sometimes before the order was saved.
It now receives one POST, after commit, whose body is the bare payload (canonical JSON) with the
event name in `X-Morpheus-Event`. A receiver that read `body["event"]` or `body["data"]` reads the
header and the body itself. Webhook targets must be public hosts and redirects are not followed —
point an endpoint at its final URL.

**Themes.** The tracking app's own cookie banner is gone (the consent app is the one banner):
`{% tracking_consent_banner %}` renders nothing in v0.113.0 and is removed in the next minor
release — delete it from an out-of-tree theme's `base.html`.

---

## v0.81.0 — the dashboard is sections, tabs and cards

Nothing an out-of-tree app does stops working; this is what it looks like now
and what to adopt. The sidebar is a fixed list of sections; an app's pages are
tabs of one ([where entries land](PLUGIN_DEVELOPMENT.md#where-an-apps-dashboard-entries-land-v0810)).

**`DashboardPage.section` keys.** `growth`→`marketing`, `marketplace`→`vendors`,
`cms`→`content`, `catalog` and `b2b`→`products`, `crm`→`customers`,
`sales`→`orders` are aliased, so an app using them lands in the right section.
A page with `nav='main'` whose section is none of
`orders products customers marketing channels content analytics seo vendors ai`
(and no alias) is listed only in the Apps catalogue, and `manage.py check`
warns (`morpheus.W003`). Pages sharing `group=` become one tab with sub-tabs.

**Settings pages are cards.** A `nav='settings'` page is a tool card on the
settings category its `section` names (`general payments shipping storefront
channels marketing ai notifications team developer data`; `taxes`, `access`,
`settings` are aliased), with `hint=` as its description — it is no longer a
settings-sidebar link. `SettingsPanel.category` takes the same slugs; old ones
(`taxes`, `security`, `checkout`, `content`, `customers`) are aliased and
`/dashboard/settings/<old>/` redirects.

**New, optional: `DashboardCard`.** `contribute_dashboard_cards()` puts a
widget on a section's landing (`orders`, `products`, `customers`, `marketing`,
`analytics`). Exported from `morpheus.app` and `morpheus`.

**URL moves (`/dashboard/*` is not a stable surface).** `/dashboard/marketing/`
is the Marketing overview; the coupon list is `/dashboard/marketing/coupons/`.

**Templates extending `admin_dashboard/base.html`.** The `sidebar_sections`,
`settings_sections`, `products_nav_children`, `settings_category_nav` and
`nav_badges`-for-every-request context keys are gone; the shell reads
`dashboard_nav` (dashboard requests only). A page that lays out the whole main
panel itself can override `{% block section_tabs %}` and place
`admin_dashboard/_section_tabs.html` inside its own layout, as Linda's chat does.

---

## v0.80.0 — pages answer for what is on them

Search-engine plumbing, tightened on all three live stores after a crawl found
soft 404s in the sitemap and 404 pages that named URLs. What an integrator may
notice:

**Themes that extend `account/base.html`.** The shared sign-in frame now
extends your theme's `storefront/base.html` instead of being a standalone
"· Morpheus" page. Its children fill **`auth_form`** (was `content`) besides
`heading` and `subheading`; `head_title` is no longer rendered — the seo app
titles these routes. A template that still overrides `content` replaces the
whole card; rename the block.

**`{% block title %}` is gone from every storefront template.** No theme's
`storefront/base.html` ever defined it, so none of them rendered. A contract
theme (`head_contract = 1`) that still has one now fails
`themes/test_head_contract.py::DeadBlockTests`. Give a page your own name with
`{% block seo %}{% with seo_title=… %}{{ block.super }}{% endwith %}{% endblock %}`.

**No raw JSON-LD or hreflang in a contract theme.** The same test fails on a
`<script type="application/ld+json">`, an `hreflang` link or a hardcoded
`<html lang="en">` in a template that extends `storefront/base.html`. Contribute
nodes through `SEO_JSONLD_GRAPH` (booking_marketplace's `seo.py` is the model).

**Sitemap sources.** The storefront's own pages (`/products/`, `/vendors/`,
`/journal/`, `/staff-picks/`, `/about/`, `/contact/`, `/shipping/`,
`/returns/`) moved from seo's native `iter_sitemap_entries()` to the
storefront's `SITEMAP_URLS` contribution, and each index is listed only while
it has content. Read the merged list (`seo.services.sitemaps._merged_sitemap_entries`)
if you consumed the native one directly. Categories, collections, vendors and
authors are listed only with active items.

**Head rules.** A 404 carries title, description and `noindex, follow` only. A
`noindex` page carries no hreflang, prev/next or JSON-LD, and a canonical only
when the canonical is the page itself. hreflang is built from the canonical, and
a market alternate requires country codes and an indexable `?market=`. A listing
with `seo_item_count == 0` (or an empty paginator) is `noindex, follow`.

Grep template: `grep -rn "block head_title\|block title %\|block content\b" templates/account themes/library/*/templates/account`.

---

## v0.77.0 — the metrics rollup is retired

`observability` no longer ships `MerchantMetric`, the hourly and daily
`rollup_metrics` beat jobs, or the GraphQL fields `metricSeries` and
`supportedMetrics`. The rollup read `core.OutboxEvent`, which the hook bus
writes only when a NATS broker (`NATS_URL`) is configured — so on every
deployment without one it had produced nothing since 2026-07-12, and no
dashboard surface read the table. Migration `observability.0002` drops it. The
`read:metrics` GraphQL scope gates nothing now; a token that still lists it is
unaffected.

**If you queried `metricSeries`:** read the owning app's data instead — orders
through the `orders` tools (`analytics.summary`), traffic through `analytics`
(`analytics.traffic_summary`, `DailyMetric`).

Grep template: `grep -rn "metricSeries\|supportedMetrics\|MerchantMetric\|read:metrics"`.

---

## v0.65.0 — Janus is Linda's only engine

Linda's in-process agent loop is gone. Every chat turn runs on Janus, which calls
the store's tools through `/mcp/admin/v1/` with a signed per-turn identity
(`docs/MCP_SERVER.md`, "Linda turn tokens"). Remove anything that relied on the
surfaces below.

### Removed HTTP endpoints

| Removed | Use instead |
|---|---|
| `GET /api/agent-tools/openai.json`, `GET /api/agent-tools/anthropic.json` | `tools/list` on an MCP server under `/mcp/*/v1/`, which returns each tool's JSON schema |
| `GET/POST /api/mcp/tools/list`, `POST /api/mcp/tools/call` | The MCP servers under `/mcp/*/v1/` with a Bearer token from Dashboard → Apps → MCP tokens |
| `POST /dashboard/assistant/invoke/` | `POST /dashboard/assistant/stream/` (same body; server-sent events, the last one carries the result) |
| `/dashboard/agents/selfdev/` and its actions | None. The self-coding loop was removed. |
| `POST /dashboard/assistant/proposals/<id>/action/` (code proposals) | None. The staged-changes inbox at `/dashboard/assistant/proposals/` is unchanged. |

### Removed Python and commands

- `core.assistant.run_assistant`, the runtime's `AssistantMessage` dataclass, and
  `Assistant(provider=, tools=, max_steps=, scopes=, token_budget=)`. `Assistant()`
  now takes only `store=`. Drive a turn with `Assistant().stream(...)`.
- `core.assistant.consensus`, `codegen`, `apply`, `flywheel`, `evals`, and
  `core.schema_introspector`.
- Agent tools `code.draft_tool`, `code.list_proposals`, `code.evaluate_proposal`,
  `code.apply_proposal`. `run_python` stays.
- `manage.py run_assistant_evals`, `manage.py selfdev_approve`, and the
  `assistant-tool-gap-flywheel` beat task.
- Settings `LINDA_ENGINE` and `LINDA_MCP_TOKEN`. There is no engine switch and no
  static Linda credential.

### Kept on purpose

`CodeProposal` rows and their table are untouched; the model is marked retired and
nothing reads it. Dropping the table is a separate, deliberate change.

## v0.50.0 — index rules, and pagination that tells the truth

**Who this affects:** anyone whose app publishes a paginated listing, anyone who
set `SiteSeoSettings.noindex_query_params`, and any theme or app that assumed an
out-of-range `?page=` renders page 1.

### Out-of-range page numbers now 404

`/products/?page=999` used to answer `200` with page 1's products. It now
returns `404`, as does a page number that is not a number. This is the fix for a
live defect: Django's paginator clamps out-of-range numbers, so every integer
anyone appended became a separate indexable page claiming — via a self-referential
canonical — to be the original.

If you paginate a listing of your own, use the same shape:

```python
from django.core.paginator import EmptyPage, PageNotAnInteger, Paginator
from django.http import Http404

try:
    page_obj = Paginator(qs, per_page).page(request.GET.get('page') or 1)
except (EmptyPage, PageNotAnInteger):
    raise Http404('No such page of results.') from None
```

…and **put `page_obj` in your template context**. The canonical now trusts
`?page=` only when a real paginator is present, so a listing that paginates
without exposing `page_obj` would canonicalise all of its pages onto page 1.
(The reverse case is what shipped: a listing with no paginator echoed `?page=`
into its canonical anyway.) `?page=1` is 301'd to the clean URL, and page 2
onwards gets `— Page N` appended to its title.

### `noindex_query_params` is superseded

Query-parameter policy now lives in one `IndexRule` row per parameter, edited at
**SEO → Index rules**, with four policies: consolidate, no-index, index only
listed values, and block in robots.txt. Your existing
`SiteSeoSettings.noindex_query_params` list **still applies** — it is read as an
implicit no-index rule, and any real rule for the same parameter overrides it —
but the field goes away with the column in a future release. Move your entries
across when convenient.

One behaviour change comes with it, and it is a fix: a no-indexed parameter page
is now **canonical to itself**. Previously it was `noindex` *and* canonical to
the bare category — two contradictory claims about two URLs, and the documented
risk is that the no-index is applied to the canonical target, i.e. the category.

### robots.txt is contributed, not hardcoded

`/cart/`, `/checkout/` and `/auth/` now come from the `storefront` app through
the `SEO_ROBOTS_RULES` filter (`value` is a `core.robots.RobotsDocument`; call
`disallow()` / `allow()` / `sitemap()` and return it). The rendered file is
unchanged. If your app publishes a private surface, contribute it rather than
asking for an edit to the seo app.

---

## v0.49.0 — products with variants are described as one item

**Who this affects:** nobody has to change anything. This adds markup that was
missing and fixes a case where it disappeared.

### What changed

A product sold in several versions — print and ebook, or several sizes — is now
described as a **ProductGroup** carrying its variants, each with its own price
and its own real stock, rather than a single Product node that mentioned none of
them. The code for this existed since v0.30 and had never run on a product page:
it was guarded on the database row while the page renders a GraphQL payload.

Products on sale now publish their **previous price**, so Google can show the
saving. It is emitted only when the compare-at price is genuinely higher than
what is being charged — a leftover compare-at price equal to the price is not a
sale and is not advertised as one.

### A bug worth knowing about

One unguarded read of a deferred money field raised `KeyError` (djmoney's
behaviour, which `getattr`'s default does not catch), and the graph's per-node
guard turned that into a product page with **no Product markup at all** — a 200
with the whole node missing. Money fields are read defensively now. If you build
JSON-LD of your own from a partially-loaded row, do the same.

---

## v0.48.0 — product markup states only what is true

**Who this affects:** anyone relying on the shipping, return-policy or
availability values in the storefront's Product JSON-LD, and any app reading
`plugins.feed_mapping.availability_to_schema`. Storefront HTML, GraphQL, REST
and webhooks are unaffected.

### What changed

The Product offer used to carry a complete shipping and return policy that the
SEO app assembled from configuration keys **nothing ever wrote** — they were not
in any settings schema and had no writer anywhere in the tree. Every store
published the same invented policy, and because the free-shipping threshold
defaulted to the truthy string `'0'`, every product page advertised **free
shipping on everything**, whatever the shipping app actually charged.

Those properties now come from the apps that own the data:

| Property | Comes from |
|---|---|
| `offers.shippingDetails` | `shipping` — the cheapest active `ShippingRate` per zone, with its real price, destination countries and transit estimate |
| `offers.hasMerchantReturnPolicy` | `returns_portal` — its configured return window, with the store's country from Settings → General |
| `offers.availability` | `inventory` — real stock per variant, including backorder policy |

Both subscribe to `SEO_JSONLD_GRAPH`. **If an owner has no data, the property is
omitted rather than defaulted.** A missing recommended property costs a warning
in Search Console; an invented one is a Merchant Center policy violation.

### Do I have to change anything?

**Only if you were depending on those values being present.** They now appear
when — and only when — they are configured:

* Configure shipping zones and rates to publish `shippingDetails`.
* Set the store country (Settings → General) to publish a return policy.
* Install/enable `inventory` for real availability; without it a product is
  reported purchasable, as before.

### Other changes in this release

- **Product pages carry their full markup again.** The page renders a GraphQL
  payload, and the markup builder skipped every database-only enrichment when
  handed one — so GTIN/ISBN identifiers, the image gallery, `aggregateRating`,
  individual reviews and the Book subtype were absent from every product page,
  and `sku` was published as `""`. It now reads the rendered payload for price
  and stock and the database row for the rest.
- **`aggregateRating` counts approved reviews only.** It aggregated every row
  while the `Review` nodes filtered, so the rating included reviews the page
  never showed.
- **`SeoMeta.sitemap_include` does something.** It shipped in v0.47.0 with no
  reader. The sitemap now honours it, and excludes `noindex` pages regardless.
- **`plugins.feed_mapping.availability_to_schema` consults `inventory`.** It
  previously read `stock_status` / `is_in_stock` off `catalog.Product`, which has
  neither, so it answered "in stock" for the entire catalogue — in the channel
  feeds as well as the markup.

---

## v0.47.0 — per-entity SEO has one owner, and one editor

**Who this affects:** anyone reading or writing `catalog.Product`'s SEO columns
(or `Category`/`Collection`'s `meta_title` / `meta_description`) from outside
this repo, and any app that read the `seo.ai_answer` metafield. Storefront
output, GraphQL, REST, MCP and webhooks are unaffected.

### What changed

A product's SEO lived in **two** places: thirteen native columns on `Product`,
edited through a block hardcoded in the dashboard's product form, and the
generic `SeoMeta` overlay, edited through a panel that only CMS pages used.
`SeoMeta` won at render time — and because `autofill_meta_for` creates a
`SeoMeta` row for every product on creation, seeded with the product's own
*name*, a merchant who typed a meta title into the product form watched the
storefront keep showing the plain name. The edit was stored and ignored.

As of v0.47 **`SeoMeta` is the single owner**, and one panel edits it for
products, categories, collections and CMS pages alike — contributed into each
form through `PRODUCT_FORM_CARDS` and the new `CATEGORY_FORM_CARDS`,
`COLLECTION_FORM_CARDS` and `PAGE_FORM_CARDS`.

### Do I have to change anything?

**Reading: no.** The native columns are still read as a fallback, and
`resolve_meta` resolves the same way it always did — except that a value a human
typed now beats one the platform autofilled, whichever table it is in.

**Writing: yes, eventually.** Writing `product.meta_title` still works today but
is deprecated: the panel writes `SeoMeta`, and once an entity has a merchant-
edited row the native column is no longer consulted. Write through `SeoMeta`:

```python
from django.contrib.contenttypes.models import ContentType
from plugins.installed.seo.models import SeoMeta

SeoMeta.objects.update_or_create(
    content_type=ContentType.objects.get_for_model(type(product)),
    object_id=str(product.pk),
    defaults={'title': 'A title', 'auto_filled': False},
)
```

The native columns are removed in a later release. To consolidate existing data
now:

```bash
python manage.py seo_backfill_meta --dry-run   # report
python manage.py seo_backfill_meta             # apply
```

It only fills blanks (and replaces values the platform autofilled), so it is
safe to re-run and cannot overwrite a merchant's edit.

### Other changes in this release

- **`seo.ai_answer` metafield → `SeoMeta.ai_answer`.** The metafield is still
  read as a fallback; the panel writes the column.
- **`<meta name="keywords">` is no longer emitted.** Engines have ignored it
  since 2009, and the field now holds the merchant's *internal* focus keyword,
  which the editor promises is not published.
- **Product pages declare `og:type=product`** instead of `website`. Nothing had
  ever written the field; the non-blank default outranked the page kind.
- **`Redirect` gained `match_type` (exact / prefix / regex), `source`, and 410**,
  and `from_path` is unique per match type rather than globally. A redirect
  target must now be site-relative — an absolute URL is refused rather than
  served as a `Location` header.
- **`SeoPage` moved to `core.seo_page`.** Import it from there when answering
  `SEO_RESOLVE_PAGE`; `plugins.installed.seo.pages.types` re-exports it.
- **Every `/dashboard/seo/…` view now requires `seo.read`, and writing requires
  `seo.write`.** Enforcement still defaults to log-only, so nothing is denied
  until a merchant switches rbac to `enforce`.

---

## v0.46.0 — the `<head>` is rendered by one core tag

**Who this affects:** anyone maintaining a **theme** outside this repo, and any
app that emitted `<head>` markup of its own. Merchants, the storefront, the
REST/GraphQL/MCP surfaces and webhook payloads are unaffected.

### What changed

SEO markup used to be the theme's job: `base.html` called `{% seo_meta %}`, page
templates called `{% seo_product_jsonld %}`, `{% seo_breadcrumb_jsonld %}` and
two dozen siblings, and every one of them wrote HTML directly. A theme that
skipped a call silently shipped a page with no canonical; a theme and a page
that both made one shipped duplicates (the product page really did emit two
`og:type` tags).

Now core builds a **head document** and fires `STOREFRONT_HEAD`; the seo app
fills it in. Themes call one tag:

```django
{% load morph %}
{% block seo %}{% storefront_head %}{% endblock %}
```

and declare `head_contract = 1` on their theme class.

### Do I have to change anything?

**Not immediately.** The old tags still work. On a page that has called
`{% storefront_head %}` they render nothing (so a half-migrated theme cannot
double-emit); on a page that has not, they behave exactly as before.

They are **deprecated** and will be removed in a later release. To migrate:

1. Replace the `{% seo_meta … %}` call in `base.html` with `{% storefront_head %}`.
   Pass your fallback copy as `title=` / `description=` if your home page needs it.
2. Delete every other `{% seo_*_jsonld %}`, `{% seo_*_og %}`,
   `{% seo_verification_metas %}`, `{% seo_llms_link %}`, `{% seo_hreflang %}`,
   `{% seo_pagination_links %}` and `{% seo_preconnect %}` call from your templates —
   all of that is in the document now.
3. Delete per-page `{% block seo %}` overrides that existed only to set
   `robots="noindex, …"`. Indexability is decided per page kind (cart, checkout,
   account and internal search are handled for you).
4. Remove any hardcoded shop name from titles: the brand comes from
   Settings → SEO / Settings → General and is applied at render.
5. Set `head_contract = 1` and run `manage.py test themes.test_head_contract`.

Tags that are NOT deprecated: `{% seo_title %}` (a string helper),
`{% seo_responsive_image %}`, `{% seo_meta_panel %}` (dashboard), and
`{% seo_ai_answer_block %}` (page body, not head).

### Two behaviour changes worth knowing

- **`robots.txt`, `sitemap*.xml`, `llms.txt`, `agents.md`, the feeds and
  `/.well-known/security.txt` are no longer language-prefixed.** On a
  multi-language store they used to resolve at `/fr/robots.txt` as well, which
  published a second copy of every discovery file per language. Only the
  unprefixed URLs answer now.
- **The IndexNow key file** is served at `/<key>.txt` only for a key matching
  the protocol's hex shape. The previous catch-all pattern shadowed any other
  root-level `.txt` route.

---

## v0.42.0 — "apps", not "plugins"

**Who this affects:** anyone maintaining an app (plugin) outside this
repository, or tooling that imports the registry. **Nobody else.** If your only
Morpheus code lives in `plugins/installed/` in this repo, it was migrated for
you — every one of the 108 shipped apps was updated in the same commit.

**Who this does not affect:** merchants, the storefront, the REST/GraphQL/MCP
surfaces, webhook payloads, and `MorpheusEvents.*` hook constants. No STABLE
surface from `API_STABILITY.md` changed. Your `.env` does not need editing.

### What changed

| Before | After |
|---|---|
| `plugins/installed/<name>/plugin.py` | `plugins/installed/<name>/app.py` |
| `from morpheus.plugin import Plugin, StorefrontBlock, …` | `from morpheus.app import Plugin, StorefrontBlock, …` |
| `from plugins.registry import plugin_registry` | `from plugins.registry import app_registry` |
| `PluginRegistry` | `AppRegistry` |
| `settings.MORPHEUS_DEFAULT_PLUGINS` | `settings.MORPHEUS_DEFAULT_APPS` |
| `settings.MORPHEUS_EXTRA_PLUGINS` | `settings.MORPHEUS_EXTRA_APPS` |
| `settings.MORPHEUS_PLUGINS_DIR` | `settings.MORPHEUS_APPS_DIR` |

**Deliberately unchanged** — these are not oversights:

- the directory `plugins/installed/<name>/`
- the base class `MorpheusPlugin` (still exported as `Plugin`)
- the `MORPHEUS_EXTRA_PLUGINS` **environment variable**, which is still read as
  a fallback. It lives in your deployment environment, not the repo, so
  renaming only the code would have silently dropped a live deployment's extra
  apps with no error anywhere. Set `MORPHEUS_EXTRA_APPS` when convenient; the
  old name keeps working.

### Find every reference in your codebase

```bash
grep -rnE 'morpheus\.plugin\b|\bplugin_registry\b|\bPluginRegistry\b|MORPHEUS_(DEFAULT|EXTRA)_PLUGINS|MORPHEUS_PLUGINS_DIR' \
  --include='*.py' --include='*.html' --include='*.md' .

# and the manifest filename itself
find . -name 'plugin.py' -path '*/plugins/installed/*'
```

### Apply the rename

```bash
# 1. the manifest file
for f in path/to/your/apps/*/plugin.py; do git mv "$f" "${f%plugin.py}app.py"; done

# 2. the symbols  (\b after 'plugin' protects the 'morpheus.plugins' logger name)
grep -rlE 'morpheus\.plugin\b|\bplugin_registry\b|\bPluginRegistry\b|MORPHEUS_(DEFAULT|EXTRA)_PLUGINS|MORPHEUS_PLUGINS_DIR' \
  --include='*.py' --include='*.html' . \
| xargs perl -pi -e '
    s/\bmorpheus\.plugin\b/morpheus.app/g;
    s/\bplugin_registry\b/app_registry/g;
    s/\bPluginRegistry\b/AppRegistry/g;
    s/\bMORPHEUS_DEFAULT_PLUGINS\b/MORPHEUS_DEFAULT_APPS/g;
    s/\bMORPHEUS_EXTRA_PLUGINS\b/MORPHEUS_EXTRA_APPS/g;
    s/\bMORPHEUS_PLUGINS_DIR\b/MORPHEUS_APPS_DIR/g;
  '
```

### Verify

```bash
python manage.py check          # every app must still be discovered
python manage.py morph_versions # your app must appear with its version
```

A missed manifest rename fails **silently**: the registry simply doesn't find
the app, so it vanishes from the catalogue instead of raising. Check the count
in the boot log (`Plugin system ready: N active`) against what you expect.

### New in the same release

Two optional manifest fields — see
[`docs/PLUGIN_DEVELOPMENT.md`](PLUGIN_DEVELOPMENT.md#4-metadata-reference):

- `protected = True` — no surface offers a disable (merchant toggle *and* AI
  tools both refuse). One-way: a manifest can add protection, never remove it.
- `system = True` — hide the app from the Apps catalogue.
