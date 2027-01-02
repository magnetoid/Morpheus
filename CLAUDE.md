# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

Python 3.12. Package versions come from `requirements.lock.txt` (CI and the image install it; sync the venv with `uv pip install --python .venv/bin/python -r requirements.lock.txt`).

```bash
# Tests: always pin an in-memory DB (bare `manage.py test` reaches for the Docker `db` host)
DATABASE_URL='sqlite:///:memory:' python manage.py test plugins.installed.<app>
DATABASE_URL='sqlite:///:memory:' python manage.py test plugins.installed.<app>.tests.test_x.SomeTests.test_y
# Opt-in apps (booking_marketplace, dsers, zendrop, cjdropshipping, aliexpress) have no tables unless enabled
MORPHEUS_EXTRA_APPS=plugins.installed.booking_marketplace DATABASE_URL='sqlite:///:memory:' python manage.py test plugins.installed.booking_marketplace
# pytest-style smoke suites that manage.py test reports as "Ran 0 tests"
python -m pytest plugins/installed/*/tests/__init__.py -q

# What CI blocks on
ruff check . && ruff format --check .        # CI pins ruff==0.15.8
python manage.py check && python manage.py makemigrations --check --dry-run
python scripts/check_core_boundary.py && python scripts/check_plugin_boundary.py && python scripts/check_plugin_standard.py
python manage.py release --check             # version bump and RELEASE_NOTES in sync

# Before merging to main (a merge is a production deploy)
python manage.py release --patch|--minor|--major "Headline" -m "bullet" [--commit]

# Run locally
python manage.py runserver                   # .env: DEBUG=True, DATABASE_URL=sqlite:///db.sqlite3; needs Redis (README → Install it)
# docker-compose.yml is the Coolify manifest: no published port, passwords Coolify generates; it does not run locally as is
```

## Where things live

- `morph/settings.py`: each store's app list is `MORPHEUS_DEFAULT_APPS` + `MORPHEUS_EXTRA_APPS` − `MORPHEUS_DISABLED_APPS`.
- `core/`: the kernel.
  - `hooks.py`: the event bus; every call between apps goes through it.
  - `safety.py`, `authz.py`.
  - `agents/`: runtime, tools, guardrails, providers.
  - `assistant/`: the Janus engine plus `gates.py`, the one gate chain.
  - `errors/`, `restore.py`, migration safety.
  - Imports nothing from `plugins.installed.*`.
- `plugins/` (package root): the app registry and contribution machinery (`registry.py`, `contributions.py`, `chrome_urls.py` / `storefront_urls.py`), plus code several apps share (`feed_mapping.py`, `dropshipping/`, `partner_portal.py`).
- `plugins/installed/<app>/`: about 100 apps, each with `apps.py`, an `app.py` manifest, `help.md`, `migrations/__init__.py` and tests.
  - The shells are `storefront` and `admin_dashboard`; `admin_dashboard/navigation.py` defines the sidebar.
- `themes/library/`: `dot_books` (dotbooks.store), `montenegro`, `croatia`, `supernatural_shop`, `irving_survival`, `dawnchild` (beta.dawnchildbooks.com), `hyper` (hyperbaric chambers and other recovery-room equipment sold by quote, made for hyper.aispona.com; its home page and menus list the store's lines from catalog's `{% category_cards %}`, which leaves out a category with nothing on sale; its copy makes no health claim, and its home page names the store's three chamber lines in the template, and the maker's figures and certifications only as the maker's, `themes/test_hyper_theme.py`). It's one codebase; the six stores on the tetra Coolify deploy from every push to `main`, while Dawnchild runs on its own server's Coolify and is deployed from there.
- `api/`: GraphQL and REST (`graphql_view.py`, `graphql_permissions.py`, the response cache).
- `morpheus/`: the SDK entry points (`morpheus.app`, `.core`, `.theme`).

# Morpheus — house rules for AI-assisted work

> Companion rulesets: [`vendor/vibe-skills/llm-rules/claude.md`](vendor/vibe-skills/llm-rules/claude.md) (Claude-specific) and [`vendor/vibe-skills/AGENTS.md`](vendor/vibe-skills/AGENTS.md) (cross-IDE). See [`AGENTS.md`](AGENTS.md) for the full map.

This file is **only for things you can't discover from `grep`, `find`, or
`manage.py`.** Stack, file layout, lint config — read the code. Things
written below are the rules, the landmines, and the conventions that
aren't visible from the tree.

Target length: under 200 lines. Edit it when an assumption ships wrong.

---

## Architectural compass

**Build an advanced, powerful e-commerce platform — and deliver that power
*through* modularity, not by bloating core.** Ambition is the point: deep
catalog (variants, bundles, digital, subscriptions), rich pricing/promotions,
multi-currency/markets, B2B, inventory, checkout, fulfillment — a serious
commerce engine, never a toy "minimal" spine. "Powerful" means deep
capabilities + a first-class agent/dashboard/storefront surface; it does **not**
mean feature code accreting in `core/`. The kernel stays a clean set of
extension points — that's the *mechanism* that keeps the powerful platform
swap-able, disable-safe, and agent-legible, not a cap on how capable it may be.
(ADR 0017, superseding the old "tiny core" framing of ADR 0010.) Anything that
isn't *required* for catalog → cart → checkout → fulfillment lives in
`plugins/installed/<name>/` with its own
`apps.py`, `app.py` manifest, `models.py`, `migrations/`, and
templates. Reach for `core/` only when the feature is genuinely
foundational: auth, hooks, i18n kernel, request_id, observability,
**the self-improvement loop** (autonomic engine + code-quality scanner +
upstream-drift tracking — the immune system of a vibecoded platform; cannot
be a togglable plugin), and **the safety boundary** (`core/safety.py` —
single source of truth for what AI can touch; read by self-improvement,
agent_mcp, CI hooks, pre-commit).

When in doubt: it's a plugin.

**Janus is the brain of Morpheus (ADR 0039, owner rule 2026-10-10).** Build every
capability for Janus: a merchant action ships with its agent tool in the same change
(scopes in `AVAILABLE_SCOPES` and, for store work, inside `gates.LINDA_SCOPES`;
`requires_approval=True` when it writes), or the change says why an agent must not
have it. Every door into Janus (chat, widget, automations, external agents over MCP
and GraphQL) is the same engine behind the same gate chain, `core/assistant/gates.py`.
Consent only comes from the merchant: their own message in a chat, or a grant made in
advance on an API token. An external agent's message, like an automation's prompt, never
approves anything, so Janus does for an external agent exactly what its token could do
itself. A capability Janus cannot reach is half-built, and since v0.182.0 CI says so:
`scripts/check_agent_coverage.py` finds every staff view that accepts a POST and fails
on one its module's `AGENT_TOOLS` does not map to a registered tool or to
`'none: <reason>'` (the convention below).

**Self-improvement is Janus's to run; Morpheus shows the results (owner rule, 2026-11-28).** The
nightly loop in `core/self_improvement/` (collectors, analyzer, healers) is not extended or polished
in place: the scans and fixes that matter to a store are to come as Janus skills and tools, which
arrive with Janus and with each app, and the dashboard keeps only the pages that display what was
found and done. Until that move is designed (`docs/plans/core-refactor-debug-2026-11.md`, "Direction
for self-improvement"), fix there only what breaks a store, and add no collector, policy or healer.

Examples (this is what's already shipped — mirror the pattern):

- Reviews, loyalty, markets, notifications, workflows, metafields, media,
  CMS — all plugins.
- The agent layer, hooks bus, settings, request lifecycle, self-improvement
  engine, safety boundary — core.

**Plugin contract:**

- Single AppConfig in `apps.py` (plus `ready()` for signal/hook wiring).
- Plugin manifest in `app.py` (name/label/version/requires/blocks/tools).
- Register in `morph/settings.py:MORPHEUS_DEFAULT_APPS`.
- Add a migration before merge — system check fails on every prod boot
  if you ship a model without one.
- Storefront integration through `StorefrontBlock(slot=...)` contributions,
  not direct template edits in `themes/`.
- Cross-plugin coupling through the `core.hooks` event bus — never import
  one plugin from another's models. Code several sibling apps need but core
  does not is *shared plugin infrastructure* at the `plugins/` package root:
  `plugins/feed_mapping.py` (channel feeds), `plugins/dropshipping/` (supplier
  apps: eligibility, address normalisation, tracking files, ship-with-tracking,
  importing a supplier product as a priced draft, the store currency),
  `plugins/partner_portal.py` + `plugins/templates/partner_portal/` (the
  storefront shell the affiliate and vendor portals share).
- **Before creating a plugin, audit for overlap**: grep
  `MORPHEUS_DEFAULT_APPS` and the existing plugin descriptions, and
  justify the boundary in the PR. One concept = one model owner —
  extending a flow means a FK/OneToOne to the owner's model (declared in
  `requires`) plus hooks, **never a parallel table**. (PR #62 shipped a
  second, incompatible `ReturnRequest` invisible to the dashboard, RMA
  numbers, and the refund service; consolidated since.)

**Landmine — a cache invalidator that deletes a prefix nothing writes is a
no-op that ONLY misbehaves in production.** `api/cache.py` keys GraphQL
responses `graphql:query:<hash>`; `core/utils/cache.py` deleted
`gql:*product*`, which nothing has ever written, so every product edit
invalidated **zero** keys and the API served stale prices until the TTL lapsed.
Dev never showed it: `delete_pattern` exists on django-redis, while dev/tests
use LocMem, which lacks it and falls through to `cache.clear()` — so
development always looked correct. The two files never import each other, so
nothing tied them together. Note the key is a hash of query+variables and says
nothing about which entities the response touched, so per-entity invalidation
is impossible by construction — clearing is necessarily broad. Guarded by
`core/tests/test_cache_invalidation.py`, which asserts the patterns actually
match a key built the way `api/cache.py` builds it.

**Landmine — registering a real tool under a fake owner hands over ownership,
and dropping the fake owner deletes the real tool.** `agent_registry` is
process-global. A test did `register_tool(products_update_status_tool,
plugin='__hygiene_test')` then `drop_plugin('__hygiene_test')` in `finally` —
which removed the REAL catalog tool for every test that ran later in the same
process, producing four "order-dependent" failures with no obvious cause. Save
and restore the prior registration (`get_tool` + `_tool_owners`) instead of
dropping. More generally: when a test mutates a process-global registry, restore
the previous *value*, never assume removal is the inverse of registration — and
restore it with **`addClassCleanup`, not a `tearDownClass` body**. unittest runs
class cleanups even when `setUpClass` raises part-way or a teardown chain breaks;
a `tearDownClass` body is simply skipped, and the mutation then leaks into every
test that runs after it in the same process. booking_marketplace's theme mixin
shipped that way in v0.68.7: after its classes ran, both `theme_registry._active_name`
and an overridden `MORPHEUS_ACTIVE_THEME` still said `montenegro`, so the storefront
suite rendered the wrong theme and 11 of its tests failed — while `storefront`
alone passed 97/97. **A suite that is green per-app can be red as a whole**; run
the two apps together before believing an ordering fix. Same for `hook_registry`:
`hook_registry.clear(event)` in a test deletes every real handler for the rest of
the process — `orders/tests/test_totals_breakdown.py` wiped tax, shipping and
promotions for every later test until v0.75.23. Save `_handlers[event]` and put it
back with `addCleanup`.

**Landmine — a guard that skips itself when its precondition is absent is
invisible, not green.** `themes/test_head_contract.py` begins
`if getattr(theme, 'head_contract', 0) < 1: self.skipTest(...)`, so it asserts
one title / one canonical / one robots / one JSON-LD per page **only for themes
that opted in**. The montenegro theme never declared `head_contract`, so the
guard had never once run against it — and it shipped three indexable URLs under
one `<title>`, a 404 carrying two `<meta name="robots">`, and zero hreflang on a
live bilingual store, all with a green suite. When a contract test gates itself
on a declaration, something must assert that the declaration EXISTS; a skip is
not a pass. (Fixed in v0.69.0: the theme signs the contract and the guard runs.)

**Landmine — `body.index('Word')` on a rendered page finds the THEME'S copy.**
A live_commerce test asserted product order via `body.index('Two') <
body.index('One')` and failed for a year — because dot_books' own marketing
prose contains *"One bold move; everything…"* 26,000 characters before the
product grid. The products were ordered correctly the whole time. Assert on a
unique marker (a slug, an id, a contribution-specific string), never a bare
display word — the same rule `test_slot_parity` already states for
`'<style' in head`.

**Landmine — a capability no role can hold denies EVERYONE, and only once
enforcement is on.** Authorization goes through one seam, `core/authz.py`
(`has_capability` / `check` / `@require_capability`), which fires
`AUTHZ_CAPABILITY_CHECK`; the `rbac` app answers from role bindings. A direct
`admin_dashboard → rbac` import would be the plugin→plugin coupling the ratchet
blocks, so core fires and the app answers — same inversion as
`PRODUCT_CALCULATE_PRICE`. **The seam fails OPEN on absence** (nothing answers →
fall back to `is_staff`): an authorization layer that failed closed when its own
answerer is missing would lock every merchant out of their dashboard. Denial is
opt-in via rbac's `enforcement_mode` (`off` | `log` | `enforce`, default
**log** = record what *would* be denied, deny nothing). **The trap:** a view
gated on a capability that is not in `rbac._DEFAULT_TEMPLATES` looks fine, tests
green, until someone switches to `enforce` — then it denies everyone but
superusers, forever, because no role grants it. (`marketing.write` was written
this way and caught before it shipped; the templates hold it now, and the
promotions pages are gated on it.)
Guarded by `core/tests/test_authz.py::CapabilityVocabularyTests`, which scans
every `@require_capability` on disk against the vocabulary. When gating a new
view, use an existing capability or add it to the templates in the same change.

**Convention — who may give a role is never judged by the enforcement mode (v0.220.0).** In `log`
mode `authz.check` passes everyone, so a grant page gated on it would let any staff member make
themselves admin before roles are switched on. `rbac/services.py:can_manage` (a superuser, or
`team.manage` held on every channel) gates the grants, the role editor and the enforcement switch in
every mode, and `may_give` refuses a role holding more than the giver does. The settings form saves
the same switch, so it asks the app first: `MorpheusPlugin.refuse_settings(changes, user)` returns why
not (an app overrides it for a value that depends on more than its schema), and every app's settings
save needs `system.write` once roles are enforced. `ensure_system_roles` adds a release's new
capabilities to the stored built-in roles; until then an existing store's admin never got one. A
would-be denial is noted once a day per person and capability; a real one always. Guarded by
`rbac/tests/`.

**Convention — a dashboard screen names what it takes, and the shell shows only that (v0.241.0).** Every
view under `/dashboard/` carries `@require_capability`, or a reason in `OPEN`
(`admin_dashboard/tests/test_role_gates.py`, which walks the live routes and every `DashboardPage`). The
menu, Cmd+K and the home page ask `core.authz.viewer(user)` (hides only under `enforce`, notes nothing):
a menu entry takes its view's own `required_capability` (`navigation.url_capability`), a KPI or
activity item names its `capability`, and one that names none is for `system.read`. Until then every
built-in role but admin was refused the home page while orders, contacts and CMS pages asked for nothing.

**Convention — an export and an erasure are whole, and a row filed under an address is theirs only once
the address is confirmed (v0.241.0).** An app that keeps something about a person has a `gdpr.py`:
`COVERS` names its models, `on_customer_export` and `on_customer_anonymise` do them, and rows are matched
with `core.privacy.theirs` (the account link, or a confirmed address on a row linked to nobody). A new
model with a customer link, an email, a phone or an IP fails `gdpr/tests/test_whole_person.py` until it is
covered or its reason is in `EXEMPT`. The erasure fires with `raise_errors=True`: one app that cannot
finish (a billing provider that refuses the cancellation) rolls everything back, and the request stays
`pending`; whatever cannot be rolled back runs last (subscriptions, priority 1000). A link the store made by
looking an address up (a lead, a synced email, a quote) proves no more than the address:
`theirs(…, link_proves=False)`. `CUSTOMER_ERASURE_BLOCKERS` names what the store still owes that needs the
person's details (an unsent order, a booking to come; gdpr's `deletion_waits`). A failed export part is only
logged, so its column names need a test with a row. Opt-out lists are kept: deleting the row is what would let
the store write again.

**Convention — one word for the merchant ("app"), one shape in the tree.**
The merchant-facing vocabulary is **Apps**, everywhere: nav, page titles,
settings category, empty states. The code matches it at every seam a plugin
author touches — manifest `app.py`, `app_registry`, `MORPHEUS_DEFAULT_APPS` /
`MORPHEUS_EXTRA_APPS` / `MORPHEUS_APPS_DIR`, and the SDK door `morpheus.app`.
**Two things deliberately still say "plugin"** and are not drift: the
directory `plugins/installed/<name>/` and the base class `MorpheusPlugin`
(exported as `Plugin`) — moving the directory would rewrite ~2,000 import
paths and both CI boundary baselines, so it is a separate, opt-in change.
`MORPHEUS_EXTRA_APPS` reads the old `MORPHEUS_EXTRA_PLUGINS` env var as a
fallback, because that name lives in the deployment environment, not the repo
— renaming the read alone would silently drop a live deployment's extra apps.

**Convention — the dashboard has one taxonomy, and an app files into it
(v0.81.0).** The sidebar is the sections in `admin_dashboard/navigation.py`, and
since v0.244.0 they are the merchant's jobs (owner, 2026-12-27): Home, Orders, Products, Customers,
Marketing, Content, Analytics, then Settings. An entry folds open to its section's first row of tabs, from
the same list (v0.247.0, owner: v0.244.0 folded nothing and it was missed), and a merged section is one line there, so the menu
never grows back to its ninety links. An app's pages are tabs of a section
(`DashboardPage(section=…, group=…)`, `tab_strip`). CRM, Vendors, Sales channels, SEO and Affiliates
are no entries: `SECTION_MERGES` files each as one tab of its section with its pages as sub-tabs, and
an app keeps writing `section='seo'` (`Tab.filed`, `filed_key`; the Apps catalogue and a guide's
`section:` marker still go by that name). Two tab levels, never a third. Linda has her pages and tabs
(`NavSection.listed=False`) and her door is the top bar (`dashboard_nav.linda`). Its
settings pages tool cards on a category (`nav='settings'`), its at-a-glance
numbers cards on a landing (`DashboardCard`). A settings tool is for setting something up; a page
staff work in (stock, translations, tracking's event log) is a tab of the section it is about, and a
form goes on the category that names what it changes (v0.216.0: General, Storefront and Sales channels
had become catch-alls; `admin_dashboard/tests/test_structure.py`). A breadcrumb starts where the menu has the page
(`context_processors.page_trail`, v0.216.0): a view's `breadcrumb_trail`, or `{% breadcrumb label url … %}`
in a template, adds only the record below it. The shell used to prefer some seventy hand-written trails,
and they named other places than the menu (`tests/test_breadcrumbs.py`). An app never adds a sidebar link,
section or category, and a shell template never links an app page — base.html
links none, because a guarded link is a second listing that drifts. Before the
hubs the sidebar carried ~100 links, and three hardcoded shell links (products'
"Improve with AI", home's "Agents" tile, the low-stock "View all") had pointed at
pages that did not exist for months: nothing tests a hardcoded link. Guarded by
`admin_dashboard/tests/test_navigation.py` (every tab and tool answers),
`test_dashboard_cards.py` (every card runs on an empty store) and the
`morpheus.W003`–`W005` checks.

**Convention — the home page starts with what waits, and a count opens exactly what it counted (v0.245.0).**
Each app answers `DASHBOARD_TODAY` with `core.today.item(...)` rows: its own count, and the address of a list
narrowed to those same records by the same function (`orders/todo.py`, the Orders list's `?todo=` and its
export). A row with nothing to do is left out, and every row needs a way to clear it: a kept refund is asked
about for 30 days, a dead webhook for 7, a review until the shop shows or hides it (`Review.moderated_at`). Linda's `store.today` reads the same list. The home page's numbers
(`DASHBOARD_KPIS`) each carry a `url`; an app's other numbers go on its own pages. Every dashboard range is whole days on
the store's clock (`_shared._resolve_date_range`), never UTC's. Guarded by `admin_dashboard/tests/test_home_today.py`.

**Convention — the dashboard has one look, and a page has one main action (v0.246.0).** The owner called the
panel small and grey (2026-12-27) and chose the look from mock-ups, so its parts are decisions, not defaults:
- Size and air come from one line, `html { font-size: 100%; --air: 1.4 }` in `shell.css`. Everything is rem and
  nothing goes under .72rem. The owner asked twice for smaller type and then for more room between things
  (2026-12-28, v0.251.0): body text is .83rem, and `--air` multiplies every padding, margin and gap, the shell's own
  (`calc(1rem * var(--air))`) and every app's Tailwind class from step 2 up (`frontend/tailwind.config.js`, which also
  sets the type steps). Steps under 2 hold a label to its field, and a control keeps its own inside. To open or close
  the panel change `--air`, never a page. Never size shell text in px, except a field's 16px on a phone (iOS zooms
  below that).
- The frame is Shopify's (owner, 2027-01-01, from drawings; v0.254.0 replaced the white page and plum): a dark bar over
  the whole window, a grey page, white cards. `.topbar` sets `color-scheme: dark`, so every token in it reads its dark
  value, and a menu opened from it takes the page's scheme back. On a wide screen the bar is `fixed` and the body makes
  room for it (`--dash-topbar-h`), so whatever sticks or fills the height subtracts that.
- `--primary` and `--brand` are the same near-black: the one main button, focus, the chosen tab, progress. Blue is a link
  in text (`--accent`) and a chart's bars and lines (`--chart-bar`). Red, amber and green only mean a state. A plain
  button's edge is `--btn-edge`; a field keeps `--border-strong` (3:1). A new token pair goes into `test_look.py`'s
  `_PAIRS` with the contrast it needs (4.5 for text, 3 for a field's edge), in both modes.
- The page sits a step behind its cards in both modes, so text written straight on the page is checked on `--bg` too, and
  a box on the page names its own background (`.dash-note` and the callouts looked muddy until they did).
- A page's head is `_page_head.html`: title, one line, ONE `btn-primary`, and the view's other actions under
  More (`head_primary`, `head_more`; one other action stays a plain button). An app's action joins `head_more`
  only while the app is on.
- A list's filters, search, Columns and order sit on the list's own card (`.list-bar`, `{% sort_menu %}`); the
  section's tabs are words on a rule and a page's filters (`.tab-list`) are chips, so the two never look alike.
  A search field has no button and names itself with `aria-label`.
- Section tabs that do not fit move into the row's More menu (`Morph.tabs` in `dashboard.js`, a `ResizeObserver`
  per row, bound as a JS property so a swapped or restored page is fitted again); the page you are on never moves.
- On a list page other apps' cards are one linked line each (`_cards.html` with `compact=1`), only when the
  card has a number; the full cards belong to a section's overview.
- A row shows Edit; what destroys or hides (Archive, Delete) is in the row's menu, still behind `data-confirm`.
- The products table is `.list-stack`: on a phone a row is the name with price and status beside it.
- Home: what waits (`core.today.item(action=)` gives the day's main job its button) beside the first
  `DASHBOARD_KPIS` number, with `sales_days` drawn under it for the window the picker shows
  (`orders/dashboard.py:_sales_days`: a bar a day up to 31 days, then a week, a month, a year; the bar today falls
  in is outlined, because it is not over). Until then the bars were always the last 14 days under a figure for
  another range.
- Linda's floating button is a round portrait; the room under every page for it is the one rule
  `body:has(#morph-assistant) #main-content`.

Since v0.256.0 every page follows it, not only the lists that were redrawn (`tests/test_vendor_assets.py`):
- A page's title and its actions stand in `.page-head`, its one line in `.page-head__sub`; a page sets no title size.
- A choice among views (a period, a status, a metric) is a `.tab` chip with `is-active`, never a button that turns black.
- A field's name is `.field-label` in sentence case (no `uppercase`), a field is `.input`, and a setting's choice is shown
  with `|option_label` ("Each parcel", not `each_parcel`).
- An empty table is one sentence on a phone (shell.css); its message sits in a single `td[colspan]`.
- The dashboard loads nothing from another host: htmx, Inter and the icons are in `static/admin_dashboard/vendor/`, built by
  `frontend/build_fonts.py`, which keeps only the glyphs `shell-icons.js` maps. A new icon name goes in that map, then rebuild.
- The text editor (241 KB) loads through `richtext/loader.js`, only on a page that has a `[data-richtext]`.

Three traps the review of this release found, each invisible in a screenshot:
- The shell's one focus ring is a `box-shadow` beside `outline: none`. A new rule that sets `box-shadow` on a
  focusable thing with equal weight (`.nav-link.active` did) removes its focus ring; give it a
  `:focus-visible` rule of its own. A ring drawn outside a row that clips (`overflow: hidden`) is drawn `inset`.
- A shell class and a Tailwind utility on one element tie, and Tailwind loads last: `.dash-page`'s padding lost
  to `py-4`, and a phone's 16px field text to `text-xs`. Outweigh the utility (`:is(input, select, textarea).input`)
  or take the utility off the element; a test that greps for the rule's text proves nothing about the page.
- A bar whose height is a percentage must not be a shrinkable flex item beside a label that cannot shrink: every
  bar over about 80% came out as tall as the tallest. `.home-bars li` is a grid with a `minmax(0, 1fr)` row.

Guarded by `admin_dashboard/tests/test_look.py` and `orders/tests/test_sales_bars.py`.

**Convention — a number is changed where it is read, and movement shows what changed (v0.250.0).** A price or a stock
count on a Products row is a `<button class="quick" data-quick="<url>">` (`quick-edit.js`, bound once on the document):
Enter saves, Escape puts it back, an arrow saves and goes on to the next row, a changed box never closes by itself, and a
saved number offers Undo. Its view answers JSON `{ok, value, text, said}` and is sent `was`, the number the row showed: when
that moved meanwhile it writes nothing and answers 409 with the new one. An answer never takes the focus from another row,
and leaving the page with a typed number asks first. Only a product with ONE price, or sold in ONE form and counted in ONE
place, gets a button; the rest link to the page that has them all, and a filled bundle shows no number of its own. inventory brings the Stock column (`PRODUCT_LIST_COLUMNS`,
`default: True` shows it before a browser has chosen columns). The top bar's New menu is `DASHBOARD_CREATE`, each app its own
entry; rarer "New …" pages stay in the search. Home's best sellers and Linda's `analytics.top_products` are one function,
`orders.reports.best_sellers`, over `counted()` orders. Movement (`motion.css`):
- `Morph.roll(el, before)` turns a figure's digits; `[data-roll="<name>"]` does it on a page load only when the figure
  differs from the last one this visit saw. The element holds plain text again afterwards, also before htmx keeps the page.
- The chosen section tab is marked by an `::after` with a `view-transition-name`, so the browser slides it. One element per
  name: a second one makes the browser drop the whole transition. A named element is painted above the page meanwhile, so
  name a thin bar, never a row behind words (the menu's white row has no name). Reduced motion needs its own `::view-transition-group(*)` rule: `*`
  does not reach it.
- A grid item's column needs `minmax(0, 1fr)`: a label wider than its bar widened the bar.
- What opens with a movement leaves with one (v0.257.0): the script still hides it at once (`hidden`, `hidePopover`,
  `close()`), and `transition: … display allow-discrete` holds the picture for a moment with `pointer-events: none`. A rule
  that matches while it is closing must not name an entrance animation, or it plays again on the way out.
Guarded by `admin_dashboard/tests/test_quick_edit.py`, `test_motion.py` and `inventory/tests/test_quick_stock.py`.

**Convention — a failure a merchant must act on goes to the bell, and a page never shows an exception (v0.248.0).**
The app where it failed calls `core.staff_alerts.tell_staff(kind, title, body, url=, subject=)`: after commit,
secrets removed, once per failure. notifications_center holds each kind's label, level (`KINDS`), who may see
it while roles are enforced (`CAPABILITIES`) and whether the daily summary lists it (`FAILURES`). STAFF_ALERT
never leaves the store: a failed webhook told to an endpoint that takes `*` would fail again, for ever. An error
in the code is no alert; the error log has its own digest. The daily summary (`notifications_center/summary.py`,
off by default) works nothing out: it asks DASHBOARD_KPIS for yesterday and `core.today.collect()` for what waits.
On a dashboard page, `except Exception as e` answers with `core.plain_errors.explain(e, 'Could not save the
region')`: a known failure in plain words, an exception class of ours in its own words, anything else "the
details are in the error log", logged there. A service that raises plain `ValueError('Choose a country.')`
passes `say=(ValueError,)`. Some thirty screens printed "duplicate key value violates unique constraint …".
Guarded by `core/tests/test_plain_errors.py` (which scans the views), `test_staff_alert_core.py`,
`notifications_center/tests/test_failures.py` and `test_daily_summary.py`.

**Convention — every app ships its own help, and most of the help is generated (v0.115.0).**
`/dashboard/help/` (release_notes) shows, per app, the guide in `plugins/installed/<app>/help.md`
next to what the running code says: its pages, settings, shop surfaces, Linda's tools there, the
events it listens to and its URL mounts. A guide links the store's pages only through markers
(`[text](page:slug)`, `settings:`, `field:`, `section:`, `app:`), resolved live, so a renamed page
renames itself and a moved one never leaves a dead link. Its one-sentence summary is the app's
sentence everywhere, the Apps catalogue too; it says only what the code does today, in plain words,
and calls the assistant Linda. A new app ships its `help.md`; a change to what staff see or do in
an app updates its guide in the same commit; a deleted app takes its guide with it, and a merge
folds the absorbed app's guide into the target's. Linda reads the same help through `help.apps` and
`help.read`, which have no scopes, so every staff role has them in every mode; a storefront agent
never gets a scope-less tool (`core/agents/base.py`). The shell asks for Help links through
`DASHBOARD_PAGE_HELP` and for menu entries through `DASHBOARD_USER_MENU`, so `base.html` links no
app. Guarded by `release_notes/tests/test_help_*.py`: a missing guide, a marker that names nothing,
a heading outside the set and developer words all fail CI.

**Convention — a category lists its subtree (v0.100.0).** "Products in Tech" means
Tech and every active category below it, by primary category or cross-listing — one
rule in `catalog/category_tree.py`, read by the category page, the shop filter, the
GraphQL `products(category:)` query, Linda's product tools and the dashboard counts.
Never filter on `category__slug` alone; a parent then shows nothing unless every
product is cross-listed by hand. Guarded by `storefront/tests/test_category_tree.py`.

**Convention — a product list is narrowed by one rule (v0.233.0).** `catalog/listing.py:narrow(qs, params)`
applies the category subtree, collection, tag, price, `attr_<slug>` values, then `LISTING_FACETS`, then the
sort, and describes the filters. The shop's product list and GraphQL's `productsConnection` (cursor pages,
`ProductListingFilter`, `facets`, `sorts`, `expandFacet` for a lazy facet) both call it; search, pagination
and how filters are shown stay with each caller. A new filter goes there, never into one door. Guarded by
`catalog/tests/test_listing.py` and `test_products_connection.py`.

**Convention — a headless shop's shopper and cart travel as two signed headers (v0.234.0).** A sign-in code is
checked by one rule, `core/auth/services.py:verify_code` (the lock after five wrong codes, the address-and-IP
window, refusing while the cache is down, recording the address as verified), for the storefront's `otp_verify`
and GraphQL's `customerVerifyCode`. GraphQL answers with a customer token (`core/auth/customer_tokens.py`, 30
days, its version in `Customer.metadata['token_version']`, which `customerSignOut` bumps), sent back as
`X-Customer-Token`; it is never issued to or accepted for staff, a superuser or an inactive account, since a token
user passes every `is_staff` check. The call fires `AUTH_SECOND_FACTOR` (any answer refuses) and sends
`user_logged_in` as `login()` would, so the sign-in log and the guest-cart merge run. `CartType.cartToken`
(`orders/cart_tokens.py`) is given only to the owner of an anonymous cart (`_ownership.owns_cart`, never a
`read:carts` reader) and opens only an anonymous cart. `csrf_exempt_for_bearer` also exempts a request carrying
either header or no session cookie (it signs nobody in), CORS allows both headers, and either header makes a
GraphQL answer `no-store`. Guarded by `core/tests/test_customer_tokens.py`,
`customers/tests/test_graphql_identity.py` and `orders/tests/test_cart_token.py`.

**Convention — a listing's extra filters come from the app that owns the data (v0.114.0).** The
storefront's product list fires `LISTING_FACETS` after its own filters; book_product answers with
genre, topic, author, format and length (`book_product/listing_facets.py`: OR inside a facet, AND
across facets, each facet's counts taken with the others applied) and its sorts. The view imports no
book code for them and a store without the book app shows no book filters. A theme renders
`listing_facets` generically (dot_books: `storefront/_listing_filters.html`); every chip comes from the
view's `filter_chips`, so removing one keeps the rest. dot_books has one search, in the header (owner,
2026-10-16): the all-books page carries an incoming `?q=` as a hidden field and a chip, never a box of
its own. A product card's book line (genre, author, formats) comes the same way (v0.114.1): core's
`{% product_card_meta %}` fires `PRODUCT_CARD_META` and book_product answers (`book_product/cards.py`),
so a theme card never loads `book_extras`. Topic and Author are `lazy` (v0.125.0): dotbooks' 340 topics
and 291 authors were 117 KB of every listing page, so the page carries the chosen ones and the
panel fetches its list from the same view with `?facet_panel=<key>` (JSON, so analytics counts no
pageview); without JavaScript it links to `/topics/` or `/authors/`. A lazy facet is left out only
when nothing in scope would fill it. Guarded by `book_product/tests/test_listing_facets.py`,
`storefront/tests/test_listing_facets_seam.py`, `themes/test_dot_books_listing_filters.py` and
`themes/test_dot_books_book_card.py`.

**Convention — one dashboard search, and every app answers it (v0.151.0).** Cmd+K
(`admin_dashboard/views_split/palette.py`) lists what the registry knows: every page and settings
tool, every app (to its settings, its first page, or its card in Apps while it is off), every field
of every settings panel (`#f-<app>-<key>`, the id both settings pages render), every email, and every guide (release_notes). Records come from
`DASHBOARD_SEARCH`: each app appends its own rows with `plugins/dashboard_search.py:add()`, so a
switched-off app's records leave with it; the shell never queries another app's model. Text kept in
Python folds case and accents and forgives one typo; a row matches each word as typed (the stores
have no unaccent). A hit names the capability its page needs and is dropped only while rbac enforces:
filtering in log mode hid every record from staff without a role, and pages deny nothing then. Until
v0.151.0 the box read the menu and six models, so an app's name, its settings, its guide and every
other app's records found nothing. Guarded by `admin_dashboard/tests/test_dashboard_search.py` and
`test_dashboard_search_records.py`, which call each handler directly (the bus swallows a FieldError)
and resolve every link. Since v0.221.0 a new model staff work with answers the search in the same
change: short columns in `fields` (any accent), long text in `text` (from three letters, listed after
the names, its passage quoted in the hit). A record with no page of its own links its list as
`?only=<pk>` (`ds.one`), and that list narrows with `ds.only(request, queryset)` before it slices. A
"New …" page is one `ds.create()`; a schema that is no app's settings (a theme's) is `ds.settings()`.
A person's own rows (chats, notifications) filter on the `user` the hook passes, and a log that grows
without end is searched 90 days back. Guarded by `test_search_everything.py`.

**Convention — a shopper's words find products by one rule (v0.238.0).** `catalog/search/fulltext.py:search(qs, query, also=)`
serves the shop's `/products/?q=`, GraphQL `products(search:)` / `productsConnection`, and `shop.search_products`: every word
must start a word of the product's folded text (case, accents, Serbian Cyrillic, `đ` as `dj`), or the SKU is the query, or the
id is in `also` (ai_assistant's meaning-based ids and book metafields on the shop page; they rank last). It annotates
`search_rank`, and `narrow` sorts by it ("Best match") unless the shopper picks another order. The words live on the product:
`search_text` everywhere, and on Postgres a weighted `search_vector` (A name and SKUs, B short description plus
`PRODUCT_SEARCH_TEXT`, which the book app answers with author, contributors, publisher and series, C description, tags,
category, variant names) with a GIN index, matched by a prefix `tsquery` (`simple` config). A save that can change them
rewrites them (`catalog/signals.py`, a variant or book save too), `on_upgrade` and the nightly `catalog.refresh_search_text`
write them all. Until v0.238.0 the shop page matched names only through ai_assistant's ranker (with it off: book metafields
and an exact SKU), `narrow` then sorted newest first, and a search with no match showed featured products. Typesense, when
configured, still decides alone; the quick-search dropdown keeps its own rule (below). Guarded by
`catalog/tests/test_full_text_search.py` (its Postgres class runs in CI's `migrations` job).

**Convention — a search suggestion is what was typed (v0.131.0).** The storefront's search
dropdown (`/api/quick-search/`, `storefront/search_suggest.py`) suggests products only when every word
starts a word of the name, then the product's text (words of 4+ letters, since shorter ones match its
HTML), author or SKU. Above them are landing pages whose names match and that have products on them:
the shop's categories and collections, plus an app's own through `SEARCH_SUGGESTIONS` (book_product:
genres, authors). The semantic ranker stays on the full results page. It finds a neighbour for any
query, so live, "dune" and "orwell" suggested the same six unrelated books, and "wat" missed every
water filter. Guarded by `storefront/tests/test_search_suggest.py` and
`book_product/tests/test_search_suggestions.py`.

**Convention — a vertical extends Product, and shopping surfaces list `shoppable()`
(v0.109.0).** booking_marketplace kept experiences in a parallel table the dashboard,
Linda's product tools, stories and search never saw. Each listing now extends a catalog
Product (`BookableService.product`, related name `booking`): Product owns name, text,
price, category, host, photos and status; the listing keeps the booking data, kept in
step through `PRODUCT_UPDATED` and `save_listing()`. An experience is
`product_type='service'`: whatever lists products to a shopper or crawler as goods
(grids, feeds, sitemaps, llms.txt, upsells, health checks, the Merchant Center push)
reads `Product.objects.shoppable()`, `CartService.add_item` refuses a service, and
`/products/<slug>/` 301s to `/bookings/<slug>/`; the dashboard and Linda's tools still see
every product. The page's head reads the Product's SEO (`seo_object` is the product), and the
editor's Basics card names no types: a `data-pt-show` list of the four older types hid an
experience's name, text and price until v0.109.2. Product text is sanitised rich HTML; the
listing keeps a plain-text copy (`products.plain_text`, which feeds, JSON-LD, llms.txt and the
host form read), the booking page renders the product's own text (`|listing_text`), and a
listing save writes text back only when it changed, or a price edit strips the formatting. The listing's copies are clipped to their columns (`products._listing_copy`): Product allows a longer name and an unlimited summary, Postgres refuses the rest, and sqlite never does. A listing save compares text with whitespace removed (`products._same_text`): a browser posts a textarea's line breaks as CRLF and drops newlines from a single-line input, so the host form's untouched text used to read as changed and flatten the product's formatting on a price edit. Three traps the review caught: a `ProductImage` deletes its file with its
row, so copy another model's photo, never share the file; seo's slug watcher rewrites its
own `auto_slug` redirects, so an app's redirect is stored under another source; and the
product editor's `_money()` defaulted to USD, so a save re-priced every EUR product.
Guarded by `booking_marketplace/tests/test_listing_products.py`,
`test_listing_seo_from_product.py`, `test_listing_text.py`, `test_experience_page_structure.py`,
`test_experience_trip_jsonld.py`, `test_apply_listing_content.py`, `catalog/tests/test_service_products.py`,
`orders/tests/test_service_products_not_sold.py` and
`admin_dashboard/tests/test_product_form_type_cards.py`.

**Convention — a travel store's country comes from its theme (v0.139.0).** booking_marketplace serves
montenegro-experience.me and croatia-experience.me; the theme names the country (`MorpheusTheme.country`,
`ME` / `HR`) and `booking_marketplace/country.py` holds each country's regions, address code, search
stop-words, page titles and the investor page's arrivals. The region fields take their choices from it
(a callable, so no migration per country), JSON-LD writes its `addressCountry`, and a page that names
the country reads it from there, never from a literal: the app said Montenegro in about 80 places,
`addressCountry: 'ME'` among them. A theme that names no country keeps Montenegro. The croatia theme
is a copy of montenegro's (owner, 2026-11-07), so a fix to one theme's templates is not in the other.
Croatian lives in `locale/hr`. Guarded by `booking_marketplace/tests/test_croatia_store.py`.
Croatia's catalogue comes from `manage.py seed_croatia` (`seed_data/croatia/`, owner 2026-11-08):
real places, hotels and events, experiences hosted by the store's own vendor, and no reviews, ratings,
"was" prices, bestseller flags, rooms or rates, since nothing could back them. A hotel with no rooms has
`price_from` 0, so a card or page that prints it must check the amount: it said "from €0.00 / night" and
offered no form. It now says "Contact for price" and `stay_book` takes a room-less enquiry. A seed fills
only empty fields, so a second run never overwrites a merchant's edit. A hotel's stars are the Ministry of
Tourism's register (mint.gov.hr), 0 where it gives none: a "special standard" hotel (Lone, the Westin) has no
star category, and 42 of the 114 first guesses were wrong. Places and experiences carry a free Wikimedia Commons
photo (CC0, public domain, CC BY, CC BY-SA), whose page names the author and licence (`photo_credit`). The
credit names the file it is for, so an uploaded photo drops it, and the seed replaces only a bundled
stand-in cover, recognised by its bytes. It deletes a replaced cover's file only once its part commits: the
first live run deleted at once, a later row failed, and 13 places rolled back to files that were gone (a
missing file is not a stand-in, so a rerun skipped them). Commons answers a burst with 429, so downloads go 2 s
apart and wait out a refusal; a public-domain photo has no `licence_url`. Guarded by
`booking_marketplace/tests/test_croatia_catalogue.py`.

**Convention — the travel store's search is one engine (v0.112.0).** `booking_marketplace/search.py`
folds text (case, accents, Serbian Cyrillic, `đ` both ways) and ranks the active listings and
places from a per-process index; `/bookings/`, `/shop/` and `/bookings/suggest/` filter in the
database first (region, the category's subtree, `services.bookable_on` for a date) and let it rank
what survives — the index never decides what is live. It rebuilds when a listing, place or category
is saved or deleted (`search.bump`, a version token in the shared cache) and at the latest after
`MAX_AGE_S`, because `QuerySet.update()` skips the signal. A typo is tried only when a word matches
nothing as typed: on the live content, allowing one for every word brought the biking tours for
"hiking". Searches fire `SEARCH_PERFORMED` like the storefront's own; a script's JSON fetch is not a
pageview (analytics counts HTML pages only). Guarded by `booking_marketplace/tests/test_search_*.py`
and `test_bookable_on.py`.

**Landmine — two lists with the same name WILL drift, and the looser one
wins where it's read.** `PROTECTED_PLUGINS` ("apps that soft-brick if
disabled") existed twice: in `core/safety.py` (gating Linda's `plugins.disable`
/ `plugins.toggle` tools) and as a frozenset inside `admin_dashboard` (gating
the merchant's toggle). They diverged — the dashboard refused
catalog/orders/payments/morpheus_brain while the AI path allowed all four, so
the *automated* path was looser than the human one, and the tool's own comment
claimed `orders` was covered when it wasn't. There is now one gate,
`core.safety.is_plugin_protected()`, read by both surfaces; an app may also
declare `protected = True` in its own manifest, and that is **one-way** — a
manifest can add protection, never remove it, because an `app.py` is
AI-editable and `core/safety.py` is in `FORBIDDEN_PATHS`. Same rule for
`system = True` (hide from the Apps catalogue). The gate also refuses an app the
active theme lists in `requires_plugins` (v0.124.0; `protection_reason` says why):
montenegro reverses `booking_marketplace:*` in its header and footer, and only theme
activation read that list, so switching the app off 500'd every page. It reads the
store's saved theme too, because each web worker loads the theme once. When you add a
classification about apps, put it on the app or in core — never a second list
in a shell. Guarded by `admin_dashboard/tests/test_disable_guards.py`
(`ProtectedAppGuardTests`, `ThemeRequirementGuardTests`).

**A plugin owns all of its own code.** Every file a feature needs — views,
URLs, templates, dashboard pages, settings panels, GraphQL, beat tasks —
lives under `plugins/installed/<name>/`. It appears *elsewhere* by
**contributing**, never by editing another layer's files:

- Storefront surface → a `StorefrontBlock(slot=...)` (or the plugin's own
  URL + template), **not** an edit to `plugins/installed/storefront/` or
  `themes/`.
- Dashboard page / nav entry / settings form → the plugin's dashboard-page,
  nav, or `contribute_settings_panel` contribution, **not** an edit to
  `plugins/installed/admin_dashboard/`.
- Behaviour inside another plugin's flow (cart total, order lifecycle) → a
  `core.hooks` subscriber, **not** an import of its models or an edit to
  its views.

**Two litmus tests:**

1. **Delete** `plugins/installed/<name>/` → the feature is gone with no
   dangling view, URL, template, or import in core, the theme, or a
   sibling plugin.
2. **Disable** the plugin (toggle it off) → *every* surface it added —
   sidebar nav entries, settings pages, storefront blocks, account tiles —
   **disappears from Morpheus OS.** A surface that survives a disable was
   hard-coded in the wrong layer. Contributed surfaces are rendered only
   while the plugin is enabled; hard-coded ones are not, which is the bug.

If adding feature X made you edit a file outside `plugins/installed/X/`,
that edit belongs back inside X as a contribution.

**Disable-test enforcement:** hardcoded plugin nav links in the dashboard
shell must sit behind `{% plugin_enabled "<plugin>" %}` so they vanish on
disable; `admin_dashboard/tests/test_disable_guards.py` fails the build if a
plugin link is added unguarded. (loyalty's `/account/points/` and the
payments settings panel — the old known debt — are now properly contributed.)

**Landmine — `deactivate()` does NOT unwind `ready()`-wired hooks; the bus
gates on active-state instead.** A runtime plugin toggle (`registry.deactivate`)
drops the plugin's *contributions* (StorefrontBlock/DashboardPage/SettingsPanel)
but deliberately leaves its `register_hook` subscriptions in place (so a
re-enable doesn't double-register them). The safety net is `core/hooks.py`:
`fire`/`filter` skip any handler whose owning plugin is inactive (ownership is
tagged via `Plugin.register_hook(..., plugin=self.name)`; the registry wires the
`is_active` predicate through `hook_registry.set_active_check`). **Consequence:**
a surface contributed through a hook (`PRODUCT_FORM_CARDS`, `DASHBOARD_KPIS`,
`ACTIVITY_FEED`, `ACCOUNT_SUMMARY_FIELDS`, …) is disable-safe *for free*. But a
shared shell (`admin_dashboard`, `storefront`, a theme) that **hard-imports an
optional plugin to render a surface** bypasses the bus entirely, so that surface
survives a disable — the ADR 0023 bug (book_product's product-form card shipped
this way; fixed by moving it to `PRODUCT_FORM_CARDS`/`PRODUCT_FORM_SAVED`).
Render an optional plugin's surface via its hook/contribution, never a
try/except import (a `try/except ImportError` guards *absence*, not *disable* —
a disabled plugin is still importable). Guarded by
`core/tests/test_hook_disable_gating.py`. The gate reads the owner a handler
was registered with, so an app's handler registered straight on
`hook_registry` carries none and keeps running: loyalty_points wired its
`ORDER_PAID` handler from `AppConfig.ready`, and points were still earned while
the app was off (until v0.197.0). Register through `self.register_hook`;
`core/tests/test_hook_owner_tags.py` fails on an untagged app handler. (bookvault — the old still-open
example — is repaid: its list column + fulfilment card + bulk action arrive
via `PRODUCT_LIST_COLUMNS` / `PRODUCT_FORM_CARDS`, guarded by
`test_disable_guards.py::ProductShellContributionGuards`.)
**Since v0.172.0 a toggle reaches every process.** Each web and Celery worker
keeps its own active set, and a toggle used to change only the worker that took
the click (Linda's tools changed none). Now every surface (the Apps page,
`plugins.toggle` / `plugins.enable` / `plugins.disable`, `manage.py morpheus
enable|disable`) calls the one writer, `plugins/services.py:set_enabled` (refuses an
unknown app; switching off a protected or system app or one something that is on
needs; switching on one whose requirements are off or that conflicts with one that is
on; and a switch the database did not save, which `activate`/`deactivate` raise
rather than log, or this worker's next reconcile undid the click it had reported). The persisted `activate`/`deactivate` store the
switch and bump `plugins:active:version`; every process's `reconcile()` (from
`PluginMiddleware` before a request is resolved, Celery's `task_prerun`, and a
60 s re-read outside tests for a lost bump) applies the stored switches with the
in-memory `_apply_active`/`_apply_inactive`, reading the switches from the primary
(a lagging replica would undo a click). Reconcile never writes a switch, never
bumps, never switches off a protected or system app, and never runs `on_disable()`:
that runs once, where the switch was flipped (also when the app's start-up failed
there: `set_enabled` passes whether the store had it on), so per-process state
belongs behind `is_active` (staff_sso's adapter asks it). One re-entrant lock per
process covers `activate`, `deactivate` and `reconcile`, and the token is marked
read only once applied: two threads starting one app would run its `ready()` twice
and its hooks would answer twice for the life of the worker. For the same reason
`hook_registry.register` swaps in a new sorted list: `list.sort` empties a list
while it runs, so a request firing that event saw no handlers. `ready()` may now run at
request time in a worker that never activated the app; when it raises, the app
stays off there, logged at ERROR, and reconcile does not retry it. A schedule an
app adds (beat) and the GraphQL schema (built once per process) still change at
the next restart; the Apps page says so, and marks an app that did not start in
the worker serving it ("Did not start").
Anything else that writes `is_enabled` flips the app store-wide within a minute:
bookvault's settings save set it to True until v0.172.0. Under tests a process
follows only when the test asks (`plugins.testing.follow_app_switches`): about
twenty tests fake a disabled app with `_active.discard` while its stored row says
on, and a request or an eager task would put it back depending on test order.
Guarded by `core/tests/test_registry_reconcile.py`.

**Convention — an app that cannot run is not started, and says why (v0.179.0).** An app's
manifest may name the Morpheus releases it runs on (`min_morpheus` / `max_morpheus`, inclusive,
a bound compares as many parts as it names, so `'0.179'` is every 0.179.x; `plugins/compat.py`).
`AppRegistry._apply_active`, the one place an app starts in a process, refuses one outside its
range or whose `requires` names an app that is missing, off or skipped itself (a requirement
whose `ready()` raised does not count: one app's crash must not take the storefront down with
it), and keeps the reason in
`app_registry.skipped` (the Apps page's "Not running", `plugins.list`'s `not_running`,
`set_enabled`'s refusal); boot and reconcile start apps through `_start_in_order`, which gives
an app waiting for its requirement another pass. Protected and system apps
(`_keeps_running`) always start, with an ERROR: the store does not work without them. Themes
load after the apps, so at boot an app the theme requires counts as protected only from the
first request's reconcile on (the deploy's migrate and beat never reconcile). An app's
`on_upgrade(previous)` runs after the deploy's migrations (`post_migrate`; `safe_migrate` boots
Django before it migrates, so never at boot), once across every process: the compare-and-swap on
`PluginConfig.installed_version` and the step share one transaction, so a raising step, or a
container killed mid-step, leaves the old version for the next deploy (writing the version first
and putting it back on failure lost the step when the put-back failed too). It reads the
recorded versions from the primary, where the swap writes (a lagging replica would hold a step
back a whole deploy), and on a new store, whose boot found no table and wrote no rows, it writes
the rows of the apps that start on, as boot would, so the first deploy runs their steps. Versions compare
with `plugins.compat.is_newer_app_version` ('1.0' is '1.0.0', '2.0.0b1' comes before '2.0.0');
a release put back records the lower version and runs nothing. A switch-off runs no
`on_disable()` for an app the registry skipped. Every
store's first v0.179.0 deploy calls it with `previous=''`. Before shipping a manifest bound,
check the live stores: an app the store needs to sell that refuses to start is an outage, and
nothing fails the boot. Guarded by `core/tests/test_plugin_manifest.py`, which also asserts
every app in the tree runs on the release it ships in.

**Landmine — a runtime toggle that refreshes the WRONG URL module is a no-op
that only misbehaves after the next restart.** `registry._refresh_urlconf`
rebuilt `plugins.urls`, but since the ADR 0022 split the root urlconf includes
`plugins.chrome_urls` + `plugins.storefront_urls` — so a runtime *disable*
never reached the live resolver (the plugin's endpoints kept serving), and
`activate()` refreshed only on first wiring and *before* `_active.add`, so a
runtime *enable* never mounted URLs either. Everything looked fine until the
process restarted with the plugin disabled — then `get_urlpatterns` skipped its
routes at import and any template still reversing one of them (dot_books'
`{% url 'seo:journal_rss' %}` in `<head>`) **500'd every storefront page**,
weeks after the toggle. Two rules: (1) rebuild the modules the root urlconf
*actually* includes, in place, on every enable **and** disable, after the
active-set changes; (2) a shell/theme must never `{% url %}` an optional
plugin's namespace — contribute the markup from the owner (seo's feed links are
a `global_head` block now) or wrap it in `{% plugin_enabled %}`. Guarded by
`core/tests/test_registry_url_disable.py::LiveResolverDisableTests` (asserts on
the LIVE resolver, not `get_urlpatterns()` output — the earlier test proved
nothing about the resolver), `OtherWorkerDisableTests` (a worker that did not take
the click rebuilds at its next request, v0.172.0) and
`storefront/tests/test_disable_safety.py`.

**Landmine — an update channel that verifies the manifest but not the bytes
is theatre.** The per-app/theme channel (`core/component_updates.py`) trusts
an entry only through the chain *signed manifest → entry `sha256` → streamed
artifact hash → member-by-member archive inspection → `tarfile` `data` filter →
marker file (`app.py`/`theme.py`) → `migrations/__init__.py` present*. Every
link fails **closed**: no checksum → refused before download; mismatch → file
deleted; a symlink, `..`, second top-level dir → archive untouched. It also
refuses to overwrite anything that ships with core (`MORPHEUS_DEFAULT_APPS` or a
git-tracked path — those are versioned by `MORPHEUS_VERSION` and would fork the
tree) and anything under `core/safety.py`'s protected paths. When extending it,
keep the order and keep it fail-closed; a mutation test that removes any single
guard must fail a test (`core/tests/test_component_updates.py`).

**Landmine — literal `{{ … }}` in display text is a TemplateSyntaxError, and
the page 500s for everyone, always.** `email_template_edit.html` documented
placeholders as `<code>{{ "{{ order.order_number }}" }}</code>`; the lexer cuts a
variable token at the FIRST `}}`, so the whole editor 500'd from 2026-06-13 to
v0.45.0 — no test rendered it, and the surrounding disable-safety test had to be
written *around* it. Wrap literal template syntax in `{% verbatim %}…{% endverbatim %}`,
and compile every changed template with `get_template()` before shipping
(sqlite tests + `manage.py check` do not catch this).

**Landmine — a new sign-in path silently bypasses MFA.** Staff second factor
(staff_mfa) hangs off the `AUTH_SECOND_FACTOR` filter, fired in
`core/auth/views.py:otp_verify` *after* email-OTP and *before* `login()`, and in
`core/auth/adapters.py:AccountAdapter.pre_login` before allauth signs anyone in
(password, code, sign-up, reset, social: allauth sends each through `pre_login`).
Until v0.123.2 only the first existed: allauth's email-and-password sign-in at
`/auth/login/` never fired the hook, so a staff member with an authenticator reached
the dashboard on the password alone. A sign-in path outside allauth and `otp_verify`
MUST itself fire the filter before `login()` (`raise_errors=True`, refusing the sign-in
if it raises; never import staff_mfa for it). staff_sso's own interposition in
`SocialAccountAdapter.pre_social_login` is defence in depth now. allauth runs `pre_login`
before its login stages: turning on mandatory email verification, a required login code,
`allauth.mfa` or headless adds stages that resume a login without it. Don't add a login
route without the gate (`staff_mfa/tests/test_password_sign_in.py`). It must also end in Django's `login()`: the sign-in log
(`core/auth/sign_ins.py`, the Contacts "Last sign-in" column) listens to
`user_logged_in`, so a route that signs people in any other way leaves no trace.
Relatedly, signing up proves nothing about the email
(`ACCOUNT_EMAIL_VERIFICATION = 'optional'`): anything that hands an account data
filed under an address — orders' guest-order linking — waits for
`CUSTOMER_EMAIL_VERIFIED` (an emailed sign-in code, or a confirmed email link),
never `CUSTOMER_REGISTERED`, or registering with someone else's email reveals their
orders and addresses.

**Landmine — the staged-writes approval exemption is gated on `Tool.supports_staging`,
not on `context['staged']` alone.** `AgentRuntime._dispatch_tool` skips the approval
gate in staged mode **only** for tools that declare `supports_staging=True`
(`core/agents/tools.py`). That flag is a contract: it means "when
`context['staged']` is set I record an `OpsProposal` instead of executing"
(the `_is_staged`/`_stage` path in `core/assistant/tools/ecommerce_writes.py` +
`metafields.set`). **Set it *only* on a tool that actually stages** — putting it on
a tool that executes directly lets that tool run under a staged routine with **zero
approval** (the S1 hole; a blanket `context['staged']` exemption once reopened it for
`catalog.delete_product`/`orders.mark_refunded`). Conversely, a `requires_approval`
tool that *does* stage but forgets the flag just double-gates (fails safe, but breaks
the staged-routine UX). Guarded by `core/agents/tests/test_staged_gate.py`.
**Linda enforces the same contract** — `core/assistant/gates.py:gate_reason`
mirrors the Worker's chain (scope → budget → deadline → approval), so the
`supports_staging` rule above applies identically to her. A staged proposal is approved by a staff member whose role allows the
change (`OpsProposal.capabilities_needed`, asked through `core.authz.check`, so it denies only
while roles are enforced), and `approve()` swaps the status in the database: of two clicks only
one goes on to apply (v0.200.0; the second used to find every change drifted and overwrite
`applied` with `failed`), and `reject()` leaves a proposal that is no longer 'proposed' as it is.

**Landmine — an LLM-supplied argument is NOT consent.** Linda's write tools take
`confirmed=True` (+ `hard_gate_ack`/`echo` on the destructive tier), and their
docstrings once claimed this meant the user had approved. It didn't: *the model*
writes those arguments, so anything Linda merely **reads** — a product
description, a log line, a customer note, a fetched page — could induce her to
set them on the first call. Consent now lives in the kernel
(`core/assistant/consent.py`): the first attempt is refused and a pending consent
is recorded against `sha256(tool + canonical args)`; it is spent only when the
**human's own next message** (a `role='user'` turn — the one thing injected
content can never be) reads affirmative, and the grant is single-use and
argument-bound. Negation always beats affirmation ("yes, but not that one"
denies; since v0.197.0 so does an amended yes: "ok except the second", "yes, only
the first"). Only the FIRST human message after the proposal answers it
(`gates.first_human_turn_after`, v0.197.0): a declined proposal used to stay
pending for its ten minutes, and the merchant's next yes, given to another
change, approved it too. **The human message must also postdate the proposal** (v0.64.0): without
that, "set the price to 20, ok?" approved itself — the first attempt is refused
and recorded, and a retry in the same turn found the turn's own "ok" waiting.
Every caller passes `human_message_at`; the edge reads it from the stored message. **Never gate a new write tool on an argument alone** — add
`requires_approval=True` and let the kernel gate it. Refused attempts are
audited, so a blocked injection leaves a trace. Guarded by
`core/assistant/tests/test_enforcement.py`.

**Landmine — moving the agent loop OUT of process moves it out of every gate,
and the switch reads like a performance choice.** Janus (the store agent; Linda
is brand only) runs its own loop in a subprocess (`core/assistant/janus_engine.py`)
and reaches the store's tools over MCP, so the in-process gates never see its
calls. A standing MCP token is authentication, not per-action human consent, and
the edge could not tell which merchant or conversation a call belonged to. Since
v0.64.0 each turn carries a **signed turn token** (`core/assistant/turn_identity.py`,
prefix `lt1.`, env `LINDA_TURN_TOKEN`, referenced from the config as
`${LINDA_TURN_TOKEN}` so nothing secret is on disk), and `/mcp/admin/v1/` runs
**the same gate chain** as the loop (`core/assistant/gates.py`) via
`agent_mcp/linda_turn.py`: Linda's scope profile (never the token's), the mode
re-resolved against the user on every call, consent spent only by the
conversation's latest `role='user'` message, and an `assistant.tool_write` audit
naming the human. The token also names the provider and model the turn is wired
to (v0.88.0), so every decision row the edge writes carries them — informational,
never a gate — and each turn is also recorded as an `AgentRun` named `linda`
(`runtime._record_run`) so Observability and the AI-Act export see her;
`core/agents/guardrails.py` skips those rows because her tokens reach the spend
cap from her replies. **Never re-add a static Linda MCP token** — its
`approved_tools` grant is the standing-consent hole. A turn token authenticates
nothing but that endpoint: `apply_bearer_user` (GraphQL) treats it as invalid.
When you change a gate, change `gates.py`; a second copy drifts and the looser one
wins. Merchant knobs (on/off, pinned provider, tool-step cap, turn time limit,
standing instructions, bundled skills, web search, answer style, tries per call, context window,
compression, memory size) live on Settings → AI →
Janus — the protected `janus` app — and core reads them only through
`core/assistant/janus_settings.py` (cross-process fresh, clamped, fail-soft to
defaults); the timeout never exceeds 300s whatever is stored, and the unset default
(240s) is `LINDA_JANUS_TIMEOUT_S` in `morph/settings.py`, not the engine constant. An option taken over from Janus desktop
is written on every turn at what Linda did before it (v0.215.0). Its terminal, code-execution,
browser, subagent, approval and private-address options stay out (a shell or a way past the gates),
and so does its service tier, which costs more than the prices the spend cap knows. The page's slug is `engine`, not `settings`:
`/dashboard/apps/<app>/settings/` is the legacy settings deep link and silently
wins the route. Remaining fences: tests point `JANUS_BIN` at a path that does not exist (`morph/settings.py`) and must never spawn a real model;
the one exception is `core/assistant/tests/conformance` (v0.171.2): the pinned Janus against a stub model on loopback and the
store's real MCP edge, run only when `JANUS_CONFORMANCE_BIN` names a Janus, by CI's `janus-conformance` job, which fails on a skip;
YOLO/`LINDA_JANUS_AUTO_APPROVE` stays **off**; the child gets an env
**allowlist** (`_child_env`), never `os.environ.copy()`, and inherits no `JANUS_*` variable
(`JANUS_MODEL`/`JANUS_PROVIDER` would override the pinned, priced model; v0.171.1). A non-zero exit is a failure even when stdout carried
partial text. **The turn limit may exceed `GUNICORN_TIMEOUT` (60s) only because the
chat streams** (v0.68.0): the subprocess waits in a thread (`iter_janus_turn`) while
the SSE generator sends `progress` every 5s and tool events from the rows the MCP
edge stores — gthread workers heartbeat on their main loop, and the steady bytes
hold Cloudflare/nginx. A caller that does not stream (the settings page's connection
test) must pass a short `timeout_s`. Everything that touches the database (settings,
hydrate, harvest) stays on the request's thread: the worker thread has its own
connection and cannot see the request's. Also from v0.68.0: the system prompt is
stable per conversation (Janus places it ahead of the transcript, so a per-message
prompt defeats the prompt cache) — page, memories and knowledge travel with the
message; the history recap is sent only when a fresh Janus session starts
(`--resume` already carries the transcript), and sessions rotate after
`SESSION_MAX_TURNS` or `SESSION_IDLE_S` so context stays bounded; token use is read
from the session row in the home's `state.db` and counts toward `spend_cap_daily`. Each Linda chat is its own conversation (`user:<pk>:chat:<id>`, v0.85.0): its own
Janus home and session, and its own consent context — an "ok" in one chat never
approves a change proposed in another. A chat id from the browser is never trusted:
`core/assistant/chats.py:owned_chat` checks the owner on every read and write; the
widget keeps its one `user:<pk>` thread. Homes idle for a week are pruned
(`janus_home.prune_idle_homes`). A message may pick its model
(`janus_providers.selectable_providers`: Janus can run it, it has a key, its model is
priced — an unpriced pick would escape the spend cap), and backups go into the
generated config as `fallback_providers` with their keys in the turn env (v0.86.0;
the key is in `janus_contract.CONFIG_KEYS`). Automations (the store's cron, v0.87.0)
run Linda as their owner from a Celery task (`agent_core/linda_automations.py`) in
`user:<pk>:auto:<id>` (listed under Chats). The worker has no web server on loopback,
so the turn reaches MCP by the store's public URL (`mcp_public`) — never by a compose
service name, which on a shared Docker network can resolve to another store. And
**an automation's conversation can never consent** (`gates.is_automation_key`): its
prompt is stored like a message, so "…ok" on a short schedule would approve the
previous run's proposal unattended; its chat takes no messages either. Linda manages
automations through `automations.*` (v0.99.0) **only from a merchant's own chat**: an
automation reads with Linda's profile as its owner, so one created by an external
agent or by another automation would read beyond that caller's grant. Schedules are
five cron fields on the store clock (`agent_core/cron.py`), 15 minutes apart at least
for Linda. Store skills live in `core/assistant/janus_skills/` and in each app's
`janus_skills/`; every turn copies those of core and of the active apps into
`<home>/store-skills/`, the one folder `skills.external_dirs` names (v0.187.0, P9:
Janus used to read the repository tree itself, which the app user can write). **Four CLI traps shipped live in v0.63.0 and each
looked fine in tests** (v0.63.1): (1) without `-t`, `janus chat` loads its
default 56-tool `janus-cli` set — terminal, `write_file`, `execute_code`, browser
— as the user that owns `/app` and can read the web process's env via `/proc`,
so the toolsets a turn loads (`janus_engine.turn_toolsets()`: store MCP server,
`skills`, `todo`, `session_search`, plus `search` and `memory` while switched on) are
the real boundary, not the env allowlist; (2) bare `--continue` resumes the newest `cli`-sourced session,
never `linda`, so every follow-up exited 1 — store the stderr `session_id:` and
`--resume` it; (3) `janus-agent` without the `[mcp]` extra has a silently inert
MCP client, so the store had zero tools; (4) provider `auto` routes to OpenRouter
whenever `OPENAI_API_KEY` exists and never sees a dashboard-stored key — pin
`--provider`/`-m` from `core.agents.provider_registry` (`_provider_wiring`).
A fifth hid longer (v0.64.1): conversation homes lived under `BASE_DIR`, and `/app`
is root-owned in the image, so **every real turn raised PermissionError** — while
the prod smoke passed, because it patched the home to a temp dir. Homes now default
to a private temp dir or `LINDA_JANUS_HOME` (never `/app/media`: publicly served,
and a home holds `state.db`). **A smoke test that patches the path under test proves
nothing about that path; smoke the unpatched call.** Also: `HOME` is set to the
conversation home, and `MAX_TOOL_TURNS` caps iterations (~7s each on prod) so a
turn answers inside the timeout instead of exploring until it is killed. Each home
also gets Linda's `SOUL.md` (Janus seeds "You are Janus Agent" otherwise) and a
`.no-bundled-skills` marker (Janus copies ~70 general-purpose skills into every
home and its prompt says she MUST load a relevant one first); the config pins
`agent.reasoning_effort` (merchant setting, default `low` — a reasoning model's
provider default is `high`) and `api_max_retries: 1`. Janus prints status lines to
stdout even under `-Q` and exits 0 on an empty reply, so `_strip_notices` removes
them and an empty or `(empty)` answer is a failure, not a blank bubble. On an empty
reply Janus prints an explainer ("⚠️ No reply: …") unless `display.turn_completion_explainer`
is off, and until v0.171.2 the merchant got that line as her answer. `janus chat -q` records
its sessions with source `cli` whatever `--source` says, so the `state.db` lookups that
filtered on `linda` never matched: a timed-out turn's tokens never reached the spend cap and
`_recover_reply` could not work (both found by the conformance suite, v0.171.2). **Janus's
background review thread silences itself with `contextlib.redirect_stdout/stderr`,
which swaps the streams for the whole process**: every 10th message or tool step
the reply and `session_id` went to /dev/null and the merchant got "no reply"
(v0.68.0, live). The config sets `memory.nudge_interval` and
`skills.creation_nudge_interval` to 0, and a clean exit with no output recovers the
reply from the home's `state.db` (`_recover_reply`).
**A turn runs to its end whoever is still watching (v0.198.0).** When the
browser left mid-turn, the stream's generator was closed and nothing read the
result: no answer, no usage, no run, no harvest. `Assistant.stream` now hands the
suspended turn to a background drain (`runtime._finish_unwatched`; inline under
tests), so never forward the turn with `yield from`, which would close it with its
reader. One turn per conversation home at a time (`flock` on
`.morpheus-turn.lock`): a second one is told Linda is still working. Janus starts
under coreutils `timeout` where the host has it, so a recycled web worker cannot
leave it running past its limit; Python waits longer than the wrapper, because
killing the wrapper would orphan Janus. Spend is the home's total over every
session in `state.db` less what was already billed (`counted` in
`janus_session.json`): it used to be one session row's change, which lost a turn
nobody counted, and everything spent on the parent session when Janus compressed
the context and went on in a new one. A store provider Janus has no name for is
refused with the reason; it used to fall to Janus's own `auto` (trap 4 above).
**Since v0.199.0 `janus_engine.py` is the turn runner and four leaves hold the rest**: `janus_binary`
(the program and its build), `janus_providers` (provider wiring), `janus_home` (the home, its config,
skills, pruning and lock) and `janus_sessions` (the session id and the `state.db` reader). Every name
still resolves on `janus_engine`, so importers did not change, but a patch on `janus_engine.<name>`
changes only what the engine itself reads: a test that replaces a helper another leaf function calls
(`_build_of` for `build_of`, `_home_usage` for `_bill`, `_default_host` for `_mcp_endpoint`) patches the
leaf, or it patches nothing and still passes.
Guarded by `core/assistant/tests/test_janus_engine.py`, `test_turn_identity.py`,
`test_turn_lifecycle.py`, `agent_mcp/tests/test_linda_turn.py` and the conformance suite.

**Convention — Linda goes down a chain of providers, and a provider that fails is asked last (v0.255.0).**
`janus_providers.provider_chain` is the one order: the model picked for the message, else the pinned or active
provider, then the ticked backups, then (janus setting `auto_fallback`, on by default, the merchant's alone) every other
provider with a key. One without a key, or that Janus cannot run, is passed over. Janus itself moves to the next
when a provider refuses a call (its `fallback_providers`); one it cannot start with (`start_failed`) is taken off and the
whole message runs again, and only while no model call was made, since a turn that reached a model may have changed the
store. `rest()` puts a 401/402/403/404 or a failed start last for ten minutes, keyed by the key and model, so a
new key is tried at once, and tells staff (`agents.provider_failed`), because a backup would otherwise hide a dead
key. A backup without a known price is left out only while a spend cap is set. The reply, its run and its price name the
provider that answered. Found on dotbooks: no credit on one provider, and no `anthropic` package in Janus's image, so no
store could run Linda on Claude; the contract imports it now. Both of our stacks make a Claude call through
`core.agents.llm.claude_message`, never with a temperature (the SDK's 1.x has no such argument, so every call had raised;
the tests called a mock). What a message carries about the store (page, facts, knowledge) goes to a Janus session once
(`_context_to_send`, which keeps the last thing said on each subject): the transcript already resends it. Guarded by
`core/assistant/tests/test_provider_chain.py`, `core/agents/tests/test_claude_message.py` and the conformance suite.

**Landmine — a Janus toolset is a bundle, and one argument of one tool can be a
shell.** Before adding a toolset to a turn, read every tool in it down to what its
arguments reach. `delegation` looks like "subagents", but `delegate_task` passes a
model-supplied `acp_command` + `acp_args` to `subprocess.Popen`
(`agent/copilot_acp_client.py`), so anything Linda reads could start a program as the
app user, who can read the web process's environment through `/proc`; it stays off
until Janus can drop those arguments. A Janus pre-tool hook is no guard for it: hooks
**fail open** by default (a crashed or slow hook lets the call through; Janus has
`on_failure: block` since cc4620c0, and Linda's display hooks say `warn`, checked by
the contract). `web` and `vision`
stay off too (a URL the model picks is an outbound channel); `search` is web_search
only. The hooks are still useful as a **display**: `pre_tool_call`/`post_tool_call`
run `core/assistant/janus_progress_hook.py`, which appends a line per step to the
home's `progress.jsonl`, and the turn streams those as `step`/`plan` events
(`core/assistant/activity.py`) — verified live before building (both hooks fire for
agent-loop tools, ~65 ms each). Since v0.102.0 the same hook also takes
`post_api_request` (the model's words before its tool calls, shown as lines between
the steps, and its token use) and `api_request_error` (HTTP status only; the provider's
text can quote a key), listed once in `activity.HOOK_EVENTS` and checked by
`janus_contract.HOOK_EVENTS`. Linda asks the merchant with `assistant.ask` (buttons
under her answer); a click is stored as the merchant's message with
`tool_name='answer'` and `gates.latest_human_turn` reads it as empty, because the
choices are the model's words. A write the edge held with `approval_required` gets an
Approve / Decline card built from the refused call's recorded arguments, never from her
text, and Approve sends plain "Yes, go ahead." (a label like "cancel" would trip the
kernel's negation). Real mid-turn `clarify` needs a callback inside the Janus process,
so it waits for a Janus change (`docs/plans/janus-interactive-chat-2026-10.md`). **Janus moves only with a Morpheus release** (v0.175.1): the Dockerfile pins one
reviewed commit (`ARG JANUS_REF`, with `JANUS_KNOWN_GOOD` as the build's fallback), the
`janus-bump` workflow proposes a new pin as a draft pull request after running the
contract and the conformance suite on it (`scripts/bump_janus.py`), and each turn's
`AgentRun.metadata` names the `janus_version` and `janus_commit` that answered
(`core/assistant/janus_runtime.py`). The store-side self-updater (a runtime install from
GitHub every 3 hours, with rollback) never ran on a release image, which pins a commit,
and is gone: nothing a turn, the dashboard or a setting can write chooses the program a
turn runs. `core/assistant/janus_contract.py` checks that each toolset holds only the
reviewed tools, that Janus still reads every config key Morpheus writes, and the env
vars, CLI options and state.db columns the integration uses; the Docker build runs it and
falls back to `JANUS_KNOWN_GOOD`. The repository comes from the Dockerfile, **never from
a setting**: Linda can write settings through her tools, and a setting that names the
code to install is remote code execution. When Morpheus starts relying on a new Janus
surface, add it to the contract in the same change (`test_janus_contract.py` fails until
you do). **Every turn writes `tools.tool_search.enabled`** (v0.176.0, the janus setting
`tool_search`, `on` by default since v0.204.0: off, the store tools' descriptions were
about 33,000 tokens of a 42,000-token call on Montenegro): Janus's own default, `auto`, sizes the context from
OpenRouter's catalogue (a fetch of up to 10 s every turn), so a turn sent all 250 tool
schemas (~140 KB) or only the search bridge depending on whether openrouter.ai answered.
`on` sends 14 (~18 KB): store tools load through `tool_search` / `tool_describe` /
`tool_call`, which reach the same edge and gates, and the hooks name the real tool; nothing
found stays loaded, and bridged calls run one after another. With it on, the prompt swaps
"your tools are already listed" for how to find one (`prompts.TOOLS_ON_REQUEST`), and the
chat shows the lookups as done steps, because Janus writes no end line for them. Each home
also says `.install_method` `docker`, which skips Janus's PyPI update check. Guarded by
`core/assistant/tests/test_janus_engine.py::AgentToolsetTests`, `test_janus_contract.py`,
`test_janus_updates.py`, `test_janus_activity.py` and the conformance suite's tool-search
tests.

**Convention — Linda's chat page and small window share one script (v0.233.1).** `core/assistant/static/assistant/chat.js` (`window.LindaChat`) holds the Markdown renderer (tables included; it escapes first and keeps code blocks aside), the typewriter, `follow(log)`, `decorate` (Copy) and `retry`; `chat.css` styles them. `follow` watches the log, so no caller scrolls: it keeps new text in view only while the reader is at the bottom and otherwise shows "Latest"; activity.js brings only a question or an approval card into view. Both chats used to carry their own renderer, and every word yanked a reader back to the bottom. "Try again" resends the failed message with its answer mark (`reply(text, {answer: isAnswer})`), and appears only after a failure: a retry on a good answer could resend a yes. There is no Stop (the turn finishes on the server anyway) and no starter questions (the owner had them removed in v0.83.3). Guarded by `core/assistant/tests/test_chat_ui.py`.

**Convention — everything in a Linda call is paid for again by the next one (v0.224.0).** A turn is
several model calls and each resends the prompt, the tool descriptions and every old result, so measure
what a call carries (the conformance suite's stub model records each request) before adding to it. What
keeps it small:
- Store answers are packed at the edge (`linda_turn.pack`): letters as they are, and a list of three or more
  records with the same fields as `{"columns", "rows"}`. Fifty products were 9,300 tokens, because Cyrillic
  went out as `\\u041a` codes that Janus escaped again. Records whose fields differ are never padded.
- `core/assistant/everyday_tools.py` names a dozen tools with their arguments in the prompt, built from their
  schemas, so an everyday question takes two calls, not four (a lookup and a description each cost one). Each
  line is in every call of every chat: add one only for what most stores ask most days. An external agent's
  prompt has none, since its token may reach none of them.
- Janus's own half of the prompt is off (v0.257.0): `agent.embedded` leaves out what only a Janus user
  needs (its docs, a `janus-agent` skill Linda has not got, the server's folders, "you are a CLI agent, no
  Markdown"), `tool_use_enforcement: false` its 1,000 tokens on shells and git for GPT and Grok, and
  `tools.tool_search.defer` (`janus_home.DEFERRED_TOOLS`) puts Janus's rarer tools behind the same search.
  `embedded` and `defer` are generic Janus switches; an older Janus ignores them and only costs more.
- A search match lists the tool's arguments, so a tool costs a search and a call, without `tool_describe`.
- A greeting was 27,500 characters on Grok and is 12,300; the conformance suite fails over 14,000. One tool
  answer is cut at 12,000 (`linda_turn.MAX_RESULT_CHARS`), and `settings.describe(about=)` reads a few settings.
- `session_search` (1,300 tokens, the longest description of all) is loaded only once the chat's home holds an
  earlier session.
- A chat whose last call read more than the janus setting `fresh_start_tokens` (20,000 since v0.255.0; 0 = never) starts a new
  session with the recap, but never while `gates.awaiting_answer` says she waits for a yes or a choice: the
  approved call must repeat the refused call's arguments, which only the session holds.

Guarded by `core/assistant/tests/test_token_diet.py`, `agent_mcp/tests/test_result_packing.py` and the
conformance suite.

**Landmine — what Janus learns lives in files a redeploy deletes, and "add a disk
volume" only fixes it on one host.** Janus writes its memory notes, the skills it
authors and its lessons under `JANUS_HOME`, a temp dir per container. Morpheus is
self-hosted anywhere and must behave the same with or without Coolify, so the durable copy
is the database (`JanusLearning`, `core/assistant/janus_learning.py`): each turn
**hydrates** the home from the DB, runs, then **harvests** only the diff — in a
`finally`, so a note saved before a timeout is kept. Four rules: (1) harvest
**merges**, because two conversations learn at once — notes entry by entry,
lessons by id, the daily journal by appended text, other files turn-wins and
delete-only-if-unchanged; a whole-file write would erase the other conversation;
(2) a hydrated `MEMORY.md` must be exactly `"\n§\n".join(entries)` — Janus treats
any file that doesn't round-trip as externally edited, backs it up, and **refuses
every later memory write**; (3) only agent-written text documents are kept —
bundled skills (`skills/.bundled_manifest`), dot-dirs, symlinks, scripts and
`state.db` never are, and more than `MAX_NEW_FILES_PER_TURN` new files in one turn
means the home was misread, so those skill files are dropped; (4) `USER.md` is
per staff member (`scope='user:<pk>'`), never shared — and Janus also journals
USER changes into the shared `memories/daily/*.md`, so harvest keeps only
`**MEMORY**` journal entries, and deleting a note on the page scrubs it from the
journal too (`recall_memory` searches the journal; v0.66.0 shipped without both). The generated config sets
`skills.guard_agent_created: true` (Janus's `auto` default leaves the skill scanner
**off** under `janus chat -q`), `inline_shell: false`, and `curator.enabled: false`
(it archives skills into a dot-dir that isn't kept). **Two memories, split on purpose
(v0.103.0):** Janus keeps its *generic* agent learning in `JanusLearning`; the *shop memory*
(`LindaMemory`, tools `memory.*`) is Morpheus's layer — facts about THIS store, injected into
every turn as "what you know about this store". Janus may `memory.recall` it freely and propose
a fact with `memory.remember`, whose write scope makes the edge save it only on the merchant's own
yes; a superadmin curates it on the dashboard. The old post-run reflection that filled it with
generic lessons and `tool_gap.*` rows is deleted, with the old learned-skills loop (`LearnedSkill`,
`skills.distill/list/record_outcome`, v0.104.0): Janus has its own skills toolset and its own
learning. The Worker is not told to write the shop memory. External agents never see it: `gates.NOT_FOR_TOKENS`
holds `memory.recall` with the writes, so no MCP server offers it to a token, and an external turn
carries none of it (until v0.171.1 the storefront cluster, `/mcp/v1/` and the admin server offered
it to any token with `system.read`, and an external turn carried the facts). Never move a
Morpheus-specific fact into Janus's store, and never fork Janus for it
(`docs/plans/janus-core-brain-2026-10.md`). **Reports and tiers (v0.105.0):** Janus records a
defect in Morpheus's own code with `reports.file` (`CodeProposal`: words, never code; no consent,
it changes and sends nothing). A superuser sends one from AI → Reports, which opens GitHub's
new-issue form in their own browser, so no store holds a token; the destination is the
`MORPHEUS_REPORTS_URL` env var, never a store setting (Janus writes settings). A merchant's turn
gets Linda's profile narrowed to their role while the store enforces roles (`gates.person_scopes`):
a scope mapped to a capability no role holds would take that work from every staff member's Janus
(`test_role_tiers.py`). An external agent's turn never reads or writes
Janus's learning (`janus_engine.learns`, v0.197.0): it runs as one shared service user, so the
store's notes reached a token with no such read, every token shared one `USER.md`, and what a
token's turn wrote was loaded into every merchant turn. Learned content can steer but never authorize — store writes still need the
merchant's own "yes" at the edge — and the merchant reviews and deletes it on
Settings → AI → Janus. Guarded by `core/assistant/tests/test_janus_learning.py`.

**Landmine — an agent that can't find the right tool doesn't say so; it explores
until it times out.** Linda's hand-picked tool list hid inventory, SEO and catalog
writes (and her scope profile hid the rest) while exposing `db.*`, `run_python` and
`platform.capabilities`; Sales/Support/Ops listed one tool because modes filtered
on scopes the read tools don't declare. Live, 5 of 11 everyday questions timed
out while she browsed internals — and an SEO question quietly spawned a background
Worker that burned 133k tokens. Now a turn's catalogue is every registered tool
inside `gates.LINDA_SCOPES` (store domains) minus shopper tools, duplicates and
internals (Developer mode only) — `agent_mcp/linda_turn.py:catalogue`. Widening
the catalogue exposed Worker tools that write **without** `requires_approval`
(their flags assume the Worker's own approval queue), so at the edge **every
write needs the merchant's yes** (`needs_consent`: approval flag, any write scope,
plus `delegate.spawn_workers` / `meta.sync_audience`). Also: the consent
fingerprint ignores the model's own `confirmed`/`hard_gate_ack`/`echo` (a yes then a
`confirmed=True` retry used to be refused again), and the prompt and skills may
name only tools in the catalogue. Guarded by
`agent_mcp/tests/test_linda_turn.py::LindaCatalogueTests` (coverage per mode,
handler-required ⊆ schema `required`, prompt/skill references resolve).

**Landmine — two plugins registering the same agent-tool NAME let load order
decide which one runs, and the loser might be the one with `requires_approval`.**
`agent_registry` was last-writer-wins on a name clash (warn + overwrite), so
`inventory.adjust_stock` resolved to agent_core's UNGATED twin instead of the
inventory plugin's `requires_approval=True` original — the MCP/Linda approval
gate silently never fired on stock writes. Tool **names are a STABLE API surface**
(API_STABILITY) and are single-owner: `register_tool` is now first-owner-wins and
RAISES under DEBUG/tests on a cross-plugin duplicate (a deliberate test swap passes
`replace=True`); the collision baseline is empty and must stay empty. When two
plugins want the same concept, one renames — `analytics.summary`/`top_products`
(order-derived) stay with **orders**; the analytics plugin's rollup pair is
`analytics.traffic_summary`/`analytics.top_viewed_products`. Guarded by
`core/agents/tests/test_registry_collisions.py`. (v0.55.0)

**Convention — a verified agent is a NAME on the order, never a permission.**
`TrustedAgentMiddleware` attaches `request.trusted_agent` from Cloudflare's
`X-Verified-Agent-*` headers (only with the proxy secret) or, since v0.90.0, from
a Web Bot Auth signature the origin verifies itself
(`agent_mcp/web_bot_auth.py`: RFC 9421 over `@authority`, Ed25519 key from the
agent's `/.well-known/http-message-signatures-directory`, `keyid` = RFC 7638
thumbprint, tag `web-bot-auth`). Both only stamp `order.metadata.agent_id`;
scopes and consent still gate every write, and a request that fails to verify
is anonymous, never refused. The one thing an anonymous request can make the
store do is fetch that directory, and `Signature-Agent` is attacker-controlled —
so it must be a quoted public https origin (no IP literal, no `localhost`, no
dotless host: on a shared Docker network `https://web` is another store's
container), the path is fixed, the body capped at 64 KB, a failed fetch is
remembered for 5 min and the whole process fetches at most 30 directories a
minute. Keep every one of those when touching it (`test_web_bot_auth.py`).

**Landmine — in the MCP scope layer, ABSENCE means wildcard, so every fail-open
default reads as full access.** `token_scopes()` treats a missing `mcp_scopes`
key as `{'*'}` (back-compat for unconfigured/legacy tokens). That one decision
turns three ordinary bugs into privilege escalations: (1) the token dashboard's
`_load_entries` dropped `mcp_scopes`/`approved_tools` on the normalise-and-resave
round-trip, so *creating or revoking any token* silently promoted every other
token to wildcard; (2) a malformed value (a hand-edited bare string, an int) hit
the same wildcard branch; (3) `apply_bearer_user` stashed scopes *after* fallible
work, so a half-failed resolution fell through to a wildcard default. Rules:
preserve the whole entry dict across a save; a present-but-garbage scope value
fails **closed** (`set()`), only a truly absent key inherits wildcard; stash
deny-first the moment a token is presented (but leave a *no-token* request
untouched, so session-staff keep the is_staff fallback). And a scope a tool
declares but that is **missing from `AVAILABLE_SCOPES`** can't be granted in the
dashboard, so the token falls back to wildcard — a subset test
(`test_scopes.py::ScopeVocabularyTests`) now asserts `{tool scopes} ⊆ vocabulary`.
Mirror rule on the GraphQL side: a Bearer token resolves to a shared
`is_staff=True` service user, so `has_scope` must authorize a token against its
OWN stashed scope set and never fall through to the is_staff shortcut (that
shortcut is for genuine session-staff, who carry no token). (v0.55.0,
`docs/plans/mcp-graphql-hardening-2026-08.md`.) The deny-first stash also lands
on a core `APIKey`, because `graphql_view` runs `apply_bearer_user` for every
Bearer token: a resolver that reads `_morph_token_scopes_graphql` itself refuses
every API key (catalog did until v0.83.5). Authorize through `has_scope`, which
checks the key's own scopes first. Since v0.87.1 every staff mutation (catalog,
inventory, orders, book_product) goes through one check,
`api.graphql_permissions.mutation_scope_error` — four copies had drifted. And a
resolver that asks `is_staff(info)` directly lets ANY valid token through,
because a token's service user is staff whatever its scopes (crm leads and
customer timelines, agent runs with full tool output, payment intents for any
order did until v0.87.3): ask `has_scope` for the surface's own scope, and add
the scope to `AVAILABLE_SCOPES` + `_CAPABILITY_FOR_SCOPE` in the same change.

**Convention — an AI shopping agent reads the shop without a token, as a shopper (v0.236.0).** While agent_mcp's
`public_storefront_mcp` is on (off by default, the merchant's alone), an anonymous `tools/call` on `/mcp/storefront/v1/`
runs only `shop.search_products` / `shop.get_product` (`catalog/shopper_tools.py`: `shoppable()`, `shopper_price`, no
price when sold by quote, no SKU, vendor, stock count or sales), and on `/mcp/cart/v1/` also the cart tools
(`servers.PUBLIC_*_TOOLS`); an anonymous `tools/list` shows just that set, and checkout keeps its token. Calls are counted
per address (`core.ratelimit.client_ip_address`, never a header read raw) or per verified agent's name. The merchant's
`products.search` / `analytics.top_products` stay on the storefront server for tokens. `shop.` is a shopper prefix, so
Linda is never offered these tools. Guarded by `agent_mcp/tests/test_public_storefront.py`. UCP's cart (v0.237.0) runs
there too under the spec's own names, `create_cart` / `get_cart` (`agentic_checkout/ucp_cart.py`, in `NOT_LINDAS` since
they carry no prefix, answered in `structuredContent` as well): the same `acp_session` cart, and its `continue_url`
(`/acp/continue/<signed id>/`) merges it into the visitor's own cart once and drops every `acp_*` key, so the agent loses
it. `/.well-known/ucp` claims `dev.ucp.shopping.cart` only while those tools resolve. Guarded by
`agentic_checkout/tests/test_ucp_cart.py`.

**Landmine — an external agent's message is stored like the merchant's, so the
consent kernel would read its "yes" as the merchant's.** Janus answers external agents
since v0.96.0 (`janus.ask`/`janus.reply`, `askJanus`/`janusTurn`; `agent_mcp/janus_door.py`).
The turn runs on Celery in `ext:<token id>:chat:<id>` as the shared `mcp-service` user,
and its turn token carries the API token as principal. On an external key
`gates.gate_reason` never consults consent: a write runs only when the token could make it
itself (Linda's profile narrowed to the token's MCP scopes; a `requires_approval` tool only
when ticked in `approved_tools`), and the edge re-reads the token on every call, so a revoke
stops the turn. A write scope is the merchant's advance yes for everyday changes, so a tool
that destroys or creates value must carry the flag: `loyalty.adjust_points` (on `crm.write`),
`reviews.delete` and `subscriptions.cancel` did not until v0.124.0, and the shop memory's writes
were open to any token (now `gates.NOT_FOR_TOKENS`). The Worker's four `delegate.*` tools joined
that set in v0.197.0: the Worker holds every merchant scope and runs the job it is handed, so a
token with `system.write` could make changes its own scopes forbid. `run_python` joined it in v0.200.0: its script bridge checks no scope for a caller that is not an agent run, so a token holding only `system.read` read orders, customers and the shop memory through it. **Never close a token gap by flagging an
everyday write:** the Worker cannot resume an approved call (a spawned Worker has no run to
attach one to), so a flagged `catalog.update_product` would silently stop every bulk job Linda
hands to Workers. Guarded by `agent_mcp/tests/test_token_writes.py`. `janus.chat` must be listed explicitly (the wildcard does not confer it, like
`acp.checkout`), and the door tools are never in `agent_registry`, so Janus cannot call
itself. Found on the way: a new token had no scope keys (a wildcard everywhere), and the
approvals checklist read the legacy read list, so it was always empty and every permissions
save wiped the grants. Guarded by `agent_mcp/tests/test_janus_door.py` and
`test_tokens_page.py`.

**Landmine — a `migrations/` dir without `__init__.py` is invisible to Django,
and ONLY production notices.** Five plugins (brand_kit, lookbook, media_3d,
rails, smart_shipping) shipped a `0001_initial.py` in a non-package directory:
`showmigrations` reported *"(no migrations)"*, `django_migrations` had zero rows,
and **their tables were never created on prod** — while every local test passed,
because Django creates tables directly (syncdb-style) for apps it believes have
no migrations. `makemigrations --check` was clean for the same reason. So the
usual gate (green tests + clean check) proves nothing here. **When adding a
plugin with models, verify `plugins/installed/<name>/migrations/__init__.py`
exists** — `for d in plugins/installed/*/migrations; do [ -f "$d/__init__.py" ]
|| echo "$d"; done` is the whole check. When repairing one, note that
never-applied migrations can be **regenerated** rather than patched forward
(check `django_migrations` first) — that avoids an `AlterField` on a PK, the
class that 503'd prod twice.

**Landmine — a settings field with no consumer is a lie, and the merchant can't
tell.** Three shipped: `maintenance_mode` (flip it, the shop stays open —
a control shaped like a safety mechanism that does nothing), brand_kit's design
tokens (the block read `tokens.*` that no view/tag/processor ever supplied, so
every palette rendered as the hardcoded default), and store identity
(`core/context_processors.py` read `STORE_NAME` from **env** while the merchant
edited a `StoreSettings` row). When adding a settings field, wire the consumer
in the **same change**, or don't add the field. The cheap check:
`grep -rn '<field_name>' --include='*.py' --include='*.html'` — if the only hit
is its own declaration, it does nothing. 78 such controls across 30 apps
were found and removed in v0.76.4 (`docs/plans/dead-settings-2026-10.md`), and
`core/tests/test_settings_keys_have_readers.py` now fails on any schema key with no
reader — so the only way to add a control is together with the code that reads it. A theme's
schema too, read by that theme's own files (v0.185.0): four themes declared brand name, tagline,
accents and a newsletter pitch nothing read, harmless only until the Theme card showed them. Guarded by
`storefront/tests/test_identity_maintenance.py` (brand_kit, the tokens example, left in v0.122.0).

**Landmine — a vertical shipped in the DEFAULT app list appears on every store,
and a default app's context processors keep running after it's "off".**
`book_product` (with `audiobooks` and the entirely book-gated `eco_impact`) sold
the first store's books, so it sits in `MORPHEUS_DEFAULT_APPS` — and a non-book
store (the Montenegro travel marketplace) then served live `/genres/`,
`/authors/`, `/series/` pages and a "Book taxonomies" dashboard page it can never
fill. A store opts OUT via `MORPHEUS_DISABLED_APPS` (Coolify env, subtracts from
the assembled list; a store that sets nothing — dotbooks — is untouched, which is
the whole point). Two rules make a disable actually clean: (1) **a default app's
context processors must be contributed via `register_context_processor`, never
listed in `settings.TEMPLATES`** — Django resolves that list at settings-import,
before the disable is known, so a hardcoded `plugins.installed.book_product.
context_processors.nav_genres` runs a removed app's code against unloaded models
on every request (the aggregator `plugins.context_processors.plugin_context`
skips inactive owners; a `settings.TEMPLATES` entry cannot); (2) **an app whose
`requires` is unmet is not started** (since v0.179.0; until then it logged at ERROR
on every boot and started anyway), so disable a required app *together with its
requirers* — here all three go as one bundle — or the Apps page shows the requirers
as "Not running" for good. Note `eco_impact`
is a "general" plugin that hard-`requires` a vertical although its whole feature
returns `None` for anything that isn't a book: a general plugin requiring a
vertical is the coupling to avoid. Guarded by
`book_product/tests/test_disable_vertical.py`. (3) **Importing a removed app's
`models` module files its models under the `plugins` app**, because Django gives
a model whose own app is not installed to the closest installed parent package.
On supernatural (no book vertical) catalog search imported
`book_product.models`, `BookProduct` joined `catalog.Product`'s relations, and
every product delete failed on the missing `plugins_bookproduct` table, which
nothing else ever queried. `PluginsConfig.get_models()` now leaves every
`plugins.installed.*` model out; guarded by `plugins/tests_uninstalled_models.py`.

**Landmine — two plugins can register the same URL, and the loser is silent.**
`get_urlpatterns` mounts in `_topo_sort` order and **first registrant wins**, so
`newsletter` beat storefront to `/newsletter/subscribe/` and `pwa` beat it to
`/sw.js` — the losing views became dead code, taking their side effects with
them (the CRM lead capture simply stopped happening, with nothing to indicate
it). Also mind `<str:token>` swallowing a sibling literal: `nps/<str:token>/`
registered before `nps/thanks/` made every NPS submit render "link expired"
(410). **Order literals before converters, and when adding a root-level route,
grep for the path first.** Recover a lost side effect on the bus (a hook the
owner fires) rather than in a view that may be shadowed.

**Landmine — never infer entitlement from a status string.** A perk gate that
reads `subscription.state in ('active','trialing')` trusts whatever wrote that
string. The storefront subscribe view wrote `'active'` with **no payment leg at
all**, so any logged-in customer could POST `/membership/subscribe/` and take
the member discount off every order forever, having paid nothing (v0.40). The
rule: gate on **evidence the money moved** — plan is free, a provider
subscription exists, or a paid invoice is on file — expressed in ONE place
(`subscriptions/membership.py:entitling_subscriptions`) that every perk surface
reads. Evidence-based gating also retroactively de-entitles rows already minted
the wrong way, with no data migration, and stops the next writer of `'active'`
from silently reopening it. The same shape applies to any future entitlement
(seats, tiers, feature flags). Guarded by
`subscriptions/tests/test_entitlement.py`.

**Landmine — a reservation needs an expiry, not just a release path.** Stock is
reserved by the fail-closed `ORDER_RESERVE_STOCK` gate and released on
`ORDER_CANCELLED` — but nothing *cancelled* an unpaid order, so an abandoned or
card-declined checkout held its units forever (a failed card only marks the
transaction FAILED). `orders.expire_pending_orders` (beat, merchant-configurable
window, `0` = off) closes the loop by cancelling stale unpaid orders, which lets
the existing subscribers do the release. **Re-check payment state under a row
lock before cancelling** — the gap between selecting and cancelling is exactly
where a late webhook lands, and cancelling a paid order is far worse than
leaving one stranded. Note the two-layer hold: a Redis cart-hold at add-to-cart
*and* the DB reservation at checkout; `create_from_cart` must `release_cart()`
once the DB reservation takes over or every completed order double-holds until
TTL. Guarded by `orders/tests/test_expire_pending.py`.

**Landmine — a hook with subscribers but no producer is invisible dead weight
(and arms a bug).** Three shipped this way: `PRODUCT_CALCULATE_PRICE` (2
subscribers, 0 callers — every merchant pricing rule silently inert),
`PAYMENT_CAPTURED` (merchant webhook fan-out + analytics subscribed, nothing
fired), and `orders.on_payment_captured`, which was *worse than dead*: the
gateways already confirm directly, so the day anyone fired the event it would
re-run a `source='pending'` transition and raise on every confirmed order. When
adding an event, wire **both ends** in the same change, and when you find a
never-fired event, decide deliberately — fire it or delete the subscriber, never
leave it armed. `grep -rn EVENT_NAME | grep -c fire` is the cheap check. The same goes for a mode nothing uses: a handler registered with `mode='async'` never ran until v0.200.0 (the Celery task looked it up by a dotted path it walked from the wrong module, and nothing in the tree registered one). The worker now finds the handler in its own registry, so an app's bound method works, and it gets the event's arguments as JSON.

**Convention — one webhook trigger (v0.113.0).** Core's `_dispatch_remote` decides when (after commit) and to whom (an endpoint's events, or `'*'`); the delivery goes through the `WEBHOOK_DELIVER` filter, which webhooks_ui answers (log, retries, dead-letter, replay), and core posts itself when nothing answers. webhooks_ui used to subscribe its own fan-out as well, so an endpoint got two POSTs in two shapes, one of them before commit. Never add a second subscriber that posts. The staff-entered URLs the server posts to or imports from (webhook endpoints, the workflow action, the OpenAI feed push, the importers) go through `core.net.outbound_request` (public hosts, no redirects); AI provider base URLs do not (a local Ollama is private by design). The check refuses a backslash, a space or a control character in the address's host part (v0.197.0): `http://127.0.0.1:8000\@example.com/` read as example.com to `urlparse` and as 127.0.0.1 to `requests`, so the check passed one host and the call reached the other. It also refuses the carrier-NAT range (100.64.0.0/10). A download that may redirect passes `max_redirects` (a plain GET only: whatever is sent goes to every hop), and each hop is then checked like the first address: catalog's `_download` (a product file named by URL) does since v0.200.0, when it stopped checking the first host by name and letting `requests` follow redirects on its own. Since v0.219.0 a failed delivery waits in its row (`next_retry_at`, the app's `retry_minutes`, up to a day) and `webhooks_ui.send_due_retries` sends it: never a Celery countdown past an hour, because Redis hands an unacknowledged task out again after its visibility timeout and the receiver gets it twice. The signature over the body is a stable surface; the timestamped one stands beside it (`core.tasks.webhook_signature_headers`). Guarded by `webhooks_ui/tests/test_one_trigger.py`, `test_delivery_contract.py` and `core/tests/test_outbound_request.py`.

**Convention — the API contract is checked, and a retried write runs once (v0.219.0).** `scripts/check_api_stability.py` compares the GraphQL schema with `docs/sdk-baseline.json`: a changed type, or a new argument old calls do not send, is a removal. `docs/API_STABILITY.md` and `HEADLESS.md` named mutations and addresses that never existed, so the guide's queries are validated against the schema (`core/tests/test_graphql_contract.py`). `api/idempotency.py` keeps a success for 24 hours per caller (Authorization header and session, hashed) and per request; a caller with neither is never remembered, since an answer may hold someone's order. A replay never reaches the view, so the middleware itself checks that the token is still valid and its scopes unchanged, keeps no read, and keeps no mutation whose own payload reports a failure. A `core.APIKey` is judged by its own scopes on `/graphql/` and `/v1/orders/` too. The REST API describes itself at `/api/schema/` (drf-spectacular, built from the viewsets, so it cannot drift), the same check holds its paths, parameters and fields (`rest`), and a list pages by `?page=` or `?cursor=` (`api/pagination.py`, v0.235.0). Guarded by `api/tests_idempotency.py`, `tests_api_key_access.py` and `tests_openapi.py`.

**Convention — a public form asks the bot check (v0.145.0).** A form a visitor can post without an account carries `{% bot_check "<kind>" %}` before its `</form>`, and its view calls `core.bot_check.passes(request, kind)` before it writes, emails or signs anyone in. Kinds: `contact` (contact, CMS forms, Do not sell), `newsletter`, `sign_in` (allauth's sign-in, sign-up and password reset, wrapped in `morph/urls.py` under their own names, plus the emailed code) and `affiliates`. The Cloudflare app answers with Turnstile for each kind its settings switch on, once both keys are set; with no answer every form passes. A script that posts a form with `fetch` sends the whole form and resets the widget after each answer (a token works once). The checkout asks for none (owner, 2026-11-08). The answer is checked as Cloudflare's Turnstile Spin wires siteverify (`cloudflare/services.py:verify_turnstile`): `success`, the widget's `action` (`turnstile_action(kind)`, rendered and checked from one function), a `hostname` the store answers on (a Spin widget allows localhost and 127.0.0.1, which production refuses), a token of at most 2,048 characters, fail closed when siteverify does not answer. Reading `success` alone let a token solved on any site sharing the widget, or for another form, pass. Guarded by `core/tests/test_bot_check.py` (every protected form in every theme carries its tag) and `cloudflare/tests/test_turnstile_forms.py`.

**Convention — a price claim needs evidence from its owner (v0.128.0).** Every save of a Product or ProductVariant that changes a price appends a `catalog.PriceHistory` row (`catalog/price_history.py`, from `post_save`), so no write path records it itself; a `QuerySet.update()` of a price skips it, and the prior price is then unprovable and left out. A sale shows the lowest price of the 30 days before the reduction (EU Omnibus) through catalog's `pdp_below_price` block, the booking page's `{% prior_price %}` and GraphQL `lowestPriorPrice`, only when the history proves it. Shipping costs on a page come from the shipping app's rates (the `shipping_rates` slot, `{% shipping_rate_cards %}`), never theme copy: dotbooks promised "$5 flat, free over $40" while no store had a single rate and checkout charged nothing for shipping. Guarded by `catalog/tests/test_price_history.py`, `shipping/tests/test_rate_cards.py` and `themes/test_shipping_claims.py`.

**Convention — text a model wrote carries a mark, and only that text (v0.133.0).** EU AI Act Art. 50: a path where a model writes text the shop publishes calls `core.agents.provenance.mark_ai_written(instance, fields, source)` with `ai_author(agent, context)` (Linda's MCP edge passes `context['source'] == 'linda'`, a Worker passes its agent); ai_content stores the mark as an `ai` metafield and publishes it (`data-ai-generated` under the description, a CreativeWork with `digitalSourceType` in the graph, the AI-Act report). A plain API-token call is never marked: a product-information system may be copying a person's text. Only the merchant clears a mark (the editor's "Written with AI" card); no agent tool can. Never put `digitalSourceType`, `creator` or `creditText` on the Product node: they are CreativeWork properties. Since v0.177.0 the same goes for translations and images. A reviewed `Translation` keeps `is_machine_translated` while its text is the AI's (a store agent's write always sets it; changing the text in the editor clears it), `overlay_translation` remembers the shown AI fields on the instance (`core.i18n.services.ai_translated`), and ai_content marks them on every page that shows one: under a product's description, at `global_below_body` for any other `seo_content_object`/`seo_object`, and in the graph (`subjectOf` → CreativeWork), while ai_content's `mark_ai_translations` is on (the default; v0.193.0: the EU's Art. 50 guidelines, C/2026/6005, count translation as standard editing, so the mark is the merchant's choice, and every reader goes through `ai_content.marks.ai_translated_fields`). A product's own mark covers its own text only: a field the page shows in a person's translation carries none (`shown_in_translation`). A view that shows a translation goes through `overlay_translation` or `overlay(..., ai_fields=)`, never `setattr`, or its AI text goes unmarked. An image whose XMP declares an IPTC AI `DigitalSourceType` keeps only that statement in its `/img/` copies (`seo/services/images.py`), which are cached as `….ai.<fmt>` and addressed with `?ai=1` from `{% seo_responsive_image %}`, and is an ImageObject with `digitalSourceType` in the Product graph. Guarded by `ai_content/tests/test_ai_text_marks.py`, `test_translation_marks.py`, `core/i18n/tests/test_ai_translated.py`, `booking_marketplace/tests/test_translation_ai_marks.py` and `seo/tests/test_image_ai_tag.py`.

**Convention — a product names who makes and answers for it from one source (v0.134.0).** EU GPSR: product_safety keeps a product's manufacturer, EU responsible person, warnings and safety-sheet link as `gpsr` metafields and shows them under the description (`pdp_below_long_description`); the graph gets `manufacturer` only, since schema.org has no property for the rest. The store's own details (the app's settings) stand in for a product sold as goods that names none, never for a service or a download, and a party comes whole from one source: a product's own manufacturer name never sits beside the store's address. A contact is linked only when it is an email or an http(s) address. Product codes stay the metafields identifiers. Guarded by `product_safety/tests/test_product_safety.py`.

**Convention — the shop makes no claim EU law bans, and the notices it owes are the official ones (v0.178.0).** Directive 2024/825 (from 27 September 2026) bans generic environmental claims and climate claims based on offsetting. seo's site audit reads every sitemap page and each translated copy it names in hreflang through `seo/services/green_claims.py` (folded text, so one list covers English, Croatian and Serbian in either script) and reports each phrase with its page; it only reports, since a book about ecology is no claim about the book. App copy passes the same matcher: eco_impact's tree add-on is a pledge, never an offset of the order, and its footprint is an estimate that names its method. The EU legal-guarantee notice is the Official Journal's artwork (Implementing Regulation (EU) 2025/1960), which may not be edited: product_safety shows it whole on goods pages when the store switches it on, its text in a fold for screen readers, never the artwork itself folded. A seeded legal page is written once, so a fact it states comes from settings at seed time and the merchant edits the page afterwards; never add a setting that pretends to change it later. cms's sanitiser strips a page body to its allowlist (no `div`, no `style`, only http(s) and mailto links), so a migration that recognises seeded text compares both sides as the sanitiser leaves them (`gdpr/0003`). Guarded by `seo/tests/test_claims_check.py`, `eco_impact/tests/test_claims_copy.py`, `product_safety/tests/test_legal_guarantee.py` and `gdpr/tests/test_accessibility_statement.py`.

**Convention — a wallet charges what its sheet showed (v0.135.0).** The cart's express buttons (payments' `cart_summary_extra` block, Stripe's Express Checkout Element) never price anything in the browser: the sheet's amount comes from `/payments/express/quote/` for the address the wallet shares, computed by the same `calculate_cart_breakdown` call `create_from_cart` makes (billing = shipping), and `/payments/express/order/` places the order only while the shown amount and delivery choice still hold, then refuses to hand over the client secret if the order's total differs. A refusal names the new amount, which the next tap shows. The order empties the cart, so a declined wallet carries on at `/checkout/payment/` (the session keys the payment step reads). A cart that needs the digital-withdrawal tick goes through the form, since a wallet sheet cannot ask for it. Checkout forms ask for eight fields up front in every theme; a tucked-away field sits in a `<details>` that is open when it holds a value, and the country is a `<select>` of codes from `country_choices()`, because zones and tax regions compare codes. Guarded by `payments/tests/test_express_checkout.py` and `themes/test_checkout_short_form.py`.

**Convention — the shop never writes an installment figure itself (v0.243.0).** With payments' `pay_over_time`
on (off by default) and Stripe able to charge, the product page and the cart carry Stripe's Payment Method
Messaging Element (`payments/pay_over_time.py`, `pay-over-time.js`). The page hands it an amount and a currency;
Stripe writes the figures and the terms, names the lenders switched on in the merchant's account (the ones the
payment step offers) and shows nothing where none applies. No list of lenders and no monthly price belongs in a
theme or a setting. A product sold by quote has no price in the page's dict, so it gets no message. Guarded by
`payments/tests/test_pay_over_time.py`.

**Convention — a checkout asks what the apps declare (v0.168.0).** A question beyond the address is a
field an app appends to `CHECKOUT_FIELDS` (`core/checkout_fields.py`: key, label, `checkbox` | `text` |
`textarea`, required, an optional link) for a setting it has switched on: orders asks for a note, a gift
message and the terms (`checkout_terms_url`, a required tick), newsletter for an unticked opt-in. Every
theme's review and one-page forms render them with `{% checkout_fields %}` above the button, the views send
the `cf_<key>` inputs as `completeOrder`'s `checkoutFields`, and the mutation keeps only declared keys,
refuses a missing required one (`CHECKOUT_FIELDS`) and stores the answers in `metadata['checkout_fields']`,
where each owner acts on its own after `ORDER_PLACED` (the note is `customer_notes`; the packing slip prints
the gift message; the terms keep their link and time). A new question never edits a theme or a view.
`allow_guest_checkout` off sends a guest to sign-in from every checkout step and `completeOrder` refuses
one (`SIGN_IN_REQUIRED`). The cart's wallet buttons step aside while a field is required or a guest cannot
order (`payments/express.py:form_only`), since a wallet sheet can neither tick a box nor sign anyone in.
ACP orders call `create_from_cart` directly and skip both. Guarded by `core/tests/test_checkout_fields.py`,
`orders/tests/test_checkout_fields.py`, `storefront/tests/test_checkout_fields.py`,
`themes/test_checkout_fields.py`, `newsletter/tests/test_checkout_opt_in.py` and
`payments/tests/test_express_form_only.py`.

**Convention — the cart and the checkout a shopper reaches are the ones that are tested (v0.238.3).**
Every theme's cart links to `/checkout/quick/`, so what a shopper needs is on that page: an app adds a row to
its order summary through the `checkout_summary_extra` slot (gift_cards: the code box; it lived only in the
three-step template, so no shopper could use a card). The summary reads `item.product.name` and `totals.*`
(`themes/test_checkout_summary.py`, every theme: the travel copies asked for fields the cart never had and
showed blank names and a blank total). A guest's cart is found at sign-in by the session's `cart_id`, never by
the session key: Django changes the key before `user_logged_in`, and the cart stayed a guest's, shown but not
orderable. "Save this info for next time" keeps the address through `customers.addresses.remember`. Guarded by
`orders/tests/test_cart_follows_sign_in.py`, `storefront/tests/test_checkout_saved_address.py` and
`gift_cards/tests/test_quick_checkout_box.py`.

**Convention — a product sold by quote has no price anywhere (v0.228.0).** (Its stored price is for staff and
`catalog.read` tokens only, in GraphQL, llms.txt, `/md/products/`, title tokens and GA4 items too, unless the app's
`show_prices` is on (v0.243.0): then those and every theme name it as a guide, still with no offer, feed row or cart.
Readers ask `core.quote_only.price_hidden`; a template writes `{% price_on_request product %}`, never the words.) The quote_requests app
answers `PRODUCT_SOLD_BY_QUOTE` (a product marked on its editor's card, or every product but services
with `sell_by_quote = all`; price never decides it, since a variable product stores 0) and
`PRODUCTS_SOLD_BY_QUOTE` for feeds. Everything else asks `core/quote_only.py`: `CartService.add_item`
and `create_from_cart` raise `SoldByQuote` (GraphQL `SOLD_BY_QUOTE`), `storefront_price` answers None,
the product page's dict loses its prices and `sold_by_quote` hides the cart form and sticky bar in
every theme ("Price on request"), `product_jsonld` drops its offers, every channel feed reads
`without_by_quote(Product.objects.shoppable())`, and GraphQL says `soldByQuote`. A draft or a quote's
own order goes through `place_order`, which does not ask. The request form (a `pdp_below_price`
block, bot check kind `quote`, five an hour per address) stores a `QuoteRequest`, makes a draft b2b
quote with the product at 0, a CRM lead, two emails, and fires `QUOTE_REQUESTED` after commit
(analytics: a `lead`; tracking: GA4 `generate_lead` from the browser only). A new card or page that
prints a price asks `{% sold_by_quote product as q %}` first. Since v0.230.0 the form can be a dialog:
the app's `form_display` (`theme`, the default, follows `MorpheusTheme.quote_form`; `inline`; `dialog`) is
read through `quote_requests/display.py:mode()`. In dialog mode the price block is a button, the app's
`global_below_body` block adds one `<dialog id="quote-dialog">` per page (with a product picker, only
while something is sold by quote), and it opens for `[data-quote-open]` and for any theme link marked
`data-quote-link`, which keeps its own `href` for a browser without scripts. `/quote-request/` answers a
GET with the same form as a page. Guarded by
`quote_requests/tests/`, `core/tests/test_quote_only.py`, `orders/tests/test_sold_by_quote.py`,
`seo/tests/test_sold_by_quote_markup.py` and `themes/test_sold_by_quote_cards.py`.

**Convention — a product page's figures are the product's own fields (v0.249.0).** The metafields app shows three
namespaces of a product, and no other: `specs` (its specifications), `box` (what comes with it) and `needs` (floor,
power, a wide door), in the order they were added, through its blocks, so no theme writes a table. Three settings
start off: `key_specs` (the first few beside the price), `compare_products` (the closest products by price in the same
category that share a specification) and `size_drawing`: an "Outside size" of `185 × 122 × 165 cm` (length, width,
height) drawn to scale beside a person or an A4 sheet. The drawing's coordinates are written in Python, because a
template localises a number and an SVG cannot read "42,5". A long text is cut at its own top-level `h2`s by
`core.utils.html.split_sections` (a section of only `h3`s with answers is a list of questions), and Hyper's product
page sets the parts beside the photos after the first (`{% description_sections %}`). A theme that offers "Request a
quote" asks `{% sells_by_quote %}` first: a shop with a price on every page has none to give. Hyper names no accessory
as a chamber's partner: the maker lists none, and an oxygen concentrator beside a soft chamber is a fire risk. A page is
never wider than the phone it is on: a grid column that holds a gallery or a rail is `minmax(0, 1fr)` (a bare `fr` is
held open by its content, and every Supernatural product page was 1,640px wide on a phone until v0.250.1), a box that
scrolls sideways is `position: relative` (a hidden `sr-only` word escapes it otherwise), and a select has a
`max-width`. The photo slider's arrows stand beside the picture, bare, never on it (owner, 2026-12-31): `.pdp-hero` is a
grid of arrow, picture, arrow, and a theme that caps it adds `2 * var(--pdp-hero-arrow, 0px)`; every press moves, the ends
join up. Hyper's photos beside the text take turns every 5 s in one frame that keeps its shape. Guarded
by `product_gallery/tests/test_browser_arrows.py`, `metafields/tests/test_product_page_lists.py`, `test_size_drawing.py`, `core/tests/test_html_sections.py`,
`themes/test_product_page_fits_a_phone.py` and `themes/test_hyper_theme.py`.

**Convention — a product's 3D view costs its page nothing until it is opened (v0.252.0).** A product carries one `.glb`
(`media_3d`, `Asset3D.glb_file`; card on the editor, Linda's `products.set_3d_model`), and every door stores it through
`media_3d/glb.py:save`, which reads the file's header and contents: a renamed or cut-off file, or one that keeps its
pictures at another address, is refused with the reason. The block in `pdp_below_gallery` writes a button and an empty
`<dialog>`; `viewer.js` imports the viewer (Google's model-viewer 4.4.0, kept in the app's `static/`, its
`sourceMappingURL` line taken out because the hashed storage would look for the map) and the model only on the first
click. A `.glb` is measured in metres, and the phone's room view shows it at that size (`ar-scale="fixed"`), so a model is
drawn to the product's real outside size. `viewer_note` is where a store says its models are simplified. A saved or
removed model drops the product's page from the edge (`EDGE_PURGE_URLS`): the page names a file that is gone, and no
product row changed to say so. A library kept under `static/**/vendor/` is left out of the Tailwind build, whose scan
read minified words as classes. The app shipped as an empty shell until then. Guarded by `media_3d/tests/test_models.py`.

**Convention — a product is sold only where its rule allows, through one seam (v0.205.0).** Public
domain is decided country by country, so a book that is free in the US may be protected in the EU.
An app answers `PRODUCT_SALE_COUNTRIES` with a `core.sale_countries.SaleRule` (`everywhere` | `only` |
`except`, ISO codes); no answer is sold everywhere. The book app answers from `BookProduct.sale_rule`
/ `sale_countries` (set by hand on the Book details card, by the product list's "Apply the
suggestion", or by Linda's `books.*` tools). Every door asks `core.sale_countries.check_line`, never
the app: `CartService.add_item` (a download, against the connection), `create_from_cart` (every
line), a draft's `convert_to_order` and `edit_order`. A line that ships is judged by its shipping
country; a download by the address country, else the stated `buyer_country` (orders declares it on
`CHECKOUT_FIELDS` as a required `country` field when a cart of downloads holds a restricted
product, so the wallet buttons step aside), and by the connection country (`core.geo.country`: `CF-IPCountry`,
else the store's own country database; a verified API client gives none; a Bearer header alone proves nothing,
and a missing country never refuses). The page stays the same for
every visitor (`pdp_below_price` block, "Sold in: …"); its script asks `/books/sale-check/<id>/`
(`private, no-store`) and disables the cart button for a blocked download. Offers carry
`eligibleRegion` / `ineligibleRegion`; an `only` with no country claims no region. The suggestion
(`book_product/sale_suggestion.py`) errs only toward "not sold": the US at 96 years from first
publication and never for a translation, life + 70 in the EEA, the UK and Switzerland, life + 80
in Spain for authors who died before 1987, every recorded contributor's death year needed (a translator nobody recorded is
invisible to it; its note says so). The bulk action writes only a complete suggestion: a recent edition
date or a translation leaves it incomplete. Guarded by
`core/tests/test_sale_countries.py`, `orders/tests/test_sale_countries.py`,
`draft_orders/tests/test_sale_countries.py`, `book_product/tests/test_sale_*.py` and
`seo/tests/test_sale_regions_markup.py`.

**Landmine — a price seam must fire on BOTH the displayed and charged price.**
`PRODUCT_CALCULATE_PRICE` is applied in exactly two places — catalog's
`shopper_price.py:shopper_price` (display) and orders' `_resolve_unit_price` (charge) — and both
go through `core/pricing.py:apply_price_filter` so validation can't drift.
Fire only one and the shopper is quoted $8 and billed $10. The helper lives in
**core** because a shared helper in either plugin would be a plugin→plugin
import. It is fail-soft in every direction (non-`Money`, negative, currency
swap → keep the original): a merchant's pricing rule is untrusted input on the
money path, and a currency swap would breach the single-currency cart invariant.
Guarded by `core/tests/test_price_filter.py`. Since v0.222.0 both ends pass the same `customer`
and `variant`: the display passed no customer, so a rule that looks at the buyer was charged and
never shown, and nine cards printed `display_price` raw. A page asks `shopper_price(product,
variant=, customer=signed_in(request))`, a card `{% storefront_price product %}`, never the column;
a feed passes no customer. Handlers run merchant rules first (50), then the company's price list
(b2b, 90), so an agreed price is the last word (b2b's `price_lists`: `off`, the default, `lowest`
or `agreed`). Signing in reprices a guest's cart lines that still hold the public price
(`reprice_for_customer`). **A `{% cache %}` around a price carries `request.user.pk` in its key**:
"You might also like" was kept 30 minutes per product, which would have shown one company's price to
every visitor. Guarded by `catalog/tests/test_shopper_price.py`,
`storefront/tests/test_customer_price_shown.py`, `orders/tests/test_customer_price_cart.py` and
`b2b/tests/test_price_lists.py`.

**Landmine — SEO markup written into a template is invisible when it's wrong.**
As of v0.46 the storefront `<head>` is a *document*, not markup: core seeds
`HeadDocument` (`core/head.py`), fires `STOREFRONT_HEAD`, and the seo app fills in
title/description/canonical/robots/OG/Twitter/hreflang/pagination/JSON-LD. A theme
calls **`{% storefront_head %}` once** and declares `head_contract = 1`; apps
contribute through `SEO_RESOLVE_PAGE` / `SEO_JSONLD_GRAPH` / `SITEMAP_URLS`
/ `SEO_ROBOTS_RULES`, never by emitting tags. Entries are **keyed**, so a second
writer replaces rather than duplicates — which is the whole point: the old
per-tag arrangement shipped two `og:type` tags on every PDP, two `WebSite` nodes
on most pages, the brand appended twice on category/collection/journal titles,
and `/search/` with **no `<title>` at all** (the theme's title lived inside the
`{% block seo %}` that page overrode to force `noindex`). None of that is visible
in a browser. Guards: `themes/test_head_contract.py` renders every page kind under
EVERY registered theme and reads the output (one title/canonical/robots/og:title, one
JSON-LD block in the whole document and it is the head's graph, none on a noindex or
non-self-canonical page, no hardcoded brand, survives a seo disable, a theme without
`head_contract` fails); until v0.164.0 it rendered only the active theme and grepped
the others for `application/ld+json`, which a `{% seo_*_jsonld %}` tag writing the
block at render time passed, and the travel themes' journal, about and contact pages
carried three such tags with "Montenegro Experience" typed in. Those 24 legacy head
tags are deleted (`docs/MIGRATING.md`, v0.164.0), and a template calling one fails the
guard; booking_marketplace's `test_head_contract_travel.py` covers the travel page
kinds under montenegro and croatia. Also `seo/tests/test_head_parity.py` (a recorded
profile of every page type; re-record deliberately and review the diff — a shrinking
profile is the bug). Corollaries:
a page title is the **clean page name**, the brand is applied at render from
settings (ADR 0007) — never append the shop name in a view; and machine endpoints
(`robots.txt`, `sitemap*.xml`, `llms.txt`, `.well-known/*`) must register with
`surface='chrome'`, or `i18n_patterns` publishes a second copy of each per
language (`/fr/robots.txt`). ADR 0036.

**Landmine — an empty page is a soft 404, and a 404 that names a URL is still a
page.** A crawl of all three stores (Oct 2026) found every real 404 correct —
and 181 of montenegro's 520 sitemap urls answering 200 + `index, follow` with
nothing on them (171 host pages counting catalog Products while the hosts'
offers live in booking_marketplace; seven empty categories; the empty
catalogue), every 404 and `noindex` page carrying a canonical, hreflang naming
itself, `og:url` and a WebPage graph, and hreflang built from the raw request
(echoing `?utm_source=` beside a canonical that dropped it). The rules, enforced
in `seo/head/builder.py` + `seo/pages/resolve.py`: an error page gets title,
description and `noindex, follow` only; a `noindex` page gets no hreflang,
prev/next or graph, and a canonical only when the canonical IS the page;
hreflang derives from the canonical; a listing reports `seo_item_count` (or a
paginator) and an empty one is `noindex, follow`; the sitemap lists a listing
only when its owner says it has items (`VENDOR_LISTING_COUNTS`, each owner's
`SITEMAP_URLS`). Same audit: ~190 storefront templates carried a
`{% block title %}` no base defines — a block no ancestor renders reads as
working code and does nothing. Guarded by `seo/tests/test_head_rules.py`,
`test_sitemap_soft404.py`, `themes/test_head_contract.py` (the 404 under every
theme, no raw ld+json/hreflang, no dead blocks) and the site audit's not-found
probe.

**Landmine — a translated URL tree whose links are plain paths is a one-page
translation, and a missing msgid fails silently.** After v0.80.0 shipped hreflang
for `/sr/`, the crawl found 106 of the 108 internal links on montenegro's Serbian
home pointing into the English tree: themes, apps and CMS copy write
`href="/bookings/"`, and only `{% url %}` adds the prefix — so a Serbian visitor
left Serbian on the first click and every Serbian page linked only to English
ones, while each page looked right on its own. `core/i18n_links.py`
(`LocalizedLinksMiddleware`, inside GZip) now rewrites `<a href>`/`<form action>`
on a prefixed page when the URL resolver says the target is a language-routed
page — relative paths AND absolute links to the same host (views build breadcrumbs
with `build_absolute_uri('/')`; the first deploy fixed only relative ones, and the
JSON-LD BreadcrumbList goes through the same `localize_url`); `<link>` tags
(hreflang alternates, manifest), chrome routes (`/auth/`, `/dashboard/`, files) and
anchors carrying `hreflang`/`lang` (a switcher's way back) are never touched. The same crawl found 520-odd strings the
montenegro theme wraps in `{% trans %}` with no Serbian entry, English written
straight into markup, `|pluralize` (an English "s"), choice labels that weren't
`gettext_lazy`, and an about page still carrying the bookshop's copy ("we don't
carry books we haven't read", "free shipping over $40"). Lazy labels must be
`str()`'d before they reach JSON (`json.dumps` cannot encode them — the amenity
`LocationFeatureSpecification`, the region breadcrumb). `makemessages` cuts
`{% trans "…\"…" %}` at the escaped quote, so measure coverage with the template
engine, not its output. Auth (`/auth/`) is deliberately outside the language tree
and stays English. Django's own `sr` catalog is Cyrillic: `|date` day and month names render "суб." and "Окт." on the Latin `/sr/` pages (the booking widget still does), so a visitor-facing date is formatted with Babel's `sr_Latn_ME` (`search_page.date_label`) and, in the browser, `Intl` with `sr-Latn-ME`.
A page also renders other apps' blocks, and until v0.190.2 the cookie banner, support chat, legal
footer, language switcher and story card wrote their English straight into the markup: `/sr/` showed
it on every page while the catalog test, which reads only the theme's and the app's templates, was
green. `SerbianPagesTests` renders each page in both languages and fails on text the two share that
is not stored content, and on any Cyrillic; text in another language carries `lang` (the switcher,
an English citation). `locale/sr` gives Django's own strings (form errors, `timesince`, language
names) in Latin. The seo app treats a prefixed path as the same page: the private-path check,
robots.txt (`Disallow: /sr/cart/` beside `/cart/`) and a redirect's target (prefixed only when it is
in the tree) ask `core.i18n_links` (`split_language_prefix`, `language_routed`), so `/sr/cart/` is no
longer `index, follow`. A prefixed chrome route (`/sr/auth/login/`) 301s to its one address, and a 404
that APPEND_SLASH turns into a 301 is not logged. Guarded by `core/tests/test_localized_links.py`,
`booking_marketplace/tests/test_serbian_catalog.py`, `seo/tests/test_language_trees.py` and
`seo/tests/test_redirects_engine.py`.

**Landmine — a machine-readable file is read for what it IMPLIES, and all of
this shipped as valid syntax.** Three defects on one live store, none visible in
a browser, none caught by the suite, all found only by crawling 346 URLs.
(1) `x-default` was built from **the current page's** canonical, so `/` declared
`/` the default and `/sr/` declared `/sr/` — two contradictory claims per
cluster, which is the same as no claim; it must name the `LANGUAGE_CODE` tree
(`seo/head/builder.py:_x_default_href`). (2) `llms.txt` wrote the `## Products`
heading *before* checking whether a row followed, so a marketplace whose 244
listings are not `catalog.Product` published **"this shop has no catalogue"** to
the AI crawlers robots.txt goes out of its way to welcome — a section opens only
once it has a row, and an owner contributes its own through `SEO_LLMS_SECTIONS`
rather than seo importing the vertical. (3) `seo/services/sitemaps.py` hardcoded
`/categories/` while `storefront/views/catalog.py` **unconditionally** 301'd it
to `/genres/`, a route only the optional `book_product` app mounts — so every
sitemap invited crawlers to a redirect, and on a non-book store to a redirect
into a 404 (the book vertical had deleted the shell's own index; both themes
still ship the orphaned `categories.html`). Rules: an annotation that *can* name
any URL must name a computed one, never "wherever I am"; never open a section
you have not filled; and the app that owns a route is the only layer that can
say whether the route belongs in the sitemap. Corollary from the same audit:
when a page renders its title twice, read the stored **content** before blaming
the template — 19 journal articles carried their own `<h1>` + byline in the body
under the one the template renders, so demoting the template heading (the
audit's own advice) would have kept the raw duplicate and dropped the styled
one. Guarded by `seo/tests/test_audit_fixes_2026_09.py`,
`storefront/tests/test_categories_index.py` and
`cms/tests/test_journal_seo.py::JournalDuplicateHeadingTests`.

**Landmine — a number rendered into an attribute is LOCALIZED, and `+` turns it
into NaN.** `data-lat="{{ place.latitude }}"` renders `42,420000` on a `/sr/` page
(`LocaleMiddleware` + `USE_L10N`), and the theme's `+m.dataset.lat` made it NaN —
every Serbian place, experience and stay map threw `Invalid LatLng (NaN, NaN)` for
weeks while the English pages worked. Pass anything JavaScript parses through
`|unlocalize` (`{% load l10n %}`). Two neighbours from the same crawl (v0.76.2):
a URL built from a *stored* value must be routable — `print_type` accepts free
text, so `/format/PDF report/` sat in the sitemap and on the PDP while the route
takes a slug (`book_product/facets.py:value_facet_url` is the one builder); and
every attribute value that looks like a path gets fetched by crawlers —
`data-src-rel="products/x.jpg"` (which nothing read) became ~13k 404s a month,
resolved against the page. Guarded by
`booking_marketplace/tests/test_map_coordinates.py`,
`seo/tests/test_sitemap_book_facets.py`, `book_product/tests/test_facet_links.py`
and `seo/tests/test_responsive_image_tag.py`.

**Landmine — a page's `<style>` placed AFTER the markup it lays out is a
layout shift you only see on a slow connection, and it is deterministic.**
dot_books' product page kept its CSS — including the rule that makes
`.pdp-grid` two columns — in a `<style>` below the content; the grid's inline
style is single-column, so once the HTML streams in chunks the details column
is laid out under the hero, off screen, then jumps up beside it when the rule
arrives: CLS 0.275 on every Lighthouse run (threshold 0.1), the same number
each time because the parse boundary is. Nothing shows locally or on a fast
link. Page CSS goes in `{% block extra_head %}`; a plugin fragment's `<style>`
precedes its markup. Diagnose with a `PerformanceObserver('layout-shift')`
in a throttled `initScript` reload and read the sources' `previousRect` →
`currentRect` — an element arriving from (0,0,0,0) was off screen, not new
(v0.77.0 blamed the hero slider's own stylesheet order and was wrong; v0.77.1
has the cause). Same page: the LCP image rendered `loading="lazy"`, and the
theme preloaded the RAW original at high priority while the hero rendered the
proxied AVIF — a preload must name exactly what the markup will request, or
be dropped. Guarded by `themes/test_pdp_images.py` and
`product_gallery/tests/test_hero_layout.py`.

**Landmine — when two tables hold the same field, "which row wins" is the wrong
question; "which value did a human choose" is the right one.** Product SEO lived
in 13 native `catalog.Product` columns *and* in the generic `SeoMeta` overlay,
and `SeoMeta` won. But `autofill_meta_for` mints a `SeoMeta` row for **every**
product on creation, seeded with the product's own **name** — so a merchant who
typed a meta title into the product form saw the storefront go on rendering the
plain name. Their edit was stored, resolved, and discarded, and every layer
looked correct in isolation. `resolve_meta` now checks `SeoMeta.auto_filled`: a
platform-generated guess loses to a value a human typed, whichever table it sits
in (`services/meta.py:stored()`, mirrored in `services/panel.py` and
`manage.py seo_backfill_meta`). **When you consolidate storage, mark what the
platform generated** — otherwise the merge silently prefers the guess. Two
corollaries that cost a release each: (1) removing a form's template block
without removing its `required=False` form fields **blanks the columns on the
next save**, because the field cleans to `''` and the old save loop assigned it
unconditionally — the template, the form fields and the save must go in one
change; (2) an **empty `FileField` is falsy but raises `ValueError` on `.url`**,
and a fail-soft card collector turns that into a feature that is simply absent,
with a 200 and nothing in the page to say why. Guarded by
`seo/tests/test_panel_contributions.py`.

**Landmine — a `*/` inside a CSS comment deletes the next rule, silently.** CSS
comments end at the first `*/`, so a note reading "the Tailwind h-*/w-* classes"
closed early, its tail became the next rule's selector, and the browser dropped
`i[data-lucide] { display:inline-flex; line-height:1; … }` — the rule that centres
every dashboard icon — from 2026-09-23 until v0.82.1: icons outside buttons and the
sidebar sat low and to the right, and nothing anywhere errored. Never write `*/`
in a comment; `core/tests/test_css_comments.py` scans every `<style>` and `.css`.

**Landmine — a fail-soft `except` does not save a Postgres transaction.**
webstories rebuilt a product's story on every save and asked the book app for an
author line; on the three stores that run without it, the `plugins_bookproduct`
query failed and was caught — but Postgres had already aborted the caller's
transaction, so the next query of any product save inside `transaction.atomic()`
(a bulk edit, an import, a script) raised `InFailedSqlTransaction`. sqlite never
aborts a transaction on a failed statement, so every test passed. A side effect
that queries (a signal receiver, a hook subscriber) runs inside its own
`with transaction.atomic():`, so a failure rolls back to its savepoint and no
further; and an optional app's data is read only after `app_registry.is_active()`
— catching its absence is not checking that it is on. The same receivers had a
second hole (v0.83.3): **a delete receiver that rebuilds a row for its parent runs
inside the parent's own cascade delete.** Deleting a product deletes its images
first, the image `post_delete` re-created the product's `WebStory`, and Postgres
rejected the whole product delete at commit on the deferred foreign key; sqlite
shows it only when the test calls `connection.check_constraints()`. Rebuild on
`transaction.on_commit`, re-read the parent and skip it if it is gone. Guarded by
`webstories/tests/test_story_signals.py` (v0.82.0, `ProductDeleteTests` v0.83.3).

**Landmine — `QuerySet.update()` and `QuerySet.delete()` skip `save()` and
`post_save`, so anything hung off them silently doesn't run.** The redirect
resolver reads a compiled ruleset out of the cache; the dashboard edited rows
with `Redirect.objects.filter(pk=…).update(…)`, which normalised nothing,
collapsed no chains, and — the part that matters — never dropped the cache, so a
merchant could edit a rule and watch the old one keep serving. Invalidation
therefore hangs off `post_save`/`post_delete` in `seo/signals.py` (which *do*
fire for a queryset delete) and every write path uses an instance `save()`.
Two more redirect rules worth keeping: a `to_path` is **staff- and
assistant-writable**, so it must be validated as site-relative before it reaches
a `Location` header (an open redirect turns the store into a phishing hop), and
`LocaleMiddleware` leaves the language prefix in `path_info`, so a rule stored as
`/old/` never fires for `/fr/old/` unless the matcher strips it. Guarded by
`seo/tests/test_redirects_engine.py`.

**Landmine — structured data is a PUBLIC CLAIM, and defaulting one is lying at
scale.** The Product offer used to carry a full `shippingDetails` +
`hasMerchantReturnPolicy` assembled inside `seo/services/jsonld.py` from
`PluginConfig` keys that **no settings screen ever wrote** (`shipping_fee_amount`,
`free_shipping_over`, `handling_days_*`, `transit_days_*`, `return_days` — none
were in `get_config_schema`). Every store therefore published the same invented
policy, and because the free-shipping threshold defaulted to the truthy string
`'0'`, **every product page on every store advertised free shipping on
everything** while the cart charged whatever the shipping app said. Two more of
the same shape: `availability` was computed by a stock query behind an ORM-only
branch, so the PDP — which renders a GraphQL dict — declared `InStock` for
sold-out items; and `aggregateRating` aggregated *all* reviews while the `Review`
nodes filtered to approved, advertising a rating built from reviews the page does
not show. The rule: **a property whose value you cannot source from the app that
owns it must be OMITTED, not defaulted.** A missing recommended property costs a
Search Console warning; an invented one is a Merchant Center policy violation and
a promise checkout will break. (Same for Open Graph: every `og:image` was declared
1200×630 until v0.83.6, square product photos included. Same for copy: the
affiliate apply page promised payouts on the 1st, a $25 carry-over — the model's
default minimum is $50 — and +10% for store credit that nothing applies; its
terms now render from the program row, v0.84.0.) Shipping and returns are contributed by their
owners now (`shipping/seo_graph.py`, `returns_portal/seo_graph.py` on
`SEO_JSONLD_GRAPH`), availability comes from `inventory.product_availability`
through the one shared vocabulary in `plugins/feed_mapping.py`, and the head
parity profile SHRANK on purpose — the one case where that is not the bug.
Guarded by `seo/tests/test_offer_claims.py`, which asserts both directions
(configured → published and matching; unconfigured → absent). **A denormalised
display column is not a source either.** booking_marketplace published
`aggregateRating` from `BookableService`/`Property.rating`+`review_count` — columns
`seed_reviews` and `create_review` both sync over *every* row, seeded or real — so
`/ai/products.json` claimed 40,733 reviews on a store whose database held 559, all
seeded, and 100 hotel ratings were a hash of the slug (Property has no review model
at all). The hotel page had already omitted it for exactly that reason; the feed
didn't. A rating is claimable only from reviews carrying evidence of a guest — the
booking `create_review` requires (`booking_marketplace/services.py:verified_reviews`)
— and the aggregate and the `Review` nodes come from that one set. Guarded by
`booking_marketplace/tests/test_ai_feed.py::AiFeedRatingClaimTests` +
`test_experience_jsonld.py`. **A default is not the merchant's answer either** (v0.146.0): `StoreSettings.store_name`
defaults to "Morpheus Store" and `core.utils.site.store_name` falls back to the same
`STORE_NAME` env default, so a structured-data fallback reads the column and skips its
default (`seo/services/jsonld.py:_store_setting`); and `store_logo_url` falls back to
the 1200×630 share image, which is no `logo`. A value Google does not read is no claim
at all: `variesBy` takes six axes, and dotbooks' `bookFormat` groups claimed none
(`seo/tests/test_structured_data_2026_11.py`). **A policy belongs to what it covers** (v0.155.1):
a return policy and shipping details go on an offer only for a product that ships, and on the
store only while it sells goods: Montenegro published a 30-day US return window for every kayak
trip. An experience is `InStock` only with an open date and only while the store takes bookings
(nothing while it takes enquiries); an unpriced listing offers nothing; `priceValidUntil` (it said
today + 365) is omitted; a theme prints the window from `return_window_days` (returns_portal's
context processor), never "30-day returns". Guarded by `booking_marketplace/tests/test_offer_claims.py`,
`seo/tests/test_offer_claims.py`, `seo/tests/test_true_claims_2026_11.py` and `themes/test_return_claims.py`.

**Landmine — an SEO gap is what the page RENDERS empty, never what one column
holds; and a collector nothing ever calls fails silently for months.**
`seo_gap` scanned columns instead of the resolved head, and got it wrong three
ways: it filtered `cms.Page` on a `meta_description` column the model has never
had (it has `excerpt` + a `metadata` JSON blob), so **107 of 107 nightly runs
raised FieldError from 2026-06-01 to v0.68.3** — after emitting the earlier gap
classes, so the job just showed red and the page gaps were never collected; it
reported a blank `Product.og_title` as debt though `og:title` renders from the
title when blank (`_helpers.py:to_html`), which is 648 of 861 live products of
permanent debt **no healer can repair**; and it read only the native description
column while `resolve_meta` prefers the `SeoMeta` overlay. Two rules: derive a
gap from the same fallback chain the `<head>` uses
(`seo/pages/resolve.py:_description_from_object`), and **call `run()` in a
test** — nothing ever had, which is the only reason a three-month-dead nightly
job stayed invisible. Guarded by
`core/self_improvement/tests/test_collectors.py::SeoGapCollectorTests`.
Same loop, v0.197.0: the analyzer cut to its 50 highest-scoring clusters and
only then skipped the ones that already had an open recommendation, so a store
with 50 standing gaps never got a recommendation for anything new. Filter
first, then cut (`recommend._standing_down`); a rejected recommendation stands
down for good, and after the first failed model call the rest of the run writes
plain advisories (`test_analyzer_backlog.py`).

**Landmine — a deferred djmoney field raises `KeyError`, which `getattr`'s
default does NOT catch, and one unguarded read can cost a whole node.** A view
that loads a product with `.only()` leaves the unselected columns absent;
touching one raises `KeyError` out of djmoney, not `AttributeError`, so
`getattr(product, 'compare_at_price', None)` **raises**. The PDP defers both
`price` and `compare_at_price`. A single unguarded read inside `product_jsonld`
therefore raised, the graph's per-node guard caught it, and the product page
shipped with **no Product node at all** — a total loss of the page's structured
data, behind a 200 and nothing above debug in the logs. Read money fields
through `_safe_field` (checks `get_deferred_fields()` first, then catches), and
remember the general shape: a fail-soft wrapper turns "this raised" into "this
feature is silently absent", so the guard has to be inside, not outside. This
has now bitten `price` (v0.46), `compare_at_price` (v0.49), and the
SeoTemplate token reader (v0.54.1 — the pattern silently skipped every live
PDP while every ORM-loaded test stayed green, because only the real view uses
`.only()`; test the deferred load). Guarded by
`seo/tests/test_product_markup.py::DeferredFieldTests` +
`test_templates_engine.py::GrammarTests::test_deferred_money_fields…`.

**Landmine — django-money wraps `objects` itself, after Django has copied it,
and a second wrapping crashes once the model cache is refreshed.** django-money
wraps the `objects` manager of every model with a MoneyField on `class_prepared`
(so `price=Money(10, 'EUR')` matches the amount and the currency), but
`ModelBase._prepare` has already copied the manager Django hands out, so a
custom `objects` stays unwrapped until the model cache is refreshed. v0.109.0
wrapped `Product.objects` with `money_manager()` by hand, which left two
wrappings. Creating a model class after start-up refreshes the cache
(`apps.register_model` → `clear_cache`; on a store without the book app, the
first import of `book_product.models`), and from then on both were live. Django
6.1 filters a related manager's queryset in place, so each filter stacked one
wrapper per wrapping, and the third raised `'function' object has no attribute
'__self__'`. The storefront's sitemap contribution failed on Supernatural and
Irving for four days, and their sitemaps left out the shop's index and content
pages (`/products/`, `/about/`, `/journal/`, …; v0.115.1). A custom `objects` on a money model gets no `money_manager()`;
instead `Model._meta._expire_cache(reverse=False)` runs after the class. A
refreshed cache is a second process state: test it, and test start-up in a fresh
interpreter. Guarded by `catalog/tests/test_product_manager.py`.

**Landmine — a canonical that echoes a query parameter the view never read
mints one indexable page per value, forever.** Two independent causes produced
the identical live symptom on `?page=N`: Django's paginator **clamps** an
out-of-range number back to page 1 (so every paginated listing served page 1
under any number past the end), and a listing with **no paginator at all**
ignored `?page=` entirely while the canonical echoed it anyway. Both answered
`200` with page 1's products under a canonical naming *itself* — an unbounded
family of duplicates, one per integer, each claiming to be the original.
`/shop/?page=999` was doing the second on prod, which is why no view-level fix
could have reached it: `booking_marketplace` owns that route and never
paginated. So the rule is at the canonical layer — `?page=` is trusted only when
a real paginator (`SeoPage.page_obj` with a `.number`) says so — *and* at the
view layer (`storefront/views/catalog.py:_paginate` 404s out of range; only the
storefront paginates anywhere in the tree). The corollary is general: **before
reflecting a request parameter into a canonical, confirm the view acted on it.**
Also here: never emit `noindex` together with a canonical naming a *different*
URL — a facet page saying "don't index me" while pointing at its category is two
claims about two URLs, and the no-index can carry to the target and take the
category with it. `seo/rules/params.py` keeps no-indexed parameters in their own
canonical for exactly that reason; policy is one `IndexRule` row per parameter
(`consolidate` | `noindex` | `allowlist` | `block`, `param*` wildcards), compiled
and cached, invalidated on write. `page` is reserved and takes no rule.
Guarded by `seo/tests/test_index_rules.py` + `test_pagination_policy.py`.

**Landmine — a consent banner that nothing reads is a banner, not consent; and
a theme that skips a global slot ships without the banner at all.** Until
v0.91.0 the consent app recorded a per-category decision that only the `tracking`
(GTM) app read: the seven ad-pixel blocks and the analytics beacon loaded on
every page whatever the visitor chose. The decision now travels on every
template context as `consent` (`consent/context_processors.py`, contributed via
`register_context_processor`, so it vanishes with the app): an ad pixel renders
inside `{% if not consent.managed or consent.marketing %}`, the beacon on
`consent.analytics` — `managed` is the GDPR master switch, so a store that runs
no consent keeps its tags, and a block that forgets the gate fails
`consent/tests/test_gating.py`. `Sec-GPC: 1` counts as a refusal of everything
non-essential until the visitor chooses otherwise. Same audit: the montenegro
theme's base emitted none of `global_head` / `global_below_body` /
`footer_legal` / `footer_extra` — a live bilingual store with no cookie banner,
beacon, PWA, chat or GDPR footer links — and `core/tests/test_slot_parity.py`
checks only the ACTIVE theme (dot_books under test). Every theme base and the
storefront fallback must emit all four; guarded by `themes/test_global_slots.py`. Since v0.113.0 the server-side sends obey it too: the conversion APIs, GA4 Measurement Protocol, the Google Ads purchase tag and `meta.sync_audience` ask `core/consent.py:allowed()`, which reads the shopper's choice stamped on the order at checkout (`metadata['consent']` — a payment webhook has no visitor to ask), else the request, else the store, and refuses without evidence on a store that manages consent. The consent app answers through `CONSENT_DECISION` / `CONSENT_MARKETING_CUSTOMERS`, so core imports nothing; the tracking app's second banner is gone. Guarded by `consent/tests/test_server_side_consent.py`, `plugins/tests_capi_consent.py` and `tracking/tests/test_consent_gate.py`.

**Landmine — an analytics tag that loads is not an analytics tag that measures.**
Until v0.127.0 no store ran GA4 in the browser: three themes called the GTM tags and
montenegro never did (a container was set, none was on its pages), a measurement ID
alone loaded nothing (only GTM was ever loaded), and a container that did load stayed
on Consent Mode's denied defaults after the visitor accepted, because nothing sent the
update. Every Measurement Protocol hit also carried a client_id the server made up, so
in GA4 each purchase was a new user with no traffic source. Now the tracking app
contributes the tags to `global_head` / `global_below_body` (themes call nothing),
loads gtag.js when no container is set, sends `consent update` from the visitor's
choice, reads `_ga` / `_ga_<stream>` for every server hit and stamps them on the order
(`metadata['ga']`) for the payment webhook. A page rendered for a consent choice is
never edge-cached (`morpheus_consent` is a private cookie). Both cache layers ask one rule,
`core.storefront_cache.may_be_public` (v0.197.0): the outer one, which applies the header saved
under Settings → Caching, checked no cookie, so on a store that saved that page a cart, a checkout
step and any page served to a visitor with a session or consent cookie went out `public`. A product page or listing
hands the tags a GraphQL dict whose price is `{amount, currency}`: the first live
`view_item` said 0 USD for an $8 book until v0.127.1, because the test passed a number.
Guarded by `tracking/tests/test_browser_tags.py` and `test_server_identity.py`.
**The store's own numbers have the same trap (v0.156.0).** Montenegro's pages are edge-cached, so a
pageview recorded by the server missed most of them; "sessions" were two-year cookies, and every
event without consent counted as one more; conversion could pass 100 %; "today" ended at midnight
UTC; the banner's reload named the store as every consented visit's referrer. Now a pageview is
`analytics/hit.js`, which analytics' middleware writes before `</body>` of a 200 HTML page (never a
crawler's, never staff's, never while the app is off) and the beacon records; a visit is a visitor's
events with no 30-minute gap (`services.visits_and_visitors`, rolled hourly on the store's clock,
`day_bounds`); conversion is purchases by counted visitors over their visits. A purchase finds its
visit from the shopper's request (`core.errors.context.current_request`, never in `/dashboard/` or for
staff) and stamps
`order.metadata['analytics']`, so a webhook's later event joins that visit. The banner posts the
landing page and referrer; consent keeps them in a signed two-minute cookie (`core.consent.entry`)
that analytics and the GA4 tag read once. Cookieless counting (`cookieless_visits`, off) keys a
visitor by a daily salt in the cache, never beside a customer or on an event about an order (a
guest's order holds their email and address). Guarded by
`analytics/tests/test_true_numbers.py`, `consent/tests/test_entry_carry.py` and
`tracking/tests/test_entry_referrer.py`.

**Landmine — product text is rich HTML; anywhere but the PDP it must become
plain text first, never be sliced raw.** Web Stories cut `short_description`
(`<p><span>…`) to 160 characters and printed it escaped: `&lt;p&gt;` on screen
in 10 of Irving's 11 stories and on dotbooks and supernatural, in captions, alt
text and the meta description (v0.93.0). A slice can also end inside a tag or an
entity. Use `webstories.services.extract` / `plain_text` / `clip` (paragraphs and
list items kept apart, cut at a sentence or word) or `strip_tags` + unescape, and
clean again at render time when the text was stored by older code. Guarded by
`webstories/tests/test_story_text.py` + `test_story_render.py`.

**Landmine — a file you sell is not media.** `/media/` is public, and catalog's
`digital_file` lives under `digital/` there: until v0.101.0 anyone could download
dotbooks' paid PDFs, and the flipbook preview printed each file's address in its
page. `core/media.py:serve_media` now answers `digital/` to staff only; a buyer
gets the file through a `digital_products` download token, and the preview is a
PDF of the first pages built on the server. Never put a sold file's `.url` in a
storefront page. Every answer under a private prefix is `private, no-store`
(v0.197.0): a staff download had no `Cache-Control`, and a CDN in front of
`/media/` caches a PDF by its extension. Guarded by `flipbook/tests/test_private_source.py`.

**Convention — a digital line delivers itself, and the buyer's Library lists it (v0.148.0).**
One rule, `digital_products/library.py:is_delivered`: a digital line (variant type `digital` or
`audiobook`, or product type `digital`) is delivered when its order is paid, placed with an offline
gateway (`orders/offline.py:offline_gateways`: cash on delivery, bank transfer; owner, 2026-11-09), or
fulfilled or shipped, and never while its card is only held or the hold was given back (v0.155.0);
it never waits for a shipment, and a dashboard order with nothing that ships
offers no fulfilment (dotbooks' owner delivered a PDF by "shipping" it). Cash on delivery is never
offered for a cart with a line that does not ship (owner, 2026-11-11, v0.152.1): a gateway with
`paid_on_delivery` drops out of `enabled_gateways(ships=False)`, the picker asks with the cart's lines
(`CHECKOUT_GATEWAYS`, `ships=`) and `routing.create_payment_intent_for` with the order's
(`orders.services.line_ships`, the one rule checkout's address step reads). The file comes from
`DIGITAL_DELIVERY_FILE` (variant, product, then the app that owns the edition: audiobooks answers
with its narration) and the order pages show it through `{% order_line_delivery %}`
(`ORDER_LINE_DELIVERY`), so a theme imports no app. The thank-you page links no file (owner,
2026-11-14): its view sets `delivery_surface='receipt'` and the answer names where the file is (the
email, the Library), so no theme can print the link there. `/account/downloads/` is the Library;
`/account/library/<line>/file/` serves the buyer's own file through its storage, never a disk
path (tests run on InMemoryStorage), with byte ranges for the player. Audiobook narration
(`audiobooks/services.py`) runs in resumable slices under the 5-minute task limit, each slice
narrating at least one piece, and reads only the book's PDF: it used to fall back to the product
copy, which a buyer would have paid for as the audiobook. Found on the way: the order history sorted
on a `created_at` an Order never had, and the swallowed FieldError showed every customer an empty
history; an order is dated by `placed_at`. Guarded by `digital_products/tests/test_library.py`,
`test_receipt_page.py`, `audiobooks/tests/test_narration.py`, `storefront/tests/test_account_order_history.py` and
`admin_dashboard/tests/test_order_nothing_to_ship.py`.

**Convention — the dashboard has ONE media uploader.** `admin_dashboard/static/
admin_dashboard/media-uploader.js` + `media-uploader.css` (loaded by base.html),
two modes: the product gallery (`_media_uploader.html`, instant uploads, reorder,
video) and form-bound (`_media_field.html`, `data-mode="field"`) for any other
image field — the file rides along with the form's Save, X ticks Django's
`<name>-clear`. A new image field includes `_media_field.html`, never a bare file
input; a field outside a Django form passes `name`, and one that also takes other files
passes `accept` and `current_document` (book_product's cover: PDF, PNG or JPG, checked
in `covers.py` before it is stored). Anything the dashboard binds in JS must also bind on `htmx:afterSwap`: the
body is `hx-boost`, so a page reached by a link, or re-rendered after a Save, never
fires DOMContentLoaded (the uploader stayed inert that way until v0.93.0). Guarded
by `admin_dashboard/tests/test_media_field_uploader.py`.

**Landmine — a file name is an address that caches remember, so a new upload must
never get a deleted file's name.** Product photos are named after the product
(v0.95.0), and a name came free when its photo was deleted, so the next upload took
it. The dashboard page, browsers (31 days on `/media/`), Cloudflare and seo's `/img/`
copies (cached on disk by source path, served immutable for a year) all kept the
deleted photo: the owner saw old pictures come back in the uploader, and Supernatural
and Irving served them to shoppers (2026-10-18). A product photo's name now carries a
random part (`catalog.models.product_image_upload_to`). The `/img/` cache is right only
while a path never changes content. Guarded by `catalog/tests/test_image_names.py`.

**Convention — the dashboard's colours are ONE token list, for both modes (v0.106.0).**
`admin_dashboard/base.html` defines each colour once with `light-dark()`; `color-scheme` on `:root`
(the OS preference) or `[data-theme]` (the account menu's choice) picks the value and tells the
browser, so checkboxes, selects and scrollbars follow. Dark mode used to be a second and third copy
of the list, and the copies drifted; checkboxes stayed light in dark mode because nothing declared
`color-scheme`. Never add a second dark block or hardcode a colour in a dashboard template; and an
icon name missing from the glyph map renders as an empty circle with no error ("Print invoice" did).
Guarded by `admin_dashboard/tests/test_theme_contract.py`.

**Convention — the dashboard has ONE page width (v0.119.0).** `admin_dashboard/base.html` sets it
(`max-w-screen-2xl`); a page and its cards never cap their own. 111 pages and about 20 cards were
capped somewhere between 672 and 1280 px, so some screens were narrow and others wide (owner,
2026-10-20). A paragraph, a table cell or an input may still cap itself, for its own sake. Guarded
by `admin_dashboard/tests/test_page_width.py`.

**Convention — every dashboard menu is a `data-dropdown`, opened by `Morph.menus` (v0.204.1).** A
menu is `[data-dropdown]` holding a `[data-dropdown-toggle]` button and a `.dropdown-menu` panel
(`hidden` in the markup); `dashboard.js` makes the panel a popover, so one menu is open at a time, an
outside click, Escape or an in-app navigation closes it, it is placed inside the window (upward near
the bottom) and it sits in the top layer above Linda's button. A script that needs a menu's state asks
`Morph.menus.isOpen(menu)` / `close(menu)`. Never add a second binder, a `<details>` menu or a toggle of
`style.display`: five menus had four openers, each toggle stopped the click, and notifications, the
account menu and Columns stayed open on top of one another (owner, 2026-12-04). After a boosted click
htmx hands its swap events the old, detached `#main-content`: anything that binds new content takes
`Morph.liveRoot(e.detail.target)` (the element of that id now in the page) or searches `document`.
Until v0.204.2 every other initialiser searched the detached copy, so a page opened from the menu had
no rich text editor, bulk-action bar, unsaved-changes bar or AJAX save until it was reloaded. A
run-once mark is a JS property (`form._morphDirty`), never an attribute: htmx keeps each page's markup
for the Back button, and a restored copy carries an attribute mark without the listeners it stood for
(the richtext app's `scan()` remembers the wrappers it mounted, so a restored copy is mounted again).
A page's own script
runs again after each swap, so one that finds itself already loaded must mount the new page's fields, not just
leave: until v0.225.0 the second product of a visit had no category pickers. Guarded by `admin_dashboard/tests/test_swapped_pages.py`. The top bar holds the page's Help (`#page-help-link`, from `DASHBOARD_PAGE_HELP`; it stays put across a swap, so `Morph.syncSidebarMode` re-reads it from `#main-content`'s `data-help-*`); Linda's button rises above the unsaved-changes bar (`--linda-bottom`, set under `body.has-save-bar`: it covered the bar's Save until v0.204.3); and below 768px a page's title row wraps (fifty apps' rows crushed the heading into one word per line on a phone). Guarded by `admin_dashboard/tests/test_dashboard_right_side.py`. Tailwind's utilities load last and win a tie with the shell's own sheet: the
phone drawer's `w-56 z-50` made it narrower than its close button and put it under its own backdrop,
so a tap on a link closed it; the shell's rule for it is `#sidebar.sidebar`. Guarded by
`admin_dashboard/tests/test_dashboard_menus.py`.

**Convention — the shop's staff bar names the page's editor and judges its SEO (v0.214.0).** Each theme's
`_admin_bar.html` calls `{% staff_bar_items %}` (core), which fires `STOREFRONT_STAFF_BAR` with the page's object
(`seo_content_object`, `seo_object`, else `product`/`category`/…) and the rendered `HeadDocument`
(`request._morpheus_head`). A view's own `active_edit_url` / `active_pdp_edit_url` still wins; otherwise the app that
owns the object's editor answers "Edit this …" (admin_dashboard: product, category, collection; cms: page; marketplace:
vendor; booking_marketplace: listing), and seo adds a menu read from the head (`seo/staff_bar.py`, the site audit's
lengths). A new kind of page gets its link from its owner's handler, never from the theme. Since v0.230.0 a page that shows no single
record names where staff change it: the product list its dashboard list (admin_dashboard), the journal its
articles (cms), and the shop's own pages (home, about, contact, delivery, returns) the Theme settings page
(storefront, last, and only while the active theme has settings). Guarded by
`seo/tests/test_staff_bar.py`.

**Convention — dashboard motion and save feedback live in one place (v0.207.0).**
`admin_dashboard/static/admin_dashboard/motion.css` holds every shared movement (`data-draw` uncovers a
line chart, `data-grow` grows a bar, `.is-working` marks the link or button a request came from; folds
animate by themselves). Movement answers an action and never delays it; base.html's reduced-motion block
stops it all. A mark set while a request runs is cleared on `htmx:beforeHistorySave`, or the Back button
restores a dead control. A refused AJAX save marks each field from the 400's `errors`, and the unsaved-changes
bar comes back; a save that stays on its page returns its messages in the JSON (`ajax_or_redirect`), since
left in the session they showed on the next page. Guarded by `admin_dashboard/tests/test_motion.py`.

**Convention — a small form opens over the list it belongs to (v0.208.0).** A link with `data-modal` shows
its page's `#main-content` in one dialog (`admin_dashboard/static/admin_dashboard/modal.js`);
`data-modal="#part"` shows one element of it, and `data-modal-follow` goes to the saved record. The view
changes nothing: its redirect is the save (dialog closes, the page behind is read again), a re-rendered form
or an error flash keeps the dialog open. The form keeps its own address. A list page's own add form sits in a
`hidden` element that `?add=` shows, never open above the list. Long editors (product, CMS page, campaign,
theme) stay pages. In a form page `data-modal-skip` leaves an element out of the dialog and
`data-modal-foot` puts a heading's buttons in its foot. The dialog is as large as its form needs (small, medium, or 90% of the window), never full screen except on a phone (owner, 2026-12-08;
v0.209.0): its head steps through the rows of the link's table, its foot holds the form's own Save (moved there
only when the page has exactly one primary POST button, by its `form` attribute) and what to do after saving, and
a form's cards go in two columns. An action nobody repeats (an import, a transfer) carries `data-modal-once`.
An inline script runs inside a block, since one form may be shown several times. Guarded by `admin_dashboard/tests/test_modals.py`.

**Convention — the dashboard's Tailwind is built ahead of time (v0.136.0).** `admin_dashboard/frontend`
builds `static/admin_dashboard/tailwind.css` from every app's templates, Python and scripts (Tailwind
3.4.17, default theme, the version the Play CDN served), and the file is committed because the image
has no Node. The CDN compiled classes in the browser and was the last reason the dashboard's CSP
allowed `'unsafe-eval'`. A change that adds a class runs `npm ci && npm run build` there and commits
the result; CI's `dashboard-css` job fails otherwise. Write every class whole (`'bg-' + tone` gets no
CSS), and keep the link last in the head: the CDN appended its styles after the shell's own, and
linked first the stylesheet lost `lg:hidden` to the shell's `display`, so the mobile menu buttons
showed on desktop. htmx needs eval too, for a trigger filter (`every 30s [cond]`), `hx-on` and `js:`
values: the error log's refresh failed on that, so a poll that waits for a visible tab carries
`data-poll-when-visible` (dashboard.js). Guarded by `admin_dashboard/tests/test_tailwind_build.py` (every
utility on every tab and tool has a rule) and `core/tests/test_csp_richtext.py` (no eval in the CSP or
asked for by a template).

**Convention — the dashboard shell's own styles and scripts are cached files (v0.231.1).** `admin_dashboard/base.html`
used to carry ~80 KB of `<style>` and `<script>` (~21 KB compressed) in every page, and a boosted click downloads the whole
page again. They live in `static/admin_dashboard/shell-tokens.css`, `shell.css`, `shell-icons.js` and `shell-body.js`, each
loaded at the spot its block had (not deferred), so the cascade and run order are unchanged; only small blocks and those
using template tags stay inline. A test that checks a shell rule or script reads `admin_dashboard/tests/_shell.py:shell_source()`,
which puts the files back in place. A page's query count must not grow with its rows (`tests/test_page_queries.py`): a feed
batch loads products through `FeedMapper.prefetch` (photos, variants, one-to-one extras, custom fields via
`Metafield.objects.prefetch`), and only a product it marked may be read from those joined values.

**Convention — a payment page runs only the scripts that carry its nonce (v0.137.0).** The cart, the
checkout steps, saved cards and the membership card form carry `@payment_page`
(`core/security_headers.py`): an enforced CSP whose `script-src` is `'nonce-…' 'strict-dynamic'`,
with no `'unsafe-eval'`, written by `django.middleware.csp` from the request's nonce. Every `<script>` a
storefront template writes carries `nonce="{{ csp_nonce }}"`, and a template tag that writes one takes
the context and uses `script_nonce(context)`; a middleware that adds one to a rendered page reads
`django.middleware.csp.get_nonce(request)` (there is no `request.csp_nonce`: the analytics pageview
script read it, went out without a nonce and counted no basket or checkout page until v0.186.1).
Behaviour attaches with `addEventListener`, never an
`on…=` attribute: montenegro's menus and the language switcher were attributes and would have stopped
working on the checkout. A new third-party script origin goes into `PAYMENT_PAGE_SCRIPT_ORIGINS` and
`docs/CHECKOUT_SCRIPTS.md` (the PCI DSS 6.4.3 inventory) in the same change. Django writes the nonce
into the header only once a template has read it, so a page that prints none runs no inline script.
Every other storefront page keeps the report-only policy. Guarded by
`core/tests/test_payment_page_csp.py`, which renders every payment page under every theme with every
script-writing app switched on, for a browser's user agent (the analytics app writes nothing for a request
without one, and Django's test client sends none).

**Landmine — a dedupe key built from text a model writes never matches twice.** Pulse kept "one
unread card per signal" by hashing the card's title, computed after the model reworded it and with
the count inside it, so every refresh made a new card: dotbooks reached 1,145 unread insights, 992 of
them one abandoned-cart alert (fixed v0.106.0). Key a record on what produced it (the signal, the
object, the rule), never on its display text. Guarded by `ai_assistant/tests/test_pulse_dedupe.py`.

**Landmine — a `StorefrontBlock` whose slot no template renders is silent.**
The plugin is enabled, its tests pass, its block renders fine in isolation — and
the merchant sees nothing, with no error anywhere. This had happened four times
over by v0.37 (`global_head`, `checkout_extra`, `pdp_below_gallery`,
`account_summary_extra` — eleven plugins invisible, including brand_kit's design
tokens never reaching `<head>`). Adding a slot means adding **both** the
contribution and a `{% storefront_blocks "<slot>" %}` emit. Enforced by
`core/tests/test_slot_parity.py`, which reads the **runtime registry** — never
grep `app.py` for slots, because dynamics registers one per `SLOT_CHOICES`
entry inside a loop and a text search misses all of them. A slot the active theme
deliberately declines (dot_books drops `home_above_grid`; `journal` is an
alternative whole-post renderer) goes in `_INTENTIONALLY_UNRENDERED` **with a
reason**, and a merchant-selectable/auto-provisioned slot must always render
(Autopilot defaulted to a dropped slot, so every new store got an invisible
block). Also: assert a **contribution-specific marker** when testing a render —
`'<style' in head` passes on the theme's own CSS and proves nothing.

**Landmine — `render_to_string(…, request=request)` inside a loop runs EVERY
context processor once per item, and nothing looks wrong.** A `request=` builds
a fresh `RequestContext` each call. `{% storefront_blocks %}` did that per
block, so a live product page ran the processors ~50 times — 101 store-settings
queries, 52 market resolutions, 50 cart loads, 379 queries for 66 ms of SQL —
and 80% of its 0.6 s server time was that tag (v0.77.0). The parent template's
`context.flatten()` already carries `request` and the processors' output, so
render fragments from it and pass no request (`core/tests/test_storefront_blocks_context.py`
counts the runs); cms's sections, menus, blocks and forms render the same way since
v0.109.1 (`cms/tests/test_sections_context.py`). A view that renders contributed cards before its
page renders them with `admin_dashboard.views_split._shared.processor_context(request)` beneath each
card's context, computed once: the product editor ran every processor once per card, six times a page,
until v0.204.2 (`admin_dashboard/tests/test_dashboard_speed.py`). A value several readers need in one
request is kept on the request: `StoreSettings.current()` reads the settings row once (a save or delete
in that request drops it; a task outside a request reads every time), `current_channel()` the channel,
and the markets context takes the market `MarketMiddleware` resolved.
Profile a slow page before guessing: `CaptureQueriesContext` + `cProfile` on the
test client inside the container found this in one run.

**Landmine — naming the template loaders in settings turns Django's template cache off.** Django
wraps its loaders in the cached loader only when `TEMPLATES` names none; ours names the theme loader,
so until v0.204.2 every page read and compiled each of its templates from disk on every request, on
every store: about 40% of a dashboard page's server time. `themes.loaders.CachedLoader` wraps them now,
keyed by the active theme's name, so a theme switched while a process runs never gets another theme's
compiled templates. The cache holds each compiled template for the life of the process, so a template
tag must keep no per-render state on its node (none in the tree does: every tag is a `simple_tag`,
`inclusion_tag` or filter); a new `template.Node` keeps its state in `context.render_context`. Guarded
by `admin_dashboard/tests/test_dashboard_speed.py::TemplateCacheTests`.

**Landmine — an order that skips a state skips that state's event.** Order events
fire from `orders/signals.py` on the FSM transition a call reaches, and
`ORDER_FULFILLED` (the "on its way" email with tracking, post-purchase follow-ups,
merchant webhooks) was mapped to `'fulfilled'` only — while the dashboard's fulfil
form ships straight from `'processing'`, so until v0.75.24 no shipped order ever
told anyone. A transition that reaches the same business moment by another path
must fire the event too, once (`ship` from anything but `'fulfilled'` counts).
Same shape for money: every refund goes through `orders.refunds.RefundService.process`,
which locks the order and reuses an identical pending row — the dashboard form
created its own row, so a double-click was two gateway refunds. Guarded by
`orders/tests/test_ship_notifies.py` and `admin_dashboard/tests/test_refund_form.py`.

**Convention — the one-page checkout shows what it will charge before the button (v0.239.0).**
`checkout_one_page._render_form` prices delivery for the address the form shows, on the first view
too (a saved address, else the store's country), and the summary's rows are `cartTotals` for that
address and choice. `storefront/static/storefront/checkout.js`, one script for every theme, posts the
form back with `quote=1` when the address or the choice changes: the view answers with the same
page, places nothing, and the script swaps the page's `data-checkout-region` parts (`rates`,
`totals`, `total-line`). The rule that a price is charged only once shown (`checkout_shown_rates`)
is unchanged, so without the script the page asks again as before. A refused form names its fields
in `data-error-fields` and the script marks them. A theme's template keeps those attributes and the
script tag (`themes/test_checkout_delivery_first.py`). A shopper who leaves PayPal goes to the
order's pay page (`payments/views.py:_way_back`), never to a checkout: placing the order emptied
the cart. Guarded by `storefront/tests/test_checkout_delivery_first.py` and
`payments/tests/test_paypal_way_back.py`.

**Convention — a payment status says what happened to the money, and one writer each moves it (v0.238.4).**
A gateway's confirmed payment goes through `payments/services/late.py:record_success`, which pays an open,
unpaid order and nothing else: a closed order is never revived and fires no `ORDER_PAID` (the unpaid-order
sweep cancels after an hour, and a slow approval used to mark the dead order paid and keep the money). It is
paid back through `RefundService.process`, or kept for the merchant while payments' `paid_after_cancel` is
`keep`; a second payment on a paid order is only noted (`PAYMENT_DUPLICATE`). `orders/refunds.py:sync_payment_status`
(on `PAYMENT_REFUNDED`, last) writes `partially_refunded` and `refunded`, which nothing wrote before although
reports, cancelling and the Library read them; so a reader never tests `== 'paid'` alone, it names the statuses
it means. A return's refund includes the goods' share of `tax_total` (what was paid for them over everything taxed,
after the discount and with shipping, so never more than was charged, and shipping keeps its tax). An identical processed refund is the same request only within `RETRY_WINDOW`
(two minutes; the row comes back with `repeated` set): an older one is another refund, which used to move no
money. Guarded by `payments/tests/test_paid_after_close.py` and `orders/tests/test_refund_money_adds_up.py`.

**Convention — an email names something the reader can open, and a reminder is sent once per occasion (v0.238.5).**
A link in an email is followed with a GET by someone who may not be signed in: the review request named
`reviews:add`, a POST-only address behind sign-in, so `add_review` answers a GET by opening the product's
reviews. Cart recovery (`cart_abandonment/tasks.py`) sends one reminder a pass, the latest due, and none more
than `MAX_LATE_MINUTES` late (switching it on mailed three at once to old carts); a cart whose newest line is
newer than its `abandoned_emitted` stamp is not reminded, and once quiet again the scan starts it over (a
customer keeps one cart, so it was reminded once ever). A guest's reminder links to
`/cart-recovery/open/<signed id>/`, which moves that guest cart to the browser following it; a customer's cart
is never handed to a link. A back-in-stock subscription asked for again waits again, and is marked told only
once its email was handed over. `orders/alerts.py:announce` fires `ORDER_RECEIVED` once per order when the
store should act on it (paid, its card held, or placed with a method paid later; never a card order still
waiting to be paid): notifications_center shows it in the bell (`orders.new`) and orders emails
`new_order_email` when set. The template editor's tick means "use this text": unticked, the default text is
sent, and nothing switches an email off. Copy shipped with an app says nothing about books. Guarded by
`cart_abandonment/tests/test_recovery_again.py`, `inventory/tests/test_back_in_stock_again.py`,
`reviews/tests/test_review_link.py`, `newsletter/tests/test_winback_copy.py` and
`orders/tests/test_new_order_alert.py`.

**Landmine — a tender is not a discount: refunds must re-credit it.** Gift cards
and loyalty points are folded into `Order.discount_total`, and
`RefundService._compute_refund` nets them back **out** of the cash refund (the
shopper is repaid only the cash they paid). So a refund/return that doesn't
*also* re-credit the tender silently keeps it — which is exactly what shipped
until v0.36, because both plugins subscribed only `ORDER_CANCELLED` (whole-order
void) and not `PAYMENT_REFUNDED`. Any new tender type must subscribe
`PAYMENT_REFUNDED` with a **prorated** (`refund.amount / order.total` — cash and
tender are shares of the same returned goods), **idempotent-per-refund** credit,
capped so successive partials can never return more than was spent. A wholly
tender-paid order has no cash denominator — log for manual handling rather than
guessing. Guarded by `{gift_cards,loyalty_points}/tests/test_refund_recredit.py`.

**Landmine — merchant agent guardrails read config *cross-process fresh*,
enforce at fixed seams, and the USD spend cap silently no-ops on unpriced
models.** The kill switch, daily run/spend caps, and per-action price/refund caps
are merchant knobs stored on `agent_core` config (the "Agent guardrails" settings
panel) and read through **one** core module — `core/agents/guardrails.py` — so
every enforcement site imports from *core*, never plugin→plugin. Three traps:
(1) A plugin's `_config_cache` is **per-process**; a celery worker would never
see a switch a merchant flips from the web dashboard, so `guardrails._read`
**invalidates the cache before every read** (one indexed query — cheap next to a
provider call). Don't "optimize" that away. (2) The USD `spend_cap_daily` sums
*estimated* cost (`core/agents/pricing.py`), which is `$0.00` for any model not
in `_PRICES` — so an unpriced model's dollar cap **never trips**, leaving the
model-independent `max_agent_runs_daily` run-count cap as the only backstop.
The prod model (`deepseek-v4-pro`) was unpriced for exactly this reason until
v0.36; **any model a deployment can actually reach must be added to `_PRICES`
in the same change that makes it reachable** (`is_priced()` reports the gap). A prompt token the provider served from its cache is priced at the model's cache rate, the third figure in `_PRICES` (v0.203.4): Linda's replies and runs carry `cached_tokens` from Janus's `cache_read_tokens`, and the chat shows them apart. Until then one dotbooks chat priced 86k of its 132k tokens as fresh input, and Settings → AI counted every Linda turn twice (her reply and her run). A Worker run's provider answer reports no cache share yet, so its tokens are priced as fresh. (3) The key names (`agents_paused`,
`max_agent_runs_daily`, `spend_cap_daily`, `max_price_change_pct`,
`max_refund_value`) are coupled by **string match** across three places — the
panel schema + `get_config_schema` in `agent_core/app.py`, the accessors in
`core/agents/guardrails.py`, and `compliance.py:_guardrail_config` — with no
shared constant; a rename silently breaks enforcement AND the AI-Act report (both
fail soft to off/empty). The kill switch aborts via `_fail` (a hard run stop),
not `_tool_back` (a per-step soft refusal); enforced off-by-default (caps `0` =
unlimited). (4) **Every model call outside an agent run obeys them too (v0.104.0).** The
dashboard's AI buttons, the Pulse rewrite, classification, store bootstrap and bulk catalog copy
go through `ai_assistant`'s provider gateway, which ran with the switch off and outside the cap:
`LLMGateway.__init_subclass__` now wraps every provider's `complete` in the kill-switch + spend-cap
check (raises `AIPaused`, a message fit for the merchant; the run cap is skipped — a click is not
a run), and the app reports its `AIInteraction` usage to the cap through the `AI_USAGE_TODAY`
filter, so core never imports the app. A new way to call a model goes through that gateway or
the agent runtime, never a raw provider. (5) **The provider class is guarded too (v0.113.0):** `core.agents.llm.LLMProvider.__init_subclass__` wraps every `respond` (`guardrails.guard_model_call`) — six callers reached a model there directly. A refusal raises `guardrails.AIPaused`; a call outside the runtime's own `run_scope()` is recorded in `ModelUsageDay`, which `daily_spend_usd` adds, so a tool that calls a model inside a run is counted while the runtime's own calls are neither re-checked nor re-counted (the loop's tokens are stored on the `AgentRun`). Embeddings and text-to-speech obey the kill switch. A caller that keeps a vector, or ranks kept ones, uses `core.embeddings.embed_comparable` (v0.200.0): it answers None while the provider cannot, because a hash vector stored among the provider's matches nothing by meaning for good. The OpenAI key is the environment's, and the one saved under Settings → AI only while ai_assistant's `embeddings_use_store_key` is on (the `EMBEDDINGS_API_KEY` filter). The app reads that switch again once its copy is older than 10 s, so switching it off stops every web and Celery worker, and the AI settings page shows a switch the app declares from the app's own schema, only while the app is on (the page's hard-coded list had the new switch in it, so it outlived a disable). (6) **A run's tokens come from its meter, and one module saves a run (v0.199.0).** The runtime adds every provider answer to the caller's `RunUsage` (`core/agents/usage.py`), the compaction summary included, and `core/agents/run_store.py` writes the steps and the end of the run for `run_agent` and the spawned Worker, also when the run timed out or raised: a row closed with no tokens and no model counted as free, and the thread a timeout leaves behind writes its last tokens when it ends. A run the fallback router's secondary answered keeps the split in `metadata['usage_by_model']` and each share is priced by its own model; a run with no row (the daily briefing) is counted in `ModelUsageDay`. A new caller of `AgentRuntime.run` passes a meter and saves through the run store. After the tool lookup the runtime uses the tool's own name for the trace, the audit trail, the events and the approval request (the model's `catalog__update_product` spelling made an approval unfindable); only the message back to the model keeps the model's spelling. The Worker is never offered `gates.DEVELOPER_TOOLS`: any staff member can start one. Guarded by `core/agents/tests/test_provider_guard.py` +
`core/agents/tests/test_guardrails.py` + `test_run_usage.py` + `test_run_store.py` + `test_worker_tools.py` +
`agent_core/tests/test_run_spend.py` +
`catalog/tests/test_price_cap.py` + `orders/tests/test_refund_cap.py`.

**Landmine — a new LLM provider must be wired in *three* places or it silently
"isn't selected".** Adding a provider touches: (1) `core/agents/llm.py` — a
`Provider` class **and** a `_PROVIDER_CLASSES` entry; (2)
`core/agents/provider_registry.py` — `_DEFAULT_BASE_URLS` / `_DEFAULT_MODELS` /
`_ENV_KEYS` / `_ENV_BASE`; (3) `ai_assistant/app.py` — schema fields + the
`ai_provider` enum, **and** the `_AI_PROVIDERS` catalog in
`admin_dashboard/views_split/settings.py`. Miss #1 and `get_llm_provider`
returns the unconfigured mock — the dashboard shows *"No AI provider selected"*
even though the provider is offered in Settings (this shipped for apikey.fun:
config + enum existed, the class did not). Add the resolution test alongside
(`core/agents/tests/test_llm.py::ProviderResolutionTests`). Both stacks (this one and ai_assistant's gateway) send a Chat Completions call through `core.agents.llm.chat_completion` (v0.200.0): a model that refuses `max_tokens` or a set `temperature` (OpenAI's o-series and GPT-5) is asked again with `max_completion_tokens`, and remembered once that worked.

**Convention — a discount applies where it says, and the code box says why not (v0.150.0).**
The cart's discount step is promotions' `on_cart_breakdown` (priority 10): the coupon first, then the
automatic promotions in priority order. A coupon limited to products, categories (the subtree rule) or
collections discounts only those lines (`marketing/scope.py`, read by that step and by `applyCoupon`,
which refuses an expired code or one nothing in the cart can use, and says which); until v0.150.0
nothing read the scope, so a coupon for one shelf discounted the whole cart. A promotion that does not
combine (`Promotion.combinable`) applies only on its own. A gift rule adds a zero-priced order line
(`meta['gift_lines']`, added before the stock reservation) only while the product is shoppable, names a
variant when it has several, and that variant's stock (`VARIANT_STOCK_SUMMARY`, answered by inventory)
covers the cart's own units of it plus the gift; the cart page does not list it yet. `first_order` needs a signed-in customer with no order,
so a guest never matches. Signed-in shoppers got no promotion at all until v0.150.0: `customer.groups` is
a related manager, iterating it raised, and the step's `except` skipped every promotion. Guarded by
`promotions/tests/test_eligibility.py`, `test_gift_and_combinable.py` and
`marketing/tests/test_coupon_scope.py`.

**Convention — a vendor's balance is worked out from the order, never added to by an event (v0.210.0).**
`marketplace/balances.py:sync_order` computes what each vendor is owed for an order now (nothing until it
is paid, net less what was paid back, nothing once cancelled; a return costs only the vendors whose goods
came back) and posts the difference as a `VendorLedgerEntry`; `accrued_balance` is their sum. ORDER_PAID,
ORDER_CANCELLED, PAYMENT_REFUNDED and `return.refunded` only call it, so a repeated or missed event cannot
leave it wrong. Payouts change status through `services.set_payout_status` alone: the dashboard's single
"Mark paid" wrote the status itself and never debited. Commission is `services.commission_percent`, which
the vendor page shows too; the split read another column, so the rate set there did nothing. Guarded by
`marketplace/tests/test_vendor_credit_timing.py`.

**Convention — many products change through one function, and a copy is a draft of its own (v0.225.0).**
`catalog/bulk_edit.py:bulk_edit` (the list's Edit… page, Linda's `products.bulk_edit`) saves each product, never
`QuerySet.update()`, so price history, search and feeds hear of it, and it changes all or nothing. The form carries
`price_stamp`, the prices it was opened on, and a percentage is refused once they moved: the first guard was a mark
in the cache, which the product save itself cleared, so a double click raised the prices twice.
Rounding never reverses the change, and an agent's price cap is checked on each rounded price. What leaves the
database on a product save (the search index, Cloudflare's purges, batched) waits for `transaction.on_commit`.
`catalog/duplicate.py` makes a draft with its own address and photo files and without SKU, barcode, stock or publish
date; an app copies its own data on `PRODUCT_DUPLICATED`. `Product.publish_at` is for drafts only
(`catalog.publish_due`, every minute) and any other status clears it. A reply to a review is
`Review.merchant_reply`, written by `reviews/replies.py` and shown through `storefront/_review_reply.html` in every
theme; it was a custom field no page read. Guarded by `catalog/tests/test_bulk_edit.py`, `test_duplicate.py`,
`test_scheduled_publish.py`, `reviews/tests/test_replies.py` and
`admin_dashboard/tests/test_product_catalogue_tools.py`.

**Convention — variants are made in one place, and a product file never wipes or deletes (v0.227.0).**
`catalog/options.py` turns options into variants for the product's From options page, Linda's
`products.create_variants` and the CSV import. An option is a variant `Attribute`, matched by name and never
by slug ("55" and "5.5" share one); a combination already there is kept, and an option added later gives
the variants there its first value. A new variant always gets a price of its own, because the editor sets a
variable product's price to 0, and the hidden Default variant is switched off, never deleted.
In the CSV (`importers/adapters/csv_products.py`) rows with one `slug` are one product, imported whole or not
at all. A blank cell or an absent column leaves the product's own value: until v0.227.0 a price-only file
blanked descriptions and turned live products into drafts, and an unreadable price became 0. A column added
to the export must come back in unchanged (`test_the_export_comes_back_in_unchanged`). Photos are fetched
afterwards by `importers.fetch_images`, once per product and address (`SourceMapping`). Guarded by
`catalog/tests/test_options.py`, `importers/tests/test_csv_variants.py` and
`admin_dashboard/tests/test_variant_options.py`.

**Convention — a bundle sells at its own price and counts its contents' stock (v0.232.0).** A product of the type
`bundle` lists `catalog.BundleComponent` rows (a product, or one of its variants, and a quantity), written only by
`catalog/bundles.py:set_components` (the editor's "In this bundle" card, Linda's `products.set_bundle`): at most 20
lines, no bundle inside a bundle, no service, a product sold in several forms named by its variant. Inventory turns an
order line into stock through `bundles.stock_lines`, so one bundle line holds, sells, releases and restocks each
component; the order keeps one line, and records what each bundle line held in `metadata['bundle_lines']` when it is first held, so a return or an edit after the contents change counts what was sold. A bundle with tracking off counts nothing. Pages and feeds read `product_availability`, which asks the components
(`_bundle_availability`), the cart refuses more than they cover (`inventory.bundles_left`), and a bundle with contents
has no Stock card. A bundle with no contents is sold as itself, as before. Guarded by `catalog/tests/test_bundles.py`,
`test_bundle_surfaces.py` and `inventory/tests/test_bundle_stock.py`.

**Convention — stock has one write path, and a product sold in one form counts it on a default variant
(v0.152.0).** Units on hand change only through `InventoryService.set_quantity` / `adjust` / `transfer`
(`inventory/services.py`): the product page's Stock card, the Stock page (Products → Inventory, v0.166.0),
the Warehouses page, Linda's `inventory.*`
tools, GraphQL `setStock` / `adjustStock` and the CSV import's `stock` column (through the
`INVENTORY_SET_STOCK` filter, so the importer imports no inventory code). Each write leaves a
`StockMovement` and, after commit, fires `PRODUCT_LOW_STOCK` or `PRODUCT_OUT_OF_STOCK` once, when the
free count crosses the reorder point or reaches 0. Until v0.152.0 those two events had subscribers and no
producer (their receiver sat in a module nothing imported), agent_core's `inventory.set_stock` and both
mutations wrote the row directly, and no dashboard page could enter a count. Stock is counted per variant,
so a product sold in one form gets a default variant (`catalog/variants.py:ensure_stock_variant`: named
"Default", no size, no price of its own) the first time stock is entered; every theme hides the picker for
it (`hasOnlyDefaultVariant`), and a cart line that names no variant reserves from it. A product with
`track_inventory` off is never counted, whatever rows it has, and neither is a variant with no stock row;
`inventory_policy='continue'` sells past 0 and notes the shortfall on the order's timeline. Orders, the
cart hold and `available()` read switched-on warehouses only, and a warehouse with stock records is
switched off, never deleted (its movements would go with it). Guarded by
`inventory/tests/test_stock_writes.py`, `test_backorder_policy.py`, `test_stock_card.py`, `test_stock_page.py`,
`test_warehouses_page.py`, `test_stock_tools.py`, `catalog/tests/test_default_variant.py`,
`themes/test_default_variant_picker.py` and `importers/tests/test_csv_stock.py`.

**Convention — an order ships in parcels, through one path (v0.154.0).** Every parcel goes
through `orders/fulfilment.py:create_fulfillment(order, {item id: units} | None, tracking…)`: the
fulfil form (one quantity per open line), Linda's `orders.fulfill_lines`, the supplier apps
(`plugins/dropshipping/orders.py`) and, since v0.182.0, `orders.mark_fulfilled` / `mark_shipped` and
GraphQL `markOrderFulfilled` / `markOrderShipped` (through `mark_order`, which puts every open unit in
one parcel and keeps each transition's own source statuses, so an unpaid order is never walked
forward; until then they moved the status alone). Only lines that ship count (`orders.services.line_ships`), so a
download never goes in a parcel and an order is complete when every unit that ships is in one. A
parcel that leaves units open moves the order to `partially_fulfilled` (`fulfill_partially`); the one
that completes it ships it. It locks the order and works on the caller's own instance (the FSM field
is protected, so `refresh_from_db()` raises), refusing one that changed meanwhile. After commit it
fires `FULFILLMENT_CREATED` with `announced` (whether `ORDER_FULFILLED`, the "on its way" email, went
out with it, which happens only for an order's one parcel): core.emails mails every other parcel its own
lines and tracking, so a box is announced once, and the "on its way" email lists its parcel's lines
(it stays quiet for an order sent in several; with `parcel_emails='when_complete'` the last parcel sends
one email listing every parcel instead). The tracking goes on the order before the transition,
so that email quotes this parcel. A label bought for an order stays *purchasing* until its parcel is
recorded, so a second click waits. `ORDER_DELIVERED` fires on
`delivered` (post_purchase re-times its follow-ups from it). Labels are shipping's
(`shipping/labels.py`, `ShippingLabel`): a fresh carrier shipment, the rate `label_rate` picks, from the order
page's panel or `shipping.buy_label`. A purchase spends money, so it runs in three steps: under the
lock, check the order (as loaded, able to ship) and commit a *purchasing* row, which stops a second
click; ask the carrier outside any transaction; store its answer and commit, and only then record the
parcel or its tracking in their own transactions, so nothing that fails afterwards loses a paid label.
A refusal deletes the row; an answer that does not say whether the carrier charged (no answer, a 5xx, a
queued label), or a bought one that cannot be stored, keeps it *unconfirmed* and off the parcel, and the panel tells the merchant to check
their carrier account. Never call either function inside a transaction. A label for a recorded parcel
fills only its missing tracking and fires `FULFILLMENT_TRACKING_ADDED` (the tracking email). A rate's amounts are in the store currency (`shipping/rates.py`, one
reader for the Shipping page and `shipping.set_rate`): a new rate used to be USD on a EUR store.
Carrier keys are write-only, like `format: password` fields. Guarded by
`orders/tests/test_partial_fulfilment.py`, `admin_dashboard/tests/test_fulfil_form.py`,
`post_purchase/tests/test_delivered_retime.py`, `shipping/tests/test_rate_editor.py`,
`test_pickup.py` and `test_labels.py`.

**Convention — an order that waits to be shipped is one click from its parcel (v0.247.0).** `orders/todo.py:to_ship`
is the one rule for "waits to be shipped": the home page's count, the Orders list's To ship tab (`?todo=to_ship`, oldest
first), the Ship button on a row, the order page's main button and `orders/batch.py:ship_orders` (the list's "Ship…" page
and Linda's `orders.ship_many`) all ask it. A batch sends each order whole through `create_fulfillment`, names what it left
out and why, leaves an order money was refunded on to a person (a refund names no line), refuses one that changed since the page
was shown, and stops after `SECONDS` (a parcel may charge a
held card), leaving the rest in the queue. The order page has one main button (`views_split/orders.py:_order_head`); Confirm
and Start processing are under More, because recording a parcel walks the order through them. A list hands its filters to the
order page as its query (`_list_query`), and the previous and next arrows find their neighbours by the list's own sort value
and pk (`_neighbours`), never by position: an order just shipped has left the queue and the one after it is still next. The
shell's redirects go through `_order_url` and `_list_url`, or the arrows lose the list (another app's button on the order page,
as Charge now or a label, still comes back without it). A bulk button with `data-bulk-url` opens a
page that shows what it will do and `data-bulk-now` is for a print or a file; neither asks first. Guarded by
`orders/tests/test_batch.py` and `admin_dashboard/tests/test_orders_fewer_clicks.py`.

**Convention — what a carrier is told about a parcel comes from its products (v0.226.0).** Size, country of
origin and HS code are columns beside `weight` (a variant has only its own size, in the product's unit), read
from typed text by `catalog/shipping_details.py:clean` at every door. `shipping/parcels.py` estimates the
parcel, `shipping/customs.py` says whether it crosses a customs border and writes the declaration. Both carriers
take **line totals** for weight and value, never per unit; EasyPost takes ounces and inches and wants its
`customs_infos` record made first. A label past a border is refused before anything is bought while the signer or
an origin is missing, and the signer is never an agent's to set. Until then live rates never worked: the quote
read the address from `cart.metadata['shipping_address']`, which nothing writes, and its tests never went
through checkout. It travels as `address=` now, the answer is cached for an hour on the fields a price depends
on (checkout, the total and the order each ask again, and must find one price), and a price in another
currency is converted or left out, because the total is added up without looking at currencies. A live rate
with no price is `[]`, never None (None means free standard delivery). The choice is the caller's word, so
`create_from_cart` refuses every order that ships without a priced one (`orders/services.py:_check_delivery_choice`,
`DELIVERY_CHOICE` over GraphQL): empty, `standard` and `no-shipping` pass only where `delivery_options` answers None
(v0.226.1), and an unreadable country is never None while the store has rates. ACP offers the same choices as
`fulfillment_options` and prices the first until the agent picks. Both checkout forms show a price before
they charge it. Guarded by `shipping/tests/test_customs.py`, `test_parcels.py`, `test_live_quotes.py`,
`test_checkout_prices.py`, `test_delivery_choice.py`, `agentic_checkout/tests/test_acp_delivery.py` and
`catalog/tests/test_shipping_details.py`.

**Convention — a card is charged when the merchant says, and every such choice is a setting (v0.155.0).**
Owner's rule (2026-11-12): a commerce choice is a setting in the owning app's schema (default = what the
store did before), read in the same change, with a hook where an app may decide; safety constants stay
code. payments' `capture_mode` (`immediate` | `first_parcel` | `all_shipped` | `manual`) is decided once
per order as its payment starts (`services/capture.py:capture_mode`, the `PAYMENT_CAPTURE_MODE` filter)
and kept in `metadata['capture_mode']`, so a retry sends Stripe the same parameters; a parcel mode with a
line that does not ship falls back to `immediate`. A held card is `PaymentTransaction.AUTHORIZED` and
`payment_status='authorized'`: the order is confirmed, never paid, so it is not expired, not marked paid
by hand, not refunded, and a download waits until it is charged. Capture goes through the gateway's
`capture()` (the base fails closed, as does `void()`), on `FULFILLMENT_CREATED` / `ORDER_FULFILLED` after
commit, the order page's Charge now, or `payments.capture`; cancelling releases it; the hourly sweep
charges (or releases) a hold older than `authorization_days` (at most 6: Stripe drops it at 7), timed
from the Stripe event's `created`, never the delivery. A hold is charged only on an open order nothing
paid (`capture.surplus_reason`, read from the order as the database has it, not the caller's copy): one
on a cancelled or refunded order, or a second confirmed attempt on an order already paid (by a gateway
or marked paid by hand) or held, is given back by whoever meets it (the webhook, Charge now, the sweep,
which retries a failed release every hour), and never lowers `paid`. A charge and a release of one hold
never run at once (a cache claim); an order that closes while Stripe charges is flagged
`PAYMENT_CHARGED_AFTER_CLOSE` for the merchant to refund. A parcel saves only the order fields it changed, and the cart's wallet sheet asks
Stripe for the same `captureMethod` the order's PaymentIntent will carry (`capture.cart_mode`), or the
wallet cannot confirm. Stripe must send `payment_intent.amount_capturable_updated` and
`payment_intent.canceled` (a health check says when this store's endpoint lacks them; several stores can share one Stripe
account, so it counts only an endpoint on a host the store answers on). Refunds take `settle` ('' gateway, `store_credit`, `external`), defaulting
for offline gateways from orders' `offline_refund_default`; `PAYMENT_REFUNDED` carries `settled_as` for
the email. Saved cards at checkout (`checkout_show_saved_cards`, `checkout_offer_save_card`) put the
customer on the PaymentIntent and a CustomerSession on the payment page. `PAYMENT_FAILED` fires once per
transaction and orders writes it on the timeline. Labels are bought at shipping's `label_rate` (cheapest |
fastest | preferred carrier/service, `SHIPPING_LABEL_RATE` filter); orders' `parcel_emails` and
`fulfil_marks_shipped` set the parcel emails and whether the last parcel ships the order. Guarded by
`payments/tests/test_manual_capture.py`, `test_saved_card_intent.py`, `test_payment_failed_event.py`,
`orders/tests/test_offline_refund.py`, `test_parcel_settings.py` and `shipping/tests/test_label_rate.py`.

**Convention — a placed order is paid from its link, and a link holds it open (v0.171.0).** payments
owns `/pay/<public_token>/` (`payments/views_pay.py`): a GET only shows the order and the ways to pay
(email link scanners open every link), and a POST starts the payment through
`routing.create_payment_intent_for`, the checkout's own path. Only an open order (`pending`,
`confirmed`, `processing`) whose `payment_status` is `unpaid` or `released` can be paid
(`payments/pay_link.py:state`). Sending a link (`pay_link.send`: a draft's Send payment link, Linda's
`draft_orders.send_payment_link`, the declined-card email) and converting a draft write
`metadata['pay_by']` (`orders/payment_deadline.py:hold_for_payment`, orders' `payment_link_hours`,
the `PAYMENT_LINK_DEADLINE` filter, never shortened), and the unpaid-order sweep leaves the order alone
until then: it used to cancel a converted draft an hour later and release its stock. An email names a
deadline only when the sweep would keep it (`cancels_at`). The declined-card email
(`failed_payment_email_minutes`, 0 = off) is sent once per order, and only while the order can still
be paid. Stripe hands a second attempt the same intent through its idempotency key, so
`create_payment_intent` reuses that intent's row. `Order` has `staff_notes` and `customer_notes`, no
`notes`. Guarded by `payments/tests/test_pay_link.py`, `test_failed_payment_email.py`,
`orders/tests/test_payment_deadline.py` and `draft_orders/tests/test_payment_link.py`.

**Convention — a quote becomes an order through one door, and credit needs a confirmed email (v0.223.0).**
An order nobody checked out (a converted draft, an accepted quote) is placed by
`orders/placement.py:place_order` and nothing else: agreed prices, the sale-country rule, the stock
reservation, the payment hold and ORDER_PLACED. A sent quote is locked; accepting names the version the
customer read (`quotes.version`), so an open page never accepts a changed one, and it leads to `/pay/<token>/`.
`net_terms` (b2b) is a payment gateway with `on_credit`: its app switches it on, `offered_to(user)`
decides, the pay page shows it only to the order's own signed-in customer, and it writes
`payment_gateway` itself once the limit is checked under the agreement's lock. Routing must never write
that slug first: b2b adds it to `orders/offline.py:offline_gateways` (the `OFFLINE_GATEWAYS` filter), so a refused order carrying it would deliver its downloads; and it is never a fallback for another slug.
An order on credit stays payable from its link after it ships (`pay_link.ON_CREDIT`), and a held card on one is
charged at once. An order on account keeps its lines (`ORDER_EDIT_BLOCKERS`), since the limit is checked once.
What a company owes is every open unpaid order with its id in `metadata['net_terms']`, whatever gateway
is tried later. Whatever trusts a person because of their address asks `core/auth/verified.py`, which
keeps the proof per address (an emailed code or a confirmed link); `Customer.is_verified` has no writer.
Guarded by `b2b/tests/test_quotes.py`, `test_net_terms.py` and `core/tests/test_verified_email.py`.

**Convention — a market prices in its own currency from one function, and a rate the merchant typed wins (v0.165.0).**
`markets/pricing.py:market_price(product, market, variant=None)` answers what a product costs in a market: the store
price when the market uses the store currency; else a price fixed for that market (`ProductMarketPrice`), else one typed
in the product's `localized_prices` (a 0 there is no price), else the store price adjusted by the market's percentage,
converted with `core.pricing.convert` and rounded as the market says (exact, whole, .99; a positive price never rounds
to 0 and a free one stays free). It returns None without a rate, and a market whose currency has no rate cannot be
switched on: `markets.services.save_market` is the one write path for the page and Linda. Rates live in core's
`ExchangeRate` as store currency → X. The ECB's daily table (`markets.fetch_exchange_rates`, 15:30 UTC, skipped when
`rate_source` is manual) never overwrites a `source='manual'` row, and clearing a manual rate refetches or is refused
while a market needs it, because there is one row per pair. Shoppers still see the store currency: showing and charging
market prices is the next release (`docs/plans/markets-currency-language-2026-11.md`), and markup and feeds keep the
store price. hreflang is per language only: a `?market=` URL is not a page. The language bar (localization's
`suggest_language`, off by default) decides in the browser from `link[rel=alternate][hreflang]`, `navigator.languages`
and the `morpheus_lang_choice` cookie, because pages are edge-cached and the same for every visitor; it floats over the
page (an in-flow bar added after paint is a layout shift) and skips crawlers that run scripts. Guarded by
`markets/tests/test_market_price.py`, `test_rates.py`, `test_save_market.py`, `test_dashboard.py`, `test_agent_tools.py`,
`core/tests/test_currency_convert.py` and `localization/tests/test_language_bar.py`.

**Convention — one sales figure (v0.157.0).** Every sales number a merchant or Linda reads comes
from `orders/reports.py`: `counted()` is an order placed and not cancelled (paid, its card held, or an
offline method paid later; a paid order whatever its status, since Stripe's webhook left older ones
'pending'), never one left unpaid at checkout, cancelled, or whose hold was given back; `net_sales()` is
their totals minus the refunds processed on them, in the currency most of them carry (others are
reported apart, never added in). The home tiles, the Sales page, Analytics' Traffic page, forecast and
cohorts, Pulse, Contacts and both of Linda's sales summaries read it. A contact's stored purchase count
and lifetime value (the Contacts sort, RFM, Linda's customer tools) are the same rule per customer
(`by_customer`), written by orders through `customers.services.set_cdp_metrics` after each order event
commits and for everyone nightly; they used to add each paid total and never take a refund off. Each
report had its own rule before: most counted every order, cancelled and unpaid ones too, the cohorts and
Pulse filtered on statuses no order has ('paid', 'completed'), one tool left out cash on delivery, and the
Sales page printed "$" on euro stores. A new report reads the same functions, never `Sum('total')` over
`Order.objects`. Still on their own rule: loyalty tiers (they decide perks) and the event-based
attribution. Guarded by `orders/tests/test_net_sales.py`.

**Convention — a product's story is controlled from its editor, and `page.leave` never starts a visit
(v0.206.0).** webstories keeps what the merchant chose (shown, in search, pages left out, wording) in
`WebStory.in_search` / `controls`, and `ensure_story` applies it to every rebuild (`webstories/controls.py`);
Linda switches a story and its pages (`webstories.set`) but cannot write its wording. The Traffic page and
`analytics.traffic_report` read one report (`analytics/traffic.py`). Guarded by
`webstories/tests/test_story_controls.py` and `analytics/tests/test_traffic_report.py`.

**Convention — a visit's source is its own first page (v0.158.0).** The pageview beacon stores where a
visit starting on that page came from (`payload['arr']`, from `analytics/sources.py:classify`: the link's
utm tags or a paid click id, else the referring site, a search engine, social or webmail site, AI assistant
or other site; nothing when the referrer is the store itself or a payment page; a paid click id beats a
bare `utm_source`, an explicit `utm_medium` beats both). The page the consent banner reloads takes the
carried entry and clears its cookie, so a session's first page within two minutes of its creation that
names no arrival takes the session's saved referrer (`services._first_page`). `roll_daily` replays the
day into one `AnalyticsVisit` per visit (`analytics/visits.py`) under its first page's arrival; a visit
that runs past midnight keeps the previous day's row. The Sources page, its card, `analytics.traffic_sources`
and the home tile's AI visits (`top_sources`, `ai:<name>`) read those rows, and a visit's sales are its
orders through `orders.reports.net_by_order`. Until v0.158.0 the source was the visitor's: the two-year
cookie kept the first visit's referrer and tags, so someone who first came from Facebook read as Facebook
for two years, and an untagged referral was no source at all. The beacon never writes a key the server sets
(`views._SERVER_KEYS`: `v`, `arr`, `src`, `order`, `results`): it used to copy any key it was sent, so a
forged `v` added cookieless visitors. Guarded by `analytics/tests/test_traffic_sources.py`.

**Convention — Google's numbers come from the store's Search Console property, read by a service
account (v0.159.0).** The merchant pastes a service account's JSON key into seo's `search_console_key`
(write-only) and adds its email as a user of the property. `seo/search_console.py` signs the token request
itself and sends it only to Google's fixed token address, never to the key's `token_uri`, which an edited
key could point anywhere. The nightly `seo.search_console_pull` fetches settled days (two days back): 90
the first time, then the last week again, and keeps 16 months of `SearchConsoleRow`. Each day has a `total`
row beside its query and page rows, because Google leaves rare searches out of the query rows, so they add
up to less. A page row is one of the store's paths, as analytics files a landing page: www and the bare
host, and every query string, are one row, and another host's pages are dropped (a domain property holds
every subdomain). The totals and queries stay the property's, so a domain property's count its other
subdomains, and the page says so. Tracked keywords take Google's impression-weighted position from the rows;
nothing wrote `last_position` before. A page's visits and sales come from analytics through
`LANDING_PAGE_TRAFFIC` (organic, google), so seo imports no analytics code. URL inspection accepts only the
store's own host. A failed fetch keeps the stored rows, and its reason shows on Search performance and in
`seo.search_performance`. Guarded by `seo/tests/test_search_console.py`.

**Convention — an image states its size, and page speed is measured in shoppers' browsers (v0.159.1).**
`{% seo_responsive_image %}` writes the width and height of the variant it serves, read from the file
(`seo.services.images.image_size`, cached per file and modification time; only the store's own media and
static files), plus `data-sized`. seo's `global_head` rule `:where(img[data-sized]){width:auto;height:auto}`
has no specificity: a theme that sizes the image keeps its rules, and an image no theme sizes keeps the size
it had, while the browser still knows its ratio before it loads. Never print a listing photo as a raw
`<img src="{{ x.url }}">`; the travel themes did on every card. `og:image:width`/`height` come from the same
file, only for the store's own host. A page with no share image falls back, after the merchant's defaults,
to its first listed item's image (`pages/resolve.py:_first_item_image`, a queryset read with a LIMIT, since
the head renders before the body). The web-vitals beacon is seo's `global_below_body` block, so every theme
sends it once and it leaves with the app; never put one in a theme. Readings go to `WebVitalSample`
(`seo/web_vitals.py`): crawlers and test browsers dropped (`is_crawler_user_agent`), at most 5,000 a metric a
day, p75 over 28 days in Google's units (LCP s, INP ms, CLS), pruned nightly by `seo.prune_web_vitals`. A
travel map loads Leaflet only once it nears the screen (`booking_marketplace/_leaflet_map.html` in each travel
theme). Guarded by `seo/tests/test_images_and_speed.py` and
`booking_marketplace/tests/test_theme_images_and_maps.py`.

**Convention — a page names only the languages its content is in (v0.160.0).** Montenegro and Croatia
served every product, experience, place and hotel under `/sr/` or `/hr/` in English while the head claimed
both languages (hreflang en + sr, a self-canonical on `/sr/x/`, `inLanguage: sr`). The apps that own content
say what is translatable through `TRANSLATABLE_CONTENT` (catalog: Product, an experience's text included;
booking_marketplace: Place, Property, Event; cms: a Page whose body it renders, never one built from sections),
and `core/i18n/services.py` holds the rule: a page about one object exists in a language only when the object
has a **reviewed** translation there of every registered field it fills (`content_languages`; the default
language always counts, a page with no registered object keeps every language). Elsewhere `/sr/x/` names `/x/`
as its canonical (a merchant's own canonical still wins; never `noindex` beside it), `/x/` names only the
languages the object has, and `og:locale` / `inLanguage` name the language shown. A view overlays the reviewed
text on the instance it renders (`overlay_translation`: complete objects only, one query per list), and a
`pre_save` receiver on every model puts the original text back first, so a save in the same request can never
write Serbian into the English columns. A place's or event's page names its object as `seo_content_object`,
because a `seo_object` would change its English head. On a translated object the head reads the object's own
fields, never the English `SeoMeta` row or a title pattern. A person's text is reviewed (the Translations page,
`i18n.set_translation`, `i18n.translate_product`, GraphQL `setTranslation`); an AI draft
(`localization/drafting.py`, the guarded provider) is `reviewed=False`, never shown nor counted, never replaces
reviewed text, and keeps `is_machine_translated` once approved. Reviewed text is under the merchant's editorial
control, so it carries no AI-text mark (EU AI Act Art. 50(4)). The sitemap is unchanged: it lists default-language
URLs and claims no other language; hreflang lives in the head. The site audit reports an untranslated page as
"Not yet translated" (its `/sr/` copy canonicalises to it), not as missing alternates. `Content-Language` names
the active language, and `locale/sr` carries Django's Latin `sr_Latn` date names (Django's `sr` is Cyrillic).
Guarded by `seo/tests/test_honest_languages.py`, `core/i18n/tests/test_honest_content.py`,
`booking_marketplace/tests/test_translated_pages.py`, `storefront/tests/test_pdp_translation.py`,
`localization/tests/` and `markets/tests/test_content_language.py`.
Since v0.191.0 a spec may also say:
- `title_field`: what the editor lists the object by.
- `language_field`: the column naming the language the object is written in. cms's `Page.language`
  (blank = default) puts a Serbian article in `/sr/journal/` and the sitemaps under `/sr/`, and keeps
  it out of the English journal. It is never offered for translation (`translatable_into`).
  Two articles that say the same in two languages are linked by `Page.translation_of` (always the
  original; set only through `cms.services.link_translation`). `linked_articles(page)` is what the
  language switcher (`next_in_<code>`) and hreflang (`seo_language_urls`) read; live articles only.
- `with`: the other objects its page shows. An experience page is the listing's "Experience details"
  plus its Product's text, so it exists in a language only when both are translated. The detail view
  names the listing as `seo_content_object`, because its `seo_object` is the Product.

Two list kinds hold JSON lists as text a translator edits: `lines` (one item per line) and
`pairs:<a>,<b>` (a blank line between entries; the first line is `a`, the rest `b`). The overlay
shows them as lists that keep each entry's other keys (an itinerary step's time), so templates keep
their loops. A visitor-facing date is `core.i18n.dates.format_day` or booking's `|booking_day`,
never `|date`. An outside translator (an API token on `/mcp/admin/v1/`, v0.192.0) works through
`i18n.translation_status` → `i18n.source_text` → `i18n.set_translations`. A token there sees Linda's
built-in list plus `agent_mcp/servers.py:ADMIN_REGISTRY_TOOLS`, never the whole registry. Since v0.239.2 that
list also holds `cms.get_page` / `cms.create_page` / `cms.update_page`, so a content system writes pages, and since v0.239.3 the menu tools; cms hands templates a `footer` menu beside `header` and `mobile`, which Hyper's footer shows (`cms/tests/test_pages_over_mcp.py`). A
registered object refuses a field or language its page would never show
(`services.translation_problem`), over MCP and GraphQL alike. Guarded by
`core/i18n/tests/test_translator_tools.py`, `core/i18n/tests/test_list_fields.py`,
`booking_marketplace/tests/test_experience_details_translation.py` and
`cms/tests/test_page_language.py`.

**Convention — a breadcrumb is one list, rendered twice (v0.161.0).** A view's `breadcrumb_items` is
the trail: the head builds the BreadcrumbList from it and `{% breadcrumb_trail %}` (storefront) renders the
visible one from it, with the same urls moved into the page's language tree, site-relative in `href`. A
theme restyles it by overriding `storefront/_breadcrumb_trail.html` and loops over `breadcrumb_items`; it
never writes a trail of its own. Until v0.161.0 every product page's markup named `/products/?category=`,
which canonicalises to `/products/`, while the themes showed `/category/` or `/genre/` links, another
catalogue label and no product, and the travel listings marked up a trail they never showed. A category
crumb is the category's page and its active parents (`storefront/breadcrumbs.py`); the product page asks
`PRODUCT_BREADCRUMB_CATEGORY` first (book_product answers with the book's genre page). The last item is the
page itself, unlinked, and keeps its url in the markup. A page that knows a better address than its request
hands it to the head as `seo_canonical` (`SeoPage.canonical`; a path or the store's own host, and a
merchant's canonical still wins): `/bookings/?region=kotor&category=boat-tours` names
`/regions/kotor/boat-tours/` (booking_marketplace's `landing.py`; a query, date, guests, sort or later page
keeps `/bookings/`). A page canonicalised onto another path declares no hreflang, prev/next or graph of its
own. Guarded by `themes/test_breadcrumb_trail.py`, `booking_marketplace/tests/test_breadcrumb_trail.py` and
`test_region_landing.py`.

**Convention — a booking is a conversion, and its owner says so once (v0.162.0).** booking_marketplace
fires `ENQUIRY_CREATED`, `BOOKING_CREATED` and `BOOKING_CONFIRMED` (`core/hooks.py`) from
`transaction.on_commit`, once per row, in one shape (`booking_marketplace/conversions.py`: kind, reference,
value, items named as stored, never as translated, product, customer, service date, request). A confirmation
fires only on a pending→confirmed move under a row lock (`services.set_booking_status`, the host page's one
path), with no request; a booking created confirmed (every stay) fires both at once. Subscribers read the
kwargs, never the app's models: analytics records them as kinds `lead` and `booking`, with value, lead time
and filters in the payload and **never as revenue** (sales stay orders); tracking sends GA4 `generate_lead`
and `purchase` (transaction = the booking's reference, under the existing `purchase` switch). One sender per
event: with a Google tag on the guest's page the push waits in their session for the next HTML page
(`{% tracking_queued_events %}` in `global_below_body`), which then answers `Cache-Control: private, no-store`
through `core.storefront_cache.keep_private`, honoured by both cache layers; otherwise, and always for a later
confirmation, the Measurement Protocol, joined by the GA ids and the consent stamped on `Booking.metadata`
when it was made, and sent not at all without them. A search with any input (words, region, date, category,
guests) fires `SEARCH_PERFORMED` with `filters`, first page only; a word ranker skips the empty query. The
Funnel page's presets come from `ANALYTICS_FUNNELS` (analytics' `shop`, booking_marketplace's `bookings`, the
default on a store that sells no goods). Meta CAPI and Ads conversions are not sent for bookings. Guarded by
`booking_marketplace/tests/test_conversions.py`, `analytics/tests/test_conversion_events.py` and
`tracking/tests/test_conversions.py`.

**Convention — a listing's claims come from their owners (v0.163.0).** Every claim a product page,
feed or sitemap makes has one source, and while the source is empty the claim is omitted:
- Shipping: the store's `hasShippingService` on the Organization comes from the shipping app's flat and
  free-over rates, and only while the store ships goods. The handling time is the merchant's
  (`handling_days_min`/`max`, `handling_cutoff_time` on the Shipping page, unset by default) and goes on that
  service and on every offer's `deliveryTime`; transit is the rate's `estimated_days`.
- Returns: returns_portal's `return_fees` (with `return_shipping_fee` for a fixed fee) and the method and
  refund ticks. One policy object goes on the Organization and on every offer.
- Brand: `catalog/brand.py:product_brand` fires `PRODUCT_BRAND` (book_product answers with the
  publisher), else catalog's `default_brand`. It never uses product_safety's manufacturer or the seller's
  name, and there is no "Generic". The channels' own `default_brand` is gone (plugins 0007 copied the value).
- Variants: `catalog.variants.variant_axes` (the size field and variant attributes named size, colour,
  material or pattern). `variesBy` lists the axes that differ, and each member states its own values.
- Articles: `articleBody` is `core.text.plain_text`, clipped under 5,000 characters. The image is the
  article's own (metadata cover, then the body's first `<img>` or markdown image), or none.
- Sitemap: an entry may carry `images` (at most six, absolute, never under a private media prefix), which
  the image sitemap lists for every entry, not only products. Its `lastmod` is the owner's `updated_at`
  (Place, Property and Event have one since v0.163.0; null means none is claimed). A one-off event leaves the
  sitemap once its last day has passed.
- Events: no Event node once the stored edition is over, annual or not.

The schema editor's blocks (`SeoMeta.schema_blocks`) join the page's graph (`schema/graph.py`). They never
did before, because `{% seo_meta %}` is shimmed under the head contract. A type the store writes itself
(`schema_types.OWNED_TYPES`) is refused at save and skipped at render, as is a type Google dropped
(`RETIRED_TYPES`: listed for deletion). Linda edits blocks through `seo.schema_blocks` and
`seo.set_schema_block` / `seo.delete_schema_block` (approval). Cut text with `core.text.clip`, never a raw
slice. A title never carries the brand twice (`meta._without_brand_suffix`), and a long one drops its last
part whole. Guarded by `shipping/tests/test_organization_shipping.py`,
`returns_portal/tests/test_return_terms.py`, `catalog/tests/test_brand.py`, `test_variant_axes.py`,
`seo/tests/test_schema_editor.py`, `test_article_markup.py`, `test_sitemap_images.py` and
`booking_marketplace/tests/test_listing_claims.py`.

**Convention — what a request asks twice, it keeps on the request (v0.243.1).** A value several readers need in one
request is read once and kept on the request `core.errors.context.current_request` names (never in a module, never
across requests): the settings row (`StoreSettings.current()`, never `objects.first()`), seo's `site_settings()`, the
tracking settings, the role enforcement mode (kept beside the settings dict it was read from, so a save in the same
request is seen), `translatable_specs()`, the enabled dynamic blocks (`dynamics.services.enabled_blocks`). Outside a
request every call reads, so a test that calls a helper directly sees no memo. An app's settings read opens a savepoint
only inside a transaction (`plugins.base._in_transaction`): outside one it was a BEGIN and a COMMIT beside each SELECT.
`fire()` works out who will read a payload (a matching webhook endpoint, the outbox) before it serialises it. The rate
limiter counts with one `incr`. A GraphQL text is parsed once (`api/parsing.py`), and only a short one is kept. Measure
before and after with a statement spy (`connection.execute_wrapper`): `request_started` empties Django's query log, so
`CaptureQueriesContext` around a test-client request counts nothing useful once a middleware resets it. Guarded by
`core/tests/test_hot_paths.py` and each app's own (`seo`, `markets`, `tracking`, `dynamics`, `ai_assistant`).

**Convention — a visit's country is one function, and no address leaves the store (v0.231.0).** `core/geo.py:country(request)`
answers for analytics, the sale-country rule and markets: Cloudflare's `CF-IPCountry` (not `XX` or `T1`), else the
visitor's address (`core.ratelimit.client_ip_address`, public addresses only) looked up in DB-IP's free country file at
`GEOIP_COUNTRY_DB` (`/app/geo/country.mmdb`). The image fetches it at build (`python -m core.geo_fetch`, never failing the
build) and `core.tasks.update_geoip_database` refreshes it twice a month in the worker, which shares the `geo_data` volume with
web (a refresh in the worker's own filesystem would never reach a request); a file replaces the old one only once it opens and
answers a lookup. Hyper, Irving and Dawnchild sent no Cloudflare label, so their Countries report was all "Not known". Never
read `HTTP_CF_IPCOUNTRY` in an app, and never send an address to an online lookup. Its licence (CC BY 4.0) asks for the
"IP Geolocation by DB-IP" credit beside the countries it fills (both analytics country reports, while the file is in use).
Tests read no file (`GEOIP_COUNTRY_DB` is empty under tests) and patch `core.geo._reader`. DB-IP answers 403 to urllib's
own user agent. Guarded by `core/tests/test_geo.py`.

**Convention — a store fact comes from the app that owns it (v0.218.0).** `core/store_facts.py:collect()`
fires `STORE_FACTS`; returns_portal (return window and postage), shipping (countries and delivery days),
payments (methods offered), orders (guest checkout) and catalog (the currency products are priced in,
never `StoreSettings.primary_currency`, whose default is USD) each add theirs from their own settings and nothing
while the source is empty. llms.txt and agents.md print it as "Store policies" and Linda reads it with
`store.facts`, so the three cannot disagree. The ACP manifest names `completeCheckoutSession` and a payment
handler only while `payments_enabled` is on. The list is public: a setting no page shows
(`support_phone`) never goes in it (v0.218.1). Guarded by `core/tests/test_store_facts.py`.

**Convention — the audit checks what the markup claims (v0.164.0).** The site audit
(`seo/services/site_audit.py`, nightly and on demand) renders every sitemap URL and reads each
Product node's offer back against the page and its owners:
- the price is in the page's visible text, as `|money` prints it in the page's language or as a
  plain decimal (`markup_price_not_on_page`);
- it is the price `core.pricing.apply_price_filter` gives now, variants matched by SKU
  (`markup_price_stale`: a page cached before an edit);
- the availability is `plugins/feed_mapping.availability_to_schema`'s (`markup_availability_wrong`);
  never for a service, whose sessions answer;
- every image answers 200 with `image/*` (`markup_image_broken`); another host's is counted, never
  fetched;
- og:image's declared size is its file's (`og_image_size_wrong`, `seo.services.images.image_size`).

A claim it cannot match to a row (no SKU, no product slug) is counted
(`checks.products_without_owner`), never guessed: a wrong owner turns a true claim into a finding.
Links: one hop to a redirect is `link_to_redirect`, two or more `redirect_chain` (at most 5 hops,
never off the host). A redirect that ends at sign-in is the door to an account page, not a detour.
`orphan_page` (a sitemap page nothing links to) is named only after a whole-sitemap scan, with
listing pages followed through rel=next; a partial scan says why in
`checks.orphans_skipped_because`. Its extra requests use their own client, are cached per run and
capped, and stop 300 s before the task's 1,800 s soft limit; `checks` and `measured` say what ran.
A scan is queued once (`queue_site_audit`: refused while one runs and for ten minutes after the
last), from the Overview button (`seo.write`) or Linda's `seo.run_site_audit`; she reads it with
`seo.audit_results`. Index rules and title patterns save through one function each
(`services/index_rules.save_index_rule`, `services/templating.save_template`), called by the page
and by `seo.set_index_rule` / `seo.set_template` (approval). A pattern naming a token the store
cannot fill (its fields, the site's, a metafield key it holds, `SEO_TEMPLATE_TOKENS`) is refused
with the list; it used to render empty. And `core.authz.enforce()` returns the 403 to send: a bare
call denies nothing (feedback's ticket status until v0.164.0). Guarded by
`seo/tests/test_site_audit_claims.py`, `test_audit_tools.py`, `core/tests/test_enforce_return_used.py`
and `feedback/tests/test_feedback.py::TicketStatusPermissionTests`.
Since v0.203.0:
- A link whose target, or the end of its redirects, answers 404, 410, 5xx or raises is `broken_link`.
- A page whose canonical names another of the store's pages that is not there is `canonical_broken`;
  one that redirects is `canonical_redirects`.
- A canonical a person writes (the SEO card, GraphQL `upsertSeoMeta`) goes through
  `services/canonicals.problem`. It fetches the store's own page in process, never another site's,
  and refuses only a 3xx, 404, 410, 5xx or a raise. Any other answer (a firewall's 403) is not the
  store's to judge. The card saves the rest and shows why; it checks only a value that changed.
- A dotbooks product's canonical named a route with no page, and the product left the index with its
  structured data. It lived in `Product.canonical_url`, which the card shows when its row is empty,
  so clearing the box did nothing. Clearing a box the form posted empty now clears the object's own
  column too (`panel._clear_native`); a box the form never sent clears nothing.
- The store's own fetches carry `INTERNAL_REQUEST_ENVIRON_KEY`, so seo's middleware neither logs
  their 404s nor counts their redirect hits: the audit used to fill the 404 log the merchant reads.
- `search_console.opportunities` (the page's Quick wins, Linda's `seo.opportunities`) judges against
  the store's own rows: queries at positions 8–20, pages on page one under half the click-through
  rate of the store's other pages in the same position band (skipped while those have under 300
  impressions), and pages that lost clicks against the period before (only when that period has data).

Guarded by `seo/tests/test_canonical_checks.py`, `test_broken_links.py` and
`test_search_opportunities.py`.

**Convention — an order is cancelled through one rule, and only before any of it leaves (v0.180.0).**
Every door cancels through `orders/cancellation.py:cancel_with_refund`: the customer's account, the
order page, the bulk action, Linda's `orders.cancel` and `orders.update_status`, and GraphQL
`cancelOrder`. Until v0.180.0 the account refunded a paid order in full and the other doors cancelled
from any status (a delivered order too) and left the money as it was. The FSM's `cancel` leaves
pending, confirmed, processing and fulfilled only, and `can_cancel` also refuses a fulfilled order with
a recorded parcel (with `fulfil_marks_shipped` off, an order whose parcels have all left stays
fulfilled): cancelling one re-credits gift cards, points and store credit in full and releases stock
that has gone. `mark_refunded` never moves a cancelled or refunded order (`record_external` keeps a
cancelled order cancelled; the narrowed transition would otherwise roll the recorded refund back). The
money follows two orders settings: `staff_cancel_refund` (`keep` | `refund`) and `customer_cancel_paid`
(`refund` | `contact`). What is paid back is the total less every refund recorded on the order, paid
back or still waiting; a customer's cancel always settles through the payment method (never
`offline_refund_default`'s external or store credit); a held card is released by the payments app on
ORDER_CANCELLED, never refunded; and Linda's cancel obeys the agents' per-refund cap before anything is
cancelled. The cancel commits before the refund, so a failed refund leaves the order cancelled and says
so (`Cancellation.refund_state`). A paid order's cancel puts its sold units back on the shelf
(`InventoryService.release_reservation`): it used to release the reservation a second time, freeing
other orders' holds. Never call `order.cancel()` from a door. Guarded by
`orders/tests/test_cancel_refunds.py`, `admin_dashboard/tests/test_order_cancel.py`,
`storefront/tests/test_order_cancel.py` and `inventory/tests/test_release_idempotent.py`.

**Convention — an order's lines are edited through one function, and only while nobody has paid (v0.201.0).**
`orders/editing.py:edit_order` serves the order page's Edit items screen (orders' own view, reached from
an `ORDER_DETAIL_PANELS` panel) and Linda's `orders.edit_lines` (approval). It refuses a paid or held
order, one with a parcel, a refund or an exchange, and whatever an app vetoes through
`ORDER_EDIT_BLOCKERS` (gift_cards, loyalty_points and store credit: the tender was sized to the placed
total; marketplace: the vendor shares; payments: a card intent exists for the placed amount, and a
declined one stays confirmable, or one is being asked for right now: `routing.create_payment_intent_for`
reads the total again under the order's row lock and writes `metadata['payment_starting_at']` there,
because the payment's row is written only when the gateway answers. The mark is on the order, never in
the cache: production's cache ignores errors, so a mark kept there can silently not exist). A copy of the
order loaded before another edit is refused: every amount is compared under the lock, and so is the
count of edits (`metadata['line_edits']`), since two edits can leave the total where it was. A paid
order is out on purpose: the payment apps know one amount per
order (`routing` charges `order.total`, `/pay/` refuses a paid order, a second succeeded payment fires
`ORDER_PAID` again), and lowering `total` beside a recorded refund would count the difference twice in
every `total − refunds` (reports, `cancellation.refundable`, the refund ceiling). Pricing keeps what was
agreed and never re-runs promotions: a line keeps its unit price (more units too), the discount stays
in proportion to the goods that stay (`_compute_refund`'s rule) and belongs to the units it was given
on (`metadata['discounted_units']`: units an edit adds carry none, so taking them off again takes none
away), added goods cost today's price and obey the cart's pre-launch rule,
shipping stays unless the merchant types another amount, tax comes from `ORDER_TAX_QUOTE` (the tax
app, `raise_errors=True`), and whatever the placed total held on top of its four parts stays. Only
goods that ship can be changed or added, judged by kind as well as by the "ships" switch (a download
left as shipping is still delivered by its own app); a download and a gift line stay. A SKU is taken
as typed before its case is forgiven, and one that could mean two things is refused. Stock: each of
`reserve_for_order` / `commit_for_order` / `release_reservation` runs once per reference, so an edit
calls `ORDER_REBUILD_STOCK`, where inventory releases the order's holds and makes them again under
`<number>#e<n>` (`_stock_reference`), which a later payment or cancel reads; a short, or a hold that
could not be given back, raises and rolls the whole edit back. An edit that leaves nothing to hold
makes no new reference, so `commit_for_order` never sells a reference that was released (a cancelled
order paid late sells nothing either). Never write `OrderItem` rows of a placed order any other way.
Guarded by
`orders/tests/test_editing.py`, `test_edit_screen.py`, `inventory/tests/test_edit_rebuild.py` and each
blocker's `test_edit_blocker.py`.

**Convention — a store's logo, symbol and browser icon are its own data, and every surface asks `core/brand.py` (v0.202.0).**
The merchant uploads them under Settings → General (the dashboard's one uploader; `StoreSettings.logo`,
`symbol`, `favicon`, plain `FileField`s because a logo is usually an SVG). Until v0.202.0 the two columns
that existed had no editor on a live store (only Django's admin, which is mounted in DEBUG), two travel
themes typed a monogram and a wordmark, Irving's drawer and footer drew a square whatever was uploaded,
every theme linked a tab icon of its own while the PWA block added the bookshop's beside it, and order
emails were headed "Morpheus". Readers: themes take `STORE_LOGO_URL` (with `STORE_LOGO_WIDTH` / `HEIGHT`)
and `STORE_SYMBOL_URL` from the context and write their icons with `{% brand_icons %}` alone (a theme
template never writes `rel="icon"`); the tab icon is the favicon, else the symbol, else the theme's
`fallback`, else `/favicon.ico`; the home-screen icon and the manifest are the symbol (pwa's own until
one is set; a phone is never handed an SVG, and a symbol with clear parts goes to the home screen as an
opaque copy, `brand.touch_icon`, because iOS paints them black: v0.202.1); emails show the logo by its absolute address, never an SVG,
else the store's name (`{% store_brand as brand %}`). Each image is optional and a store with none looks
as it did. An SVG is checked, not cleaned (`check_svg`: UTF-8 only, plain drawing elements only, no
script, event attribute, link, embedded file, processing instruction or DOCTYPE beyond the public SVG
one; a style may reach nothing outside the file, and a backslash in one is refused because a CSS escape
spells `@import` past a reader of plain text; refused with the reason), shown only through `<img>`, and
`core.media` serves every uploaded SVG under `Content-Security-Policy: sandbox`. A replaced or removed
file stays on disk: emails already sent show it by its address, and a freed name would be reused while
every cache still held the old picture. Linda reads with `store.brand` and sets one from the store's own
media with `store.set_brand_image` (approval; a full address's host is ignored, never fetched). **A
logo written into a theme's templates, or set on a live store by hand, is gone at the next deploy:**
Montenegro's approved logo was applied that way on 2026-11-26 and the typed monogram was back three
days later. A theme drawn for one store ships that store's artwork in its folder and names it in
`MorpheusTheme.brand_images`; `core.brand.adopt_theme_images` (core's `post_migrate`, never under tests)
asks the theme saved as active (`ThemeConfig`), since a migrate serves no request and the registry
learns the saved theme only from the request middleware, and copies each into the store's settings once, while that image is empty or holds a file the theme names in
`brand_replaces`, and writes down what it took by digest in the theme's config, so an image the merchant
removed or replaced is never put back. It changes nothing on a store with no settings row (creating one
would name the store "Morpheus Store"). Guarded by `core/tests/test_brand.py`,
`themes/test_brand_images.py`, `admin_dashboard/tests/test_brand_settings.py`,
`pwa/tests/test_brand_icons.py` and `core/assistant/tests/test_brand_tools.py`.

**Convention — a withdrawal from the contract is one rule, and a guest learns nothing from it (v0.181.0).**
EU CRD Art. 11a (in force since 19 June 2026): a "Withdraw from contract here" function for the whole
period, two steps ("Confirm withdrawal" submits) and an acknowledgement on a durable medium with the date
and time. orders owns the rule and the record (`orders/withdrawal.py`, `WithdrawalNotice`); returns_portal
owns the page (`/withdraw/`), its two settings (`withdrawal_function`, off by default; `withdrawal_days`,
never under 14), the links (the order email through `ORDER_EMAIL_LINKS`, the order page's
`account_order_actions` slot, `footer_legal`), the acknowledgement email (on `ORDER_WITHDRAWAL_REQUESTED`,
after commit; `acknowledged_at` is stamped from `EMAIL_DELIVERED`, which `deliver_email` fires for a
tagged message once it is sent, and only when it reached an inbox: `send_templated_email` is fail-soft
and queued, so its return proves nothing) and Linda's `returns.list_withdrawals` / `returns.process_withdrawal`
(approval, under the per-refund cap). A line has no right when it is a service, or a download whose
waiver was accepted at checkout once the order is paid or placed offline; goods count from delivery (a
parcel's `delivered_at`, else ORDER_DELIVERED, else dispatch plus 30 days) and are open while any is still
to leave, downloads from `placed_at`. The notice is stored first, under the order's lock; then an order
whose every line may be withdrawn and that `can_cancel` goes through `cancel_with_refund(withdrawal=True)`
(a full refund through the payment method, whatever either cancel setting says), and anything else opens
a return (`reason='withdrawal'`), once. A guest's details are looked up only on "Confirm withdrawal",
by order number AND email, the last page reads the same whether or not they matched, and both steps are
rate-limited and bot-checked (`withdrawal`); only a visitor who holds the order (their account, or the
email's token link) sees its lines. The return branch reads the order again under its lock, so a
staff cancel or another withdrawal in between opens no return. The checklist and the nightly health
check say when a store in the EEA has it off, or has no sending email. Guarded by `returns_portal/tests/test_withdrawal.py` and `themes/test_withdrawal_link.py`.

**Convention — a merchant action names Linda's tool next to the view (v0.182.0).** ADR 0039's rule
(every merchant action ships with its agent tool, or says why not) is checked by
`scripts/check_agent_coverage.py` (stdlib `ast`, in CI's lint job, the count in the step summary). It
finds every module-level view under `plugins/`, `core/` and `api/` that is staff-gated
(`@staff_member_required`, `@staff_required`, `@require_capability`, `@superuser_required`, or a `DashboardPage(view='dotted.path')`
the dashboard router serves to staff) and accepts a POST (`@require_POST`, `@require_http_methods` with
POST, or a body that reads `request.POST` / `FILES` / `body` or compares `request.method` with
`'POST'`). Each must be in its module's literal `AGENT_TOOLS = {'view': 'tool.name' | 'none: <reason>'}`,
the tool registered by name somewhere (`@tool`, `Tool(...)`, `register_tool`), or it fails; so does a
key that names no such view. The settings panel's save is `settings.set`. The 231 views without a tool
when it shipped are in `scripts/agent_coverage_baseline.json`, which only shrinks (`--save` in the same
change); P10's batches repay it. Map a view only to a tool that does the same thing: a tool that does
part of a form (the product editor and `catalog.update_product`; the order notes form, which replaces or clears the notes, and the append-only `orders.add_note`) leaves the view in the baseline.
`none:` is for what an agent must never do (a person's own sign-in, a second factor, API tokens), never
for "not built yet". Guarded by `core/tests/test_agent_coverage_check.py`.

**Convention — a return closes by its outcome (v0.188.0).** What may come back is one rule,
`orders/returns.py:returnable_lines` (paid, a line that ships, sent in a parcel, inside the window
counted per parcel from `delivered_at`, else shipping plus the transit allowance, and not already in
an open return); `ReturnService.create_request(window_days=…)` checks it again with the order locked.
The customer's pages, emails and choice (`ReturnResolution`: refund, store credit, or another edition
of the same product that ships, at an equal or lower list price in the order's currency through checkout's own pricing: a coupon or gift card never makes it dearer) are returns_portal's, at the old `/account/returns/`
paths plus `/returns/start/` for a guest (order number and email, or the order's token). Staff close a
return with `ReturnService.close(outcome=…, exchange=…, fee=…)`; the dashboard reads the choice through
`RETURN_RESOLUTION`, so it imports nothing from the app. An exchange is its own order
(`orders/exchange.py`, `source='exchange'`, `metadata['exchange_of']`), made only once the old goods
arrive: free, it is paid at once and fires no `ORDER_PLACED` or `ORDER_PAID` (no sale happened, so no
analytics, ad conversion or loyalty points, and `reports.counted` leaves it out), so inventory turns its reservation into a sale on
`return.refunded` instead; with a fee still owed it stays unpaid, the customer gets the payment link,
and an unpaid one the sweep cancels refunds the return instead (`exchange.refund_unpaid_exchange`, in
orders so it happens with the portal off; the goods' value less what the return already paid back). A sold-out or dearer
edition is refunded, line by line, and the closing email says which. `return.refunded` carries plain
dicts so its webhook payload serialises. Guarded by `orders/tests/test_returnable_lines.py`,
`test_return_close.py`, `returns_portal/tests/test_policy.py`, `test_return_pages.py`,
`test_return_emails.py`, `inventory/tests/test_exchange_stock.py` and
`admin_dashboard/tests/test_return_close_form.py`.

**Landmine — a queue nothing drains looks like a feature, and draining it mails the backlog
(v0.189.0).** post_purchase queued a tracking, delivery, review and survey step for every order on
every store for months, while `post_purchase.process_due_steps` was never in the beat schedule, so
nothing went out and the guide said so. It is scheduled now, and three rules keep that safe: every
step is a setting that starts off (the store's behaviour so far: no email); a step more than
`tasks.MAX_LATE` (3 days) past its time is skipped (`error='late'`), never sent, so switching one on
does not mail old orders; and the review request and the survey are marketing, sent only when
`core.consent.allowed('marketing', order=…)` and the address is not in `JourneyOptOut` (RFC 8058
pair; the GET page asks, a POST records, because link scanners fetch every GET). Each step is
claimed under a row lock, so overlapping runs send it once, and the steps that can never go (late,
switched off) are skipped in bulk first, or a store's backlog filled every batch of 100 until the
steps coming due were late too. The app sets `config_fresh_s`: the worker reads the switches, and
without a window it kept the ones it first read until the next deploy. A step is `sending` once handed to
the mail queue and `sent` only when `EMAIL_DELIVERED` names its tag (`journey:<pk>`), because
`send_templated_email` swallows a refused enqueue; one silent for an hour is queued once more, then
failed. The arrival check is queued
on `ORDER_DELIVERED` only: counted from shipping it asked "did it arrive?" before the parcel had. The tracking step is dropped: core's
shipping email carries tracking. Count clicks and orders, never opens: links carry
`utm_source=post_purchase`. Guarded by `post_purchase/tests/test_journey_emails.py`.

**Convention — a campaign reaches only the opted-in list (v0.190.0).** Campaigns are written on
the dashboard (`/dashboard/newsletter/campaigns/new/`) or by Linda (`newsletter.campaign_create`,
`newsletter.campaign_send` and `newsletter.campaign_cancel`, all `requires_approval`). They go through one module,
`newsletter/campaigns.py`, and the send stays `tasks.send_campaign`: its claim, its batches and its
`CampaignSend` ledger.

- An audience is the confirmed subscribers, or those in one RFM segment. The segment only narrows
  the list (`CUSTOMER_SEGMENT_EMAILS`, answered by customers, compared lower-cased).
- The body is sanitised on save and again at send.
- The campaign is rendered once per batch in the store layout, with `UNSUBSCRIBE_SENTINEL` where
  each recipient's link goes.
- Sending needs `marketing.write`; until v0.190.0 it needed only `marketing.read`.
- `scheduled_at` is read by the beat `newsletter.send_due_campaigns` (300 s). Until v0.190.0
  nothing read it. A campaign more than `MISSED_AFTER` (24 h) late goes back to draft, unsent.

Workflows' `email_customer` action sends `purpose: service` to whoever the event names.
`purpose: marketing` goes only when the newsletter answers `MARKETING_EMAIL_RECIPIENT` for the
address (a confirmed subscriber, with their RFC 8058 pair) and no consent refusal is stamped on the
order. Its text takes five placeholders from a fixed map and is never a template.

Found on the way: the workflow run snapshot kept model objects (`json.dumps(..., default=str)`
always succeeds). Saving a `WorkflowRun` therefore raised for every event that carried an order or
a customer, so none of those runs was ever recorded.

Guarded by:
- `newsletter/tests/test_campaign_{render,schedule,composer,tools}.py`
- `customers/tests/test_segment_emails.py`
- `workflows/tests/test_email_customer.py`

**Landmine — `CART_CALCULATE_BREAKDOWN` priority IS the money order; a *tender*
must run after tax+shipping.** The filter runs handlers lowest-priority-first
(`core/hooks.py`). Each handler sees only the fields earlier ones have set, so a
handler that reads `value['tax']`/`value['shipping']` at a priority **below** tax
(42) / shipping (30) reads **zero**. The live order is: coupon/promo (10) →
shipping (30) → member discount (40) → tax (42) → **loyalty points (45)** → **store
credit (46)** → **gift card (50)** → eco_impact (60). A **discount** (reduces
what's owed, may precede tax) differs from a **tender** (pays down the *final*
total): gift cards, points and store credit are tenders and MUST cap against
`subtotal+tax+shipping−discount`, so they sit at 45–50 — the last handlers. Shipping/tax/member each *recompute*
`value['total']` from the running fields, so whoever writes `total` **last** wins;
a tender at priority 50 must recompute `total` itself (nothing after it does).
(Deep-debug #7: the gift-card tender shipped inside `promotions.on_cart_breakdown`
at priority 10 and capped against the bare subtotal — the customer overpaid the
tax+shipping and the card balance was stranded. Fixed by moving it to its owner
`gift_cards.on_cart_breakdown`@50 + loyalty 15→45.) Tax sits at 42 since v0.149.0,
after shipping and the member discount, so it can tax shipping and nets each line's
pro-rata share of `value['discount']` — at 42 that holds merchandise discounts only;
the tenders fold into `discount` later and never lower the base. A new *discount*
goes below 42, a new *tender* above it. Prices that include tax put no tax in
`value['tax']` (every handler after it recomputes `total` from it): the included
amounts travel in `meta['tax_included']` to the order's `metadata`, and the invoice
and email print "Includes VAT". Guarded by `gift_cards/tests/test_breakdown_tender.py`
and `tax/tests/test_cart_tax.py`.

**Convention — one reading of a settings schema, and `format: password` fields are
write-only (v0.173.0).** `plugins/config_schema.py` is the only code that reads an app's
settings schema (its config schema plus its panel's): `coerce` (typed-in text to the
declared type, a list as JSON or comma-separated), `validate`/`errors` (type, enum, range,
length, list items), `is_secret`, `redact`, `agent_writable`. The dashboard's settings
save and panel fields, `Plugin.set_config`, Linda's `settings.set` / `settings.describe` /
`settings.list` and the MCP edge's argument check all call it; four partial copies had
drifted, and the panel saved a list as the text `[60, 1440, 4320]`, so cart recovery read
its defaults and ignored the settings after the list. `settings.set` refuses a value that
does not fit its declared setting; `set_config` still stores one and logs a warning, and an
undeclared key (apps keep internal state in their config) is stored as before. A secret
renders masked, is never pre-filled, a blank or `********` submit keeps it, and an agent
cannot set it. `x-agent-writable: false` on a property, or on a whole schema, keeps any
setting from `settings.set`; when both schemas declare a key, either one can make it secret
or the merchant's. Put it on anything that decides where the store sends a credential or
its model traffic (janus's model, provider, base URL, key, fallbacks; ai_assistant's
`*_base_url`; openai_shopping's `push_endpoint`), who signs in (staff_sso), whether roles
deny (rbac), the limits on agents (agent_core's guardrails), where database dumps land
(backups) and Janus's standing instructions. **A key no schema declares is judged by its
name:** one that reads like a secret or ends in `_url`/`_endpoint`/`_host` is the
merchant's, because ai_assistant reads `<provider>_base_url` for every provider and
declares only ten: until the review of v0.173.0, `gemini_base_url` and
`anthropic_base_url` were writable, so an agent could send the store's key to any server.
Guarded by `plugins/tests_config_schema.py` (every schema in the tree reads, its default
fits, every provider's address is the merchant's, a text setting named like a secret is a
password field), `test_settings_secret_masking.py`, `test_settings_save_by_schema.py` and
`core/assistant/tests/test_settings_list_redaction.py`.

**Interim disable-safety (v0.45.0): every remaining shell→optional-plugin
read is gated on `app_registry.is_active(<name>)`** — the ADR 0013 shape from
`account_credits`, applied across `storefront/views/{catalog,content,home,vendor}.py`
(book_product, metafields, product_videos, cms, crm, consent, marketplace) and
`admin_dashboard/views_split/*` + `forms/*` (cloudflare, seo, cms, ai_assistant,
ai_content, analytics, product_videos, metafields, marketing, draft_orders).
Views that only exist *for* a plugin (coupons, theme builder, video CRUD,
`orders/new`, email-template edit) return **404** when it is off. This is not
the end state — a `try/except`+`is_active` in a shell is still a shell→plugin
import (the pairs stay in the boundary baseline) — but the surface now
disappears on disable, which is what the litmus test demands. Guarded by
`storefront/tests/test_disable_safety.py` (toggles each plugin, GETs every
page, and asserts three surfaces vanish) + `admin_dashboard/tests/test_disable_safety.py`.
The right end state is still a contribution per surface (PDP gallery/facets,
journal, settings panels) — `docs/plans/boundary-debt-2026-07.md`.

**Landmine — a Celery task defined outside `<app>.tasks` never reaches the
worker, and the eager test suite cannot see it.** Autodiscovery imports only
each installed app's `tasks` module. A task defined anywhere else registers in
the *web* process (which imports it to call `.delay()`) and never in the worker,
which discards every message as unregistered — no queue backlog, no error in
the web logs. `core.emails.tasks.deliver_email` shipped this way: every order
and newsletter email from 2026-07-12 to v0.75.17 was enqueued and dropped (so
were catalog search sync and the query-embedding warm-up). Import such tasks
from the owning app's `tasks.py`. To check a live worker:
`celery -A morph inspect registered`. Guarded by
`core/tests/test_celery_wiring.py`, which boots a fresh interpreter the way the
worker does. The schedule has the same trap one level up: Celery loads its
config from Django settings on the first read of `app.conf`, which silently
replaced the `app.conf.beat_schedule = {...}` in `morph/celery.py` — so core's
jobs (error-log prune, update check, outbox drain, daily briefing) never ran
until v0.75.27, while every app's jobs did. Schedule into
`settings.CELERY_BEAT_SCHEDULE` (`core/tests/test_beat_schedule.py`). And a beat
entry must name the task's **registered name** — the explicit `name=` on the
decorator, not its module path: beat sends by name and the worker rejects an
unknown one silently as far as the schedule can tell. feature_adoption's hourly
flush shipped under its module path and no store ever got a `FeatureUsageDay`
row (v0.76.3); the same test now asserts every scheduled name is registered.

**Landmine — Django's test client skips CSRF, so a Bearer endpoint can be dead to
every real client while its tests pass.** `POST /graphql/` had no CSRF exemption, so
every external agent got Django's 403 ("Referer checking failed") before its token was
read, on every store, until v0.94.0. The whole GraphQL suite passed because `Client()`
enforces CSRF only when built with `enforce_csrf_checks=True`. A route API clients call
with a token wraps its view in `core.auth.csrf.csrf_exempt_for_bearer` (a session request
is still checked; CORS keeps the header to the store's own origins), and its test posts
with `enforce_csrf_checks=True` and no cookies (`api/tests_csrf_bearer.py`).

**Convention — a browser buys under every theme in CI (v0.232.1).** The test client runs no script,
applies no CSP and posts no real form, so a theme whose checkout script throws or is blocked passed every
test. `storefront/tests/test_browser_checkout.py` (Playwright, a live server) adds a product with the page's
own button, goes to checkout from the cart's own link, types the address, picks cash on delivery and places
the order under each goods theme, failing on a page error or a `securitypolicyviolation`. It runs only with
`MORPHEUS_BROWSER_TESTS=1` (CI's `browser-checkout` job, which fails on a skip); locally add
`PLAYWRIGHT_CHANNEL=chrome` and a file or Postgres database, since an in-memory sqlite database is not shared
with the thread Playwright's event loop runs in. A field tucked in a closed `<details>` is not filled, as a
shopper would not, so a required field must never be tucked away. A new goods theme joins `THEMES`.

**Landmine — an edge-cached page carries someone else's CSRF token.** The storefront marks its
pages `public, s-maxage=60` (`storefront/middleware.py`), and a CDN that caches them (Montenegro's
Cloudflare) serves the token minted for whoever filled the cache and drops `Set-Cookie`: every form
on a cached page answered 403 for everyone else, including the cookie banner's "Accept all"
(2026-10-13; the other stores were not edge-cached, so only one showed it). `storefront/csrf-refresh.js`
(contributed to `global_head`) fetches the never-cached `/csrf/` and writes the visitor's cookie value
into every form's token, which Django accepts. A new storefront form needs nothing more; a script that
posts must read the token from the cookie or the form after load, never from markup it cached itself.
Guarded by `storefront/tests/test_csrf_refresh.py`.

**Landmine — Cloudflare rewrites email addresses in HTML, and the dashboard never decoded them.**
Email Address Obfuscation (on for the dotbooks, supernatural and montenegro zones) turns every
address in an HTML response into "[email protected]" plus a script that decodes them on a full page
load; the dashboard navigates with hx-boost, so staff saw "[email protected]" across Contacts and CRM
until v0.130.1. `core/security_headers.py` sends `Cache-Control: no-transform` on every `/dashboard/`
response, which Cloudflare documents as leaving the body alone. A staff page outside `/dashboard/`
that shows addresses needs the same header (or `<!--email_off-->` markers). Guarded by
`core/tests/test_dashboard_no_transform.py`.

**Landmine — a view's `messages` replaces the messages framework's.** The context processor's
`messages` is an ordinary context variable: the CRM inbox passed its emails as `messages`, and the
shell drew one empty toast per email down the right side (up to 200) and never showed a real flash.
The shell reads `{% flash_messages %}` (the request's own storage) now; still never name a context
key `messages`. Guarded by `admin_dashboard/tests/test_flash_toasts.py`.

**Convention — the CRM inbox mirrors each mailbox, and never deletes on the server (v0.195.0).**
`crm/imap_sync.py` syncs the inbox folder and the server's Sent folder (flagged `\Sent`, else by name)
every five minutes and on Sync now, one sync per mailbox at a time (a cache lock). It fetches with
`BODY.PEEK[]` (a plain `BODY[]` or `RFC822` marks the mail read on the server) and keeps each row's
`imap_folder` and `imap_uid`; a first sync, or a new UIDVALIDITY, matches stored rows by Message-ID
instead of importing them again. A read in the CRM sets `seen_pending` and is pushed as `\Seen` before
the server's flags are read, so the poll never undoes it. A UID gone from its folder sets `removed_at`:
the row leaves the inbox and its counts, never its thread. A CRM reply carries its own Message-ID and is
appended to Sent unless the folder already holds it (Gmail's SMTP files it itself). An account edit that
changes host, sign-in or folder forgets the UIDs. The sync only sets `\Seen` and appends; never add a
`STORE \Deleted` or `EXPUNGE`. Guarded by `crm/tests/test_imap_sync.py` (a fake server with the real
rules).

**Landmine — a setting Django removed is ignored without a word.** `STATICFILES_STORAGE` and
`DEFAULT_FILE_STORAGE` were removed in Django 5.1 and stayed in `settings.py`: static files were
served under fixed names with a 4-hour cache, so a CDN-fronted store kept the old CSS and JS for
hours after every deploy (Montenegro's fixed layout did not show until v0.107.2), and `USE_S3` would
have stored uploads on disk. Storage lives in `STORAGES` now; static files are hashed by
`core/staticfiles.py`, which serves a file missing from the manifest under its plain name instead of
failing the page. After a Django upgrade, check its removal list against `settings.py`. Guarded by
`core/tests/test_static_storage.py`.

**Landmine — a hidden form control still submits, and Django reads the LAST
value of a repeated key.** The product editor hid inactive per-type cards with
`el.hidden`; their controls still posted, and the Digital card's trailing
`<input type=hidden name=track_inventory value="">` switched stock tracking and
shipping off on every simple-product save. One control per name per form;
decide type-dependent values on the server. Guarded by
`admin_dashboard/tests/test_product_form_roundtrip.py`, which posts back exactly
what a browser builds from the rendered page. Same test, second trap: a select
marked `{% if form.category.value == c.id %}selected` never matched, because a
`forms.UUIDField` renders its value with `str()` and the row's id is a UUID, so
every save posted an empty category and vendor and cleared both (2026-06-13 to
v0.97.0). Compare as text (`|stringformat:"s"` on both sides).

**Landmine — `hx-boost` sends a form whose submit event someone cancelled.**
The dashboard body is boosted, and htmx's submit listener on each form ignores
`defaultPrevented`: the `data-confirm` handler called `preventDefault()` and
opened "Delete this product?", while htmx had already posted the delete. Every
confirmation in the dashboard was decorative until v0.97.0, and a `data-confirm`
on a submit button (platform "Update now", Cloudflare "Purge everything") was not
read at all. A handler that must stop a submit stops propagation in the capture
phase (`dashboard.js:attachConfirmDelegation`); the AJAX save takes its button
from `ev.submitter`, never from focus (Safari never focuses a clicked button).
An inline `onsubmit="return confirm(…)"` is the same trap: until v0.99.0 Cancel on
21 dashboard forms still deleted, sent the newsletter campaign or turned off
two-factor. Ask with `data-confirm`.
Guarded by `admin_dashboard/tests/test_confirm_dialog_contract.py`.

**Landmine — invoking an agent hands the caller every scope the AGENT holds.**
The runtime checks tools against the agent's scopes, never the caller's, so
`audience='any'` (the generic Worker, which holds every merchant scope) being
treated as public let anonymous POSTs run `customers.search` (fixed v0.75.16).
One predicate, `agent_core.services.invocation_denial`, serves REST and GraphQL:
only `storefront` agents are public, and a Bearer token must hold every scope
the agent holds. Relatedly, `Tool.invoke` forwards schema-declared arguments to
a `**fields` handler (it once dropped them all, so catalog updates reported
success and changed nothing) — and a generic update tool must refuse fields
that have their own gated tool (price → `products.update_price`).

**Landmine — a store without SMTP "sends" every email to its own log.**
`core.email.MorpheusEmailBackend` falls back to the console backend when neither
`StoreSettings.smtp_host` nor `EMAIL_HOST` is set, so sign-in codes, order
emails and newsletter confirmations are printed, never delivered — two of three
live stores ran like that, while the dashboard checklist said "Set a sending
email ✓" because `DEFAULT_FROM_EMAIL` always has a default. Test for a real
transport with `core.email.smtp_configured()`; the fallback now logs a warning
per message. The merchant's sender (`StoreSettings.default_from_email`) is
swapped in by the backend's `send_messages`: callers build messages from
`settings.DEFAULT_FROM_EMAIL` before any backend exists (async mail is built in
the web process), so mutating that setting at backend construction sent live
mail from a `noreply@` that doesn't exist (`core/tests/test_email_sender.py`).
It also puts the store's name beside a bare store address (v0.167.1): a mail client
shows a bare address by its local part, so every email read "hello". The name is
the store name, never its "Morpheus Store" default, else the site's host; a name the
merchant writes (`Shop <hello@…>`) is kept, and any other sender stays as written.
And the templates must be reachable: `core.emails` is not an installed app, so
until v0.75.23 no loader found `core/emails/templates` and every order email
(placed, paid, shipped, cancelled, refund, downloads) was skipped as "template
missing" on every store — the only test that sent one is `@skipIf(SQLite)`. The
directory is listed in `TEMPLATES['DIRS']`; `core/tests/test_core_email_templates.py`
always runs.

**Convention — an error log nobody reads is not monitoring.** `core/errors`
captured every 500 into `ErrorEvent` for months while supernatural's product
pages failed for ten days unnoticed. It now emails a daily digest and runs a
nightly health check (`core/errors/health.py`, schedule in `morph/celery.py`).
An app that can stop the store selling contributes a check through
`HEALTH_CHECKS` (`{'name', 'ok', 'detail'}`) — a check never places a real order
(ORDER_PLACED subscribers push purchases to GA4 and ad platforms), it prices
inside a rolled-back transaction or fetches pages. Recipients:
`ERROR_ALERT_EMAILS`, else superusers, else the store contact (runbook). Until
v0.121.0 that variable did nothing: `alert_recipients` read it with
`getattr(settings, …)` and `morph/settings.py` never loaded it, so a name read
that way needs its `config()` line in settings too (`test_error_alerts.py`).
**Detailed capture** (v0.98.0) is a switch on the error log with an end time, never
open-ended: while on it also keeps warnings, rejected requests, broken internal
links, slow responses, task retries and browser console/request/resource errors,
each with its request context (`core/errors/{mode,context}.py`). Hot paths read
the switch through a 10-second memo, so tests that flip it must `mode.forget()`
in a cleanup. The report for Claude Code (`core/errors/report.py`) has three
doors that must stay one builder: "Copy for Claude Code" on the page,
`manage.py errors_report`, and the `errors.recent`/`errors.get` agent tools.
Since v0.106.1 every stored message and traceback passes `redact_secrets` (keys, bearer and
turn tokens, passwords in URLs) before PII scrubbing; a group quiet for 14 days is resolved by
the nightly prune and shows as regressed if it returns; and a failure the user feels (a Janus
turn with no reply) logs at ERROR, because a WARNING is kept only during detailed capture and
container logs vanish at every deploy (`docs/plans/errors-and-logging-2026-10.md`).
Since v0.197.0 a group is the exception class plus the three innermost frames of our own code,
without line numbers. It was the three outermost, which are Django's handler and middleware, so
every error of one class on any app page was one group and resolving it hid the rest. An exception
is stored once however many handlers log it (the middleware and the `django.request` handler both
did), and the anonymous browser-error endpoint is capped per real address and store-wide.

**Convention — a limit counts the visitor, checks every door, and fails open (v0.238.6).**
Whatever counts or limits by address asks `core.ratelimit.client_ip`: the API limiter
(`api/rate_limit.py`) read a forwarded header raw, and allauth's own limits (failed sign-ins,
sign-ups, resets) counted the proxy, one address for every visitor, until
`AccountAdapter.get_client_ip`. A Bearer header is not checked by the limiter, so a token is
counted per token and per address; a counter the cache cannot give (production's cache answers
None while Redis is down) lets the call through. GraphQL's pre-checks (depth, aliases,
introspection, `GRAPHQL_MAX_FIELDS`) read every operation a request carries
(`MorpheusGraphQLView._operations`: JSON, a list, multipart, GET) and count a fragment where it
is used. A file a non-staff account uploads is stored only once Pillow reads it as the format
its name says (`booking_marketplace/uploads.py:photo_problem`). Guarded by
`api/tests_rate_limit.py`, `tests_graphql_limits.py`, `core/tests/test_sign_in_limit_address.py`
and `booking_marketplace/tests/test_host_uploads.py`.

**Landmine — a payment method offered without its credentials fails at the
payment step, and absence meant "on".** `payments.is_enabled()` treats a missing
config row as enabled (`DEFAULT_ENABLED = stripe, manual`) and `default()` preferred
Stripe, so every store without Stripe keys pre-selected Stripe at checkout and a
shopper who kept the default got Stripe's raw error (which can name the key). A
gateway is offered only when switched on **and** `is_configured()` (Stripe: both
keys; PayPal: client id + secret; bank transfer: written instructions); `default()`
is Stripe only when it can charge, else the first working method; the sandbox is
`staff_only`. Provider error text is logged, never shown. Guarded by
`payments/tests/test_routing.py::UnconfiguredGatewayTests`. **A capability the
gateway lacks fails closed:** the base `capture()` returned `{'success': True}`
without taking money until v0.87.2 — nothing called it yet, but the first
delayed-capture flow would have marked unpaid orders captured for every gateway
that never implemented it (`test_capture_base.py`). Same for the order sweep:
`expire_pending_orders` cancelled cash-on-delivery and bank-transfer orders
after an hour (they are paid later by design); `offline_gateways()` are exempt.
Relatedly, deciding who is a visitor has one home:
`core.utils.crawlers.is_crawler_user_agent` (crawlers, HTTP libraries and empty
user agents are not browsers) — analytics browsing signals and GA4 both use it;
Django's test client sends no user agent, so visitor tests must set one.

**Known debt to repay (still fails the disable test):**
the storefront account *summary* is fixed — `_account_summary` is now
assembled entirely by `ACCOUNT_SUMMARY_FIELDS` subscribers (orders,
loyalty, gift_cards, digital_products) — but the dedicated account
sub-pages (orders list, credits, downloads) still query plugin models
directly. The dashboard *home page* is fixed — KPIs, panels and the
setup checklist are assembled via the `DASHBOARD_KPIS` /
`DASHBOARD_HOME_PANELS` / `DASHBOARD_SETUP_STEPS` filters and the
activity feed via `ACTIVITY_FEED` (guarded by
`admin_dashboard/tests/test_home_modular.py` +
`test_activity_feed_modular.py`), and the pulse routes now live in
ai_assistant via `register_urls` — `home.py` imports no sibling plugin.

**Core → plugin imports (wrong direction; core should never import
`plugins.installed.*`):** *fixed* — `core/emails` (cms's EmailTemplate
arrives via the `EMAIL_TEMPLATE_OVERRIDE` filter; site base URL moved to
`core/utils/site.py`), and the provider-config coupling
(`core/agents/llm.py` resolves through
`core/agents/provider_registry.py`; ai_assistant's `ready()` registers the
dashboard-aware resolver); `core/brain/signals.py` (the Brain aggregator no
longer imports seo/catalog/ai_assistant/morpheus_brain — each plugin pushes its
slice through the `BRAIN_SIGNALS` filter; ADR 0031); and
`core/context_processors.cart_context` (moved to the orders plugin via
`register_context_processor` — the request-time consumer is
`plugins/context_processors.py:plugin_context`, which merges contributed
processors and skips inactive owners; this is what finally makes that mechanism
real). ***The core-boundary ratchet is at 0*** — `core/` imports NOTHING from
`plugins.installed.*`; the baseline allowlist is empty and must stay empty
(a new leak fails CI + the PostToolUse hook). Final phase (ADR 0034): the
agent run-state models (`AgentRun`/`AgentStep`/`AgentApprovalRequest`) moved
into `core/agents/models.py` — the runtime that persists them is permanently
core (ADR 0029) — via `SeparateDatabaseAndState` on both sides (tables keep
their `agent_core_*` names; zero SQL; agent_core re-exports the classes for
back-compat). **Also repaid en route:** orders agent tools
(`orders.update_status`/`cancel`/`add_note`/`refund` →
`plugins/installed/orders/agent_tools.py`, hard-gate + staging intact;
agent_core's duplicate `orders.cancel` retired; `db.recent_orders` dropped
for `orders.search`); catalog write tools (`products.update_status`/`price`
→ `catalog/agent_tools.py`, `pricing_change` staging blocklist intact); and
brand voice (core fires the `AGENT_SYSTEM_PROMPT` filter as the last
prompt-assembly step; ai_content's subscriber prepends the voice — disable
the plugin and the plain prompt flows through). The full shell-leak /
duplication debt map (still open: product_videos, metafields, cloudflare,
seo shell imports; storefront account sub-pages; catalog.py book-vertical
sites) lives in `docs/plans/boundary-debt-2026-07.md` — repay from there,
one PR per item; bookvault, customers↔orders, the channel `mapping.py`
copy-paste, and the `_trail` builder are already repaid there.

---

## How to research

**Batched, not stepwise.** Combine `grep`, `find`, `wc`, `head` into one
script and run it once. Spawn a subagent for open-ended exploration so
the noisy output doesn't burn the main context. Reach for the direct tool
only when the target is known.

Bad: 10 sequential greps probing related files.
Good: one script that pulls the 10 results into one paste.

---

## How to execute coding tasks

When the user asks for code, **don't stop until it's fully done.** That
means:

1. Make the change.
2. Compile / syntax check (`python -m py_compile <files>` for Python,
   tag balance for Django templates).
3. Smoke locally before reaching for prod. The `runserver` path (SQLite plus a
   local Redis, in [`docs/QUICK_START.md`](docs/QUICK_START.md)) covers
   request/response paths but **not** async ones — `CELERY_TASK_ALWAYS_EAGER`
   is on *only* under tests (`settings._RUNNING_TESTS`), so `.delay()` work
   only queues until a worker runs (`celery -A morph worker`). Without Redis
   every `.delay()` retries the connection 20 times, a second apart, and a demo
   seed stalls. `docker-compose.yml` is the Coolify manifest (no
   published port, passwords Coolify generates) and does not run locally as is.
4. Deploy + smoke prod *when the change warrants it* (rsync → `docker
   build` on tetra → `docker compose up -d --no-build --force-recreate
   web` → `migrate` → curl the public URL). Merging to `main` is itself a
   prod deploy — see the landmine below.
5. Honest report: what shipped, what didn't, what's left.

A passing type/lint/syntax check is *necessary*, not *sufficient*.
Smoke the real behaviour — locally first, then the live URL.

**Landmine — running tests locally.** Bare `python manage.py test` reads
`DATABASE_URL` from `.env` and tries to reach the Docker `db` host, so it
hangs/dies outside the container. Always pin an in-memory DB:

```bash
DATABASE_URL='sqlite:///:memory:' python manage.py test plugins.installed.<name>
```

The local venv also drifts from `requirements.lock.txt`, which CI and the image
install: in Oct 2026 it ran Django 6.0.5 while CI and production ran 6.1.2 (83 of
111 locked packages differed), and the djmoney crash above cannot happen on
6.0. Before trusting a local run on anything version-specific, run
`uv pip install --python .venv/bin/python -r requirements.lock.txt`.

**Landmine — a daemon thread that touches the database during a request locks
the test database.** CI tests on file-backed SQLite; the IndexNow ping ran on a
thread started by a product save and read the launch switch and wrote the key
while the runner was still creating tables, so "database table is locked" was
4 of the last 8 red runs on `main` (v0.87.2). Spawn through
`seo.services.indexnow.ping_in_background`, which does nothing under
`settings._RUNNING_TESTS`; never `threading.Thread(...)` from request code.
Until v0.126.0 that flag missed `python -m pytest` (argv[0] is `pytest/__main__.py`),
so CI's smoke suites ran in production mode, threads included; a migration that
only reordered the plan made the thread collide with `CREATE TABLE`.

**Landmine — sqlite hides Postgres migration crashes.** The in-memory
test DB types loosely: an auto-generated `AlterField` that retargets a
FK across PK types (bigint→uuid) passes every local test and then
crashes the prod `migrate` (PR #62 and PR #64 both 503'd prod this
way). Cross-type FK retargets must be `RemoveField`+`AddField`. CI's
`migrations` job now applies every migration against real Postgres —
that's the gate; don't trust a green sqlite run for migration changes.

**Landmine — merging to `main` deploys to production.** Coolify
watches the repo: every push/merge to `main` triggers a build+deploy
of dotbooks.store. There is no separate "ship" step — treat a merge as
a deploy (and don't land several merges in rapid succession; Coolify
thrashes). A broken migration or boot error on `main` is a live 503
until hot-fixed. **Because a merge *is* a deploy, every merge to `main`
MUST bump `MORPHEUS_VERSION` and add a matching dated
`docs/RELEASE_NOTES.md` entry** (ADR 0032) — Settings → Version & updates
reads both, so an unversioned deploy silently ships changes users can't
see in the changelog. **This applies to *theme* code too** — an edit under
`themes/` is a versioned change exactly like `core/`, `plugins/installed/`,
or `morph/`; theme/CSS/template polish is not exempt from the bump (ADR 0033).
Batch local commits into one deploy carrying one
bump (PATCH = fix/polish/theme tweak, MINOR = feature, MAJOR = breaking).
**Don't hand-edit the two files — run `python manage.py release`:**
`release --minor "Headline" -m "bullet" -m "bullet"` bumps
`MORPHEUS_VERSION` *and* prepends the dated `docs/RELEASE_NOTES.md` entry
atomically (add `--commit` to also commit; `--set vX.Y.Z` for an explicit
version). `release --check` (a blocking CI step + usable pre-push) fails when
app/theme code changed vs `main` without a bump (on a push it diffs
against the push's `before` SHA via `RELEASE_CHECK_BASE` — on `main` the
merge-base is HEAD itself, which once let an unversioned direct push pass), or when the version and the
newest notes entry desync — so a forgotten bump is caught on the PR, not as a
post-deploy 503. On push to main the **`release` workflow** mirrors the version
to GitHub (annotated tag `vX.Y.Z` + a GitHub Release whose body is that notes
section); it no-ops if the tag already exists. The
`deploy-smoke` workflow polls `/readyz` after every main push and fails
red if prod never converges on the pushed `MORPHEUS_VERSION` — stuck-queue
recovery (zombie `in_progress` builds wedge Coolify's whole app queue) is in
`docs/OPERATIONS_RUNBOOK.md`. **Anything that audits the LIVE store
(`lighthouse`, `accessibility`) hangs off deploy-smoke's success via
`workflow_run`, never off the push:** on push the store still serves the
previous build, then a 503 mid-swap, so both were red on every run for two
weeks without anyone noticing — and a PR cannot be audited against the live
store at all. deploy-smoke waits for the pushed commit too (`/readyz` reports
`commit`, v0.124.1): a push that keeps the version (docs only) used to pass at
once, and Lighthouse then met the container swap. Let the audit settle the page first (axe `--load-delay`): text
sampled mid scroll-reveal fade reads as a contrast failure.

**Convention — a deploy that migrates is backed up first (v0.118.0).** The web
container's `run_migrations` runs `manage.py safe_migrate`, not `migrate`:
- When anything is pending, it first backs the database up into
  `/app/backups/pre-deploy` (`morph_backup --no-media`, five kept, named after
  the version and commit). If that backup fails, it records the attempt and
  exits non-zero without migrating.
- It writes a `DeployEvent` (after migrating, when that table is itself being
  migrated), then migrates.
- `morph_backup` refuses a destination inside `MEDIA_ROOT` or `STATIC_ROOT`
  (v0.197.0): those folders are served to anyone, and the backups app's folder
  is a setting staff can edit. It also refuses a database it cannot dump, where
  it used to write an archive without one and exit 0.
- The self-updater obeys the same rule since v0.200.0: `apply_platform_update` and
  `apply_component_update` answer `backup_failed` and change nothing (they noted the
  failure and migrated anyway), `busy` while another apply runs, and `pg_dump` and
  `psql` get the database's TLS options (`core.restore.pg_connection`).

It is one process on purpose: each `manage.py` start costs about 3 s of every
deploy's 503. A restart of the same container skips the backup (a marker in
`/tmp`), because a second copy could be of a half-migrated database. Settings →
Version & updates reads both, and on a store that cannot update itself (no git
checkout, or no git installed) it shows one line where the update buttons were
(`core.updates.can_self_update`). Guarded by
`core/tests/test_safe_migrate.py`, `test_deploy_record.py` and
`test_running_release.py`.

**Convention — a migration leaves the previous release working (v0.119.0).** Putting the
old code back (automatically since v0.121.0, or by hand) is safe only while
the old code still runs on the new schema. `manage.py release` refuses, and `release
--check` (CI) fails, when a migration the release adds would break it
(`core/migration_safety.py`). The flagged operations are:
- `RemoveField` and `DeleteModel`;
- renames, including `AlterModelTable`;
- `RunSQL`;
- `core.migration_ops.forget_apps()`: the release before still records those apps' migrations;
- an `AlterField` that makes a nullable column NOT NULL (even with a default: the old
  model still writes NULL);
- an `AlterField` that changes the column's name (`db_column`), and
  `AlterOrderWithRespectTo` turned on or off (both since v0.197.0);
- an `AddField` of a NOT NULL column without `db_default`. Django drops a Python
  `default` from the table once the column exists, so the old code's inserts fail. Add
  booleans as `default=False, db_default=False`.

Such a change ships in two releases, and "stop using the column" means taking the
field off the model **in state only**: `SeparateDatabaseAndState` with the
`RemoveField` in `state_operations`, plus an `AlterField` to `null=True` in
`database_operations` when the column is NOT NULL. Deleting the field from `models.py`
alone makes `makemigrations` write the very `RemoveField` that breaks the previous
release, and a NOT NULL column the new model stops writing fails its inserts. The next
release puts the field back in state only and removes it with a plain `RemoveField`,
marked `morpheus_contract = "<why it is safe>"` (raw SQL is worse: sqlite refuses
`DROP COLUMN` on an indexed column, and the pre-commit hook refuses a dropped table). A
field that cannot take `db_default` (a `MoneyField`) goes in nullable and becomes NOT
NULL a release later, once every write fills it. Changes to a table the release itself
creates are not findings. A migration file Django does not load fails the check rather
than passing it, so run `release` with `MORPHEUS_EXTRA_APPS` when a release touches an
opt-in app.
Guarded by `core/tests/test_migration_safety.py` and `test_migration_gate.py`.

**Convention — a restore is all or nothing, and the store closes while it runs (v0.120.0).**
`manage.py morph_restore <backup> --confirm "<store name>"` and the superuser-only restore screen
(Settings → Version & updates → Backups, `/dashboard/restore/<kind>/<file>/`) run one engine,
`core/restore.py`. In order, it:
- backs the current data up into `pre-restore/`, pruned only after a restore that worked (ten kept,
  never the file just restored);
- ends every other database session;
- renders the dump to SQL (`pg_restore -f`) and runs it with `psql --single-transaction`, after
  `DROP SCHEMA public CASCADE` and `CREATE SCHEMA public` in the same transaction;
- drops the cache.

Six traps:
1. `pg_restore --clean` drops only what the backup holds. A table a later migration made survived
   it, the restored `django_migrations` said that migration never ran, and the next migrate (every
   boot runs one) failed on it, so the store crash-looped. The whole schema goes instead, inside the
   transaction (the pre-commit hook refuses SQL that drops tables one by one). The review found it,
   and it was reproduced and fixed on a scratch copy before v0.120.0 shipped.
2. The closed sign is a file on the backups volume (`restore/running.json`, read by
   `RestoreGateMiddleware` before any middleware that touches the database), never a row or a
   cache key: the restore replaces the one and clears the other. A heartbeat keeps the file fresh,
   so a restore that dies reopens the store 90 s later.
3. The cache shares its Redis database with Celery's queue (`REDIS_URL` for both, no prefix), so
   never `cache.clear()` outside tests. `delete_pattern('*')` drops only the cache's keys.
4. Ending the sessions kills every reused connection, so `CONN_HEALTH_CHECKS` is on: a dead
   connection is replaced instead of failing a request.
5. Each process keeps app settings in memory. A restore from the screen reloads the web workers
   (SIGHUP to the gunicorn master), and the result asks for a worker and beat restart.
6. A restore never runs migrations: someone who restored to undo a bad migration would run it
   again. The screen reads the backup's own `django_migrations` first and names what it lacks, and
   the outcome repeats it. A redeploy applies them, so put the previous version back first if one
   of them is why you restored. `running_release()` survives the missing `DeployEvent` table, so
   Version & updates still shows the outcome.

Everything in the database comes back as it was, access included: revoked API tokens, staff
accounts, passwords and two-factor devices work again, and the screen says so. A refusal (a wrong
name, a missing or unreadable file) is recorded in `restore/last.json`, so a restore started from
the screen never fails silently. The screen lists only files under `MORPHEUS_BACKUP_DIR`, never the
backups app's folder setting, which staff and Linda can change. It takes a kind and a file name,
never a path. Each app counts what a restore loses through `RESTORE_LOSSES`. Linda has no restore
tool by design, and `updates.status` shows the last restore. Guarded by
`core/tests/test_restore_gate.py`, `test_morph_restore.py`, `test_restore_losses.py` and
`release_notes/tests/test_restore_page.py`.

**Convention — a store a release leaves down goes back to the release it ran (v0.121.0).**
When deploy-smoke times out, `scripts/deploy_guard.py rollback` checks every store each 20 s, for
up to 8 minutes (a container swap answers 503 for a minute or more):
- up on the new version: nothing to do;
- up on an older version: it is queued or missed its webhook, so it is left alone;
- only a 401, 403 or 429: something in front of it refuses the guard, which cannot tell, so it is
  left alone and the run stays red;
- no healthy answer (`/readyz` ok and the homepage 200) for the 8 minutes: it is put back.

A store goes back to the release it served when the smoke started (`SMOKE_BEFORE_FILE`), else to
the previous release tag, so a store already put back once never gets the release that failed
there. Going back more than one release is refused when a migration added since carries
`morpheus_contract`: the gate checks a contract against the release just before its own only.
After every green smoke, `rollback --dry-run` turns the run red if the guard cannot see a store.
It puts a store back by sending that store's Coolify manual GitHub webhook a signed push naming
the release tag's commit, then waits for every store it put back. It never uses an API
token: the Coolify team holds 34 applications, clients' included, and a write token would reach all
of them. One store's webhook secret deploys only this repository's commits to that store (the secret
`MORPHEUS_DEPLOY_HOOKS`, which names no infrastructure in the repository).

What Coolify's source says (v4.4.6):
- A push deploys its `after` commit, whatever the app's `git_commit_sha`.
- Redeploy, or an API deploy, deploys `git_commit_sha` (`HEAD`), which is the failed commit. After
  a rollback, push a fix; never Redeploy.

The store reports it itself. `safe_migrate` records each deploy *before* migrating (after, when
`DeployEvent` itself is being migrated), and a failed pre-deploy backup records the attempt too, so
the release put back finds a newer record. The marker names the row, so a crash-loop restart adds
none. A boot older than the newest record writes `rolled_back_from`, and once it has migrated emails
the operators once (`core.errors.alerts.send_alert`, fail-soft, a 10 s SMTP timeout: the email must
never hold up the boot that brings the store back), naming the first backup the failed release took
(a later container's copy is of a half-migrated database); Version & updates says so too. A
rollback exits 1, so the run stays red. That red run is the only signal when the failed release
died before Python ran, or when the release put back predates v0.121.0: neither can email. Guarded by
`core/tests/test_deploy_guard.py` and `test_rollback_notice.py`.

**Convention — an app leaves in two releases (v0.122.0).**
- Release N deletes the app's folder and its `MORPHEUS_DEFAULT_APPS` line. It takes a
  dead model out of an app that stays in state only (`SeparateDatabaseAndState`), so every
  table stays: a store put back on the release before still finds them.
- A merge copies the merged app's stored settings to the app that takes its work over in
  release N (`core.migration_ops.move_plugin_config`: a key the new owner already holds is
  kept), and the old row stays for the release before. Without it the new owner's defaults
  win, and its first panel save or post-migrate sync blanks what the merchant had written
  (dotbooks' cash-on-delivery instructions, v0.132.0).
- Release N+1, pushed only once N is live, drops the leftovers:
  - a removed app's tables, from a `plugins` app migration built with
    `core.migration_ops.leftover_table_drops()` (a `DropLeftoverModel` per table) and
    `forget_apps()` (its `django_migrations` rows and switch);
  - a staying app's, from its own migration (a state-only `CreateModel`, then `DeleteModel`);
  - both marked `morpheus_contract`.
- `DropLeftoverModel` is a `DeleteModel`, so the gate sees it. It leaves a table that is not
  there (a store created later, the test database) and keeps one that still holds rows:
  those belong to someone. A kept table loses its foreign keys on Postgres: no model knows
  it any more, so nothing deletes its rows first, and a link would stop anyone deleting the
  customer or order a row names.
- Count the live rows before planning a removal. Wave 1 found the experiments app's own seed
  row on every store, and three journal posts on Supernatural that duplicated its CMS pages.
  An app's own seed is on every other install too, so N+1 deletes it while untouched
  (`plugins` 0002). Postgres refuses to drop a table whose foreign-key checks are still
  pending in the same transaction, so a delete before a drop needs
  `connection.check_constraints()` between them. Only the Postgres run of the test showed it.
- N+1's contract covers the release before it. A deployment that skips N (the self-updater
  jumps to the newest release) can go back past N only through its pre-deploy backup.
- Search for every way the app is named, not only its import path: `{% load <library> %}` for
  each template tag library it ships, its URL namespace, its template paths. Wave 1's search
  matched quoted names and `app:` namespaces and missed `{% load experiments %}` in three cart
  templates: every cart page would have answered 500, and only the full suite caught it.
- Guarded by `core/tests/test_removed_apps.py`, `test_dead_models.py` and `test_migration_ops.py`.

**Landmine — a native dep that loads at settings-import is deploy-critical.**
A provider app in `INSTALLED_APPS` (e.g. allauth's `openid_connect` / `saml`
for staff_sso) hard-imports its package — `pyjwt[crypto]`, `python3-saml`
(native `xmlsec`/`lxml`) — at *settings import*, before any plugin toggle runs.
Ship the `requirements.txt` pin in the same commit or the deploy boots 503
(not a crash — the build just hasn't pip-installed it). Such deploys also have
a *longer* 503 window while the image rebuilds the native wheels; wait it out,
don't mistake the gap for a boot failure. **Since v0.87.4 the image installs
the hashed `requirements.lock.txt`** — the same file CI tests — not the floors
in `requirements.txt` (production had floated to 48 packages the lock never
saw). A new or bumped dependency goes into `requirements.txt` AND the lock is
regenerated in the same commit (`uv pip compile requirements.txt -o
requirements.lock.txt --generate-hashes --universal --upgrade`; without
`--upgrade`, uv keeps every version the old lock had), or the build fails on
the missing hash. Janus is pinned the same way: `ARG JANUS_REF` in the
Dockerfile names a reviewed commit, and its layer runs before `COPY . /app`, so it
is cached across deploys. The pin moves only by the draft pull request the weekly
`janus-bump` workflow opens (v0.174.0) after running the contract, the conformance
suite and pip-audit on the new commit in the same run (a pull request opened with the
workflow's token starts no workflows); `scripts/bump_janus.py` keeps the old pin as
`JANUS_KNOWN_GOOD`, and every workflow that installs Janus reads the pin through it.
A person pushes the release commit onto that branch before merging (`release --check`
counts the Dockerfile), and a branch a person has pushed to is never replaced.

**Landmine — a named volume takes the ownership of the image directory it is
first mounted on, and a directory the image lacks is created as root's.** The app
runs as `morpheus`, so a root-owned mount fails every write: `/app/backups` did
(every nightly backup), then `/app/media` on the first store created after
`/media/` entered `.dockerignore` (every upload on beta.irvingsurvival.com,
2026-10-09; the upload view only showed the merchant a message). The Dockerfile now
creates both owned by `morpheus`; put any new mount point in that same
`mkdir`+`chown`. An existing root-owned volume needs a one-time
`docker exec -u 0 <web> chown morpheus:morpheus /app/media`. The nightly health
check ("Uploads can be saved") saves and deletes a file in the media storage and
emails when it can't. Until v0.118.0 only the worker mounted `/app/backups`, so a file written there from the web container (a `docker exec web …` backup too) left with the container at the next deploy; the web container mounts it now, for the backup `safe_migrate` takes.

CI gates a change with `ruff check .`, `ruff format --check .`,
`python manage.py check` (blocking — fails on model-relation errors like
`fields.E301/E300/E307` that crash the prod boot; PR #62 once 503'd prod
because this step was `|| true`'d), `python manage.py makemigrations
--check --dry-run` (fails every prod boot if you ship a model without
one), the `migrations` job (applies every migration on real
Postgres — catches casts sqlite silently accepts), the **core-boundary
guard** (`scripts/check_core_boundary.py` — baseline-and-ratchet: blocks any
*new* `core/ → plugins.installed.*` import and any *stale* allowlist entry, so
the wrong-direction-coupling debt in `scripts/core_boundary_baseline.json` can
only shrink; also a PostToolUse hook), the **plugin-boundary guard**
(`scripts/check_plugin_boundary.py` — the *requires-aware* sibling: a plugin may
import another only if it declares it in `requires`; blocks any *new* undeclared
`plugins.installed.<A> → plugins.installed.<B>` import against
`scripts/plugin_boundary_baseline.json`, which starts at 122 pairs and can only
shrink — repay a pair by declaring the dep or inverting it via `core.hooks`),
and the **disable-test gate** (runs
`admin_dashboard/tests/test_disable_guards.py` as its own fast step). The
**plugin-standard ratchet** (`scripts/check_plugin_standard.py`) fails in BOTH
directions: a new contract violation, and a baseline entry that no longer
reproduces — give a thin app its first tests or migrations and CI goes red
until `--save` shrinks `scripts/plugin_standard_baseline.json` in the same
commit (v0.91.0 gave `consent` tests and lint went red for one release). The
**agent-coverage ratchet** (`scripts/check_agent_coverage.py`, v0.182.0) works the same way
over `scripts/agent_coverage_baseline.json`.

---

## Think before coding

- State assumptions explicitly. If uncertain, ask.
- If multiple interpretations exist, present them — don't pick silently.
- If a simpler approach exists, say so. Push back when warranted.
- If something is unclear, stop, name what's confusing, ask.

---

## Simplicity first

Minimum code that solves the problem. Nothing speculative.

- No features beyond what was asked.
- No abstractions for single-use code.
- No "flexibility" or configurability that wasn't requested.
- No error handling for impossible scenarios.
- No backwards-compat shims for code you can just change.
- 200 lines that could be 50 → rewrite.

Test: would a senior engineer say this is overcomplicated? If yes, simplify.

---

## Surgical changes

Touch only what you must. Clean up only your own mess.

- Don't "improve" adjacent code, comments, or formatting.
- Don't refactor things that aren't broken.
- Match existing style even if you'd do it differently.
- Notice unrelated dead code? Mention it. Don't delete it.
- Linter / autoreplace drift in unrelated files: revert it before
  staging your own changes.

When your changes create orphans:

- Remove imports / variables / functions that **your** changes made unused.
- Don't remove pre-existing dead code unless asked.

Test: every changed line traces directly to the user's request.

---

## Goal-driven execution

Define success criteria up front. Loop until verified.

- "Add validation" → "Tests for invalid inputs pass."
- "Fix the bug" → "Reproducer test passes."
- "Refactor X" → "All tests still pass."

For multi-step work, state a brief plan with verifiable checkpoints:

1. \[Step] → verify: \[check]
2. \[Step] → verify: \[check]

Strong success criteria let you loop independently. Weak criteria ("make
it work") force the user to check your work for them.

---

## Subagents and context hygiene

- Use subagents for noisy operations (test runs, log greps, full-repo
  searches, web research). Pass back a summary; keep the main window clean.
- Compact at ~70% context, not at the forced 83%.
- Plans don't survive `/clear` or `/compact`. If a plan is load-bearing
  across turns, write it to `docs/plans/<feature>.md` and reference it.
- Long sessions degrade through repeated compaction. End-and-restart
  beats pushing a 90%-full window through another phase.

---

## Verifying AI-generated code

LLM-generated code ships measurably more security and correctness bugs
than human-written code (~1.7× more major issues; 29-45% has known
vulnerability classes; ~20% of suggested third-party packages are
hallucinated). Treat AI output as untrusted-third-party-code:

- **Verified-Output rule.** Before adding a dependency: confirm the
  package exists on PyPI / npm registry, and that we already use it
  elsewhere in the repo, OR explicitly justify the new dep in the
  commit message.
- **Contract-test against real APIs.** Mocks pass while phantom methods
  fail in prod. Hit the actual interface in tests.
- **Feed errors back verbatim.** Don't paraphrase a stack trace into the
  agent — paste it. After a fix, ask whether the rule that would have
  prevented it belongs in this file.

Rules in `CLAUDE.md` are *advisory* — the runtime can ignore them.
**Hooks are the enforcement layer** (PostToolUse hooks for ruff, mypy,
forbidden-import grep). When you find an advisory rule being ignored
repeatedly, promote it to a hook.

---

## Living document

**Code and docs ship together.** Any change that alters architecture, a
convention, a public contract, a count, or a landmine must update the
relevant Markdown *in the same commit* — not "later." Which doc:

| You changed… | Update… |
|---|---|
| `core/` structure, a subsystem's job, the request lifecycle | `docs/ARCHITECTURE.md` |
| a plugin's purpose / deps / the plugin contract | `docs/PLUGIN_DEVELOPMENT.md` (+ that plugin's `app.py`) |
| a house rule, landmine, or convention | this file (`CLAUDE.md`) |
| the public API / MCP / GraphQL surface | `docs/MORPHEUS_API.md`, `docs/MCP_SERVER.md` |
| a skill's behaviour | `docs/SKILLS.md` + the skill's `SKILL.md` |
| the updater, `core/updates.py`, or how a deployment upgrades | `docs/UPDATING.md` — and keep its "verified against the running deployment" claims true or delete them |
| anything an out-of-tree app author must change to upgrade | `docs/MIGRATING.md` (a section per release) + the `Breaking changes shipped` table in `docs/API_STABILITY.md` |
| **`MORPHEUS_VERSION`** — bump on **every** deploy (merge = deploy) | **`docs/RELEASE_NOTES.md`** — add a dated `## vX.Y.Z — YYYY-MM-DD` entry (newest first); it's the source of truth for **Settings → Version & updates** (`release_notes` plugin). Torsor ADR 0019 + **0032** + **0033** (every production deploy bumps — app code *and* theme code). |

Prefer pointing at the source of truth over hard-coding volatile facts:
a plugin *count* in prose rots (it drifted to 47/49/54 across three docs
while the real number was 61) — write "see `MORPHEUS_DEFAULT_APPS`."

Every time AI-assisted work ships a wrong assumption, the fix-up commit
should also patch this file. If a rule is here twice, consolidate. If a
rule has stopped being violated for 6 months, consider deleting it.
