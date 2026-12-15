# Plugin Development Guide — the App SDK

> Full developer reference for building Morpheus plugins (apps).
> For named, repeatable procedures see [`SKILLS.md`](../SKILLS.md).
> For platform-wide laws see [`RULES.md`](../RULES.md).
> For the **Theme SDK** (the other half of the contract — themes expose the
> slots apps fill) see [`THEME_DEVELOPMENT.md`](THEME_DEVELOPMENT.md).
> For the house rule this codifies see [`CLAUDE.md` § Plugin contract](../CLAUDE.md).
> For the live modular-OS refactor + known gaps see
> [`plans/modular-os-2026-06.md`](plans/modular-os-2026-06.md).

Morpheus is a **plugin-native engine**. The core does almost nothing on its
own — it discovers plugins, builds the URL map and GraphQL schema from them,
runs hooks across them, and otherwise gets out of the way.

This is the WordPress contract, applied strictly: an **app owns all of its own
code** and lives entirely under `plugins/installed/<name>/`. The **theme**
exposes placeholders (slots); the **app fills them**. And the rule that makes
the whole thing modular — **disabling an app removes every surface it added**,
backend and storefront — falls out of the registry-driven design described in
[§5.1](#51-modularity-contract-sdk-base). Together with the
[Theme SDK](THEME_DEVELOPMENT.md), this is the base SDK everything else builds on.

This guide is your end-to-end map for shipping production-quality plugins.

---

## Table of contents

1. [Quick start (60 seconds)](#1-quick-start-60-seconds)
2. [Anatomy of a plugin](#2-anatomy-of-a-plugin)
3. [The lifecycle](#3-the-lifecycle)
4. [Metadata reference](#4-metadata-reference)
5. [Extension points](#5-extension-points)
6. [Models, migrations, indexes](#6-models-migrations-indexes)
7. [GraphQL — queries, mutations, permissions](#7-graphql--queries-mutations-permissions)
8. [URLs and views](#8-urls-and-views)
9. [Hooks and events](#9-hooks-and-events)
10. [Background tasks (Celery)](#10-background-tasks-celery)
11. [Configuration schema](#11-configuration-schema)
12. [Multi-tenancy / channel scoping](#12-multi-tenancy--channel-scoping)
13. [Testing](#13-testing)
14. [Distribution as a community plugin](#14-distribution-as-a-community-plugin)
15. [Cookbook](#15-cookbook)

---

## 1. Quick start (60 seconds)

```bash
python manage.py morph_create_plugin discount_engine \
    --label "Discount Engine" \
    --description "Per-customer discount rules." \
    --with-models --with-graphql --with-tasks
```

This generates:

```
plugins/installed/discount_engine/
├── __init__.py
├── apps.py
├── app.py            ← MorpheusPlugin subclass
├── models.py            ← starter model
├── tasks.py             ← starter Celery task
├── graphql/
│   └── queries.py       ← Strawberry mixin
├── migrations/
│   └── __init__.py
└── tests/
    └── test_smoke.py
```

Then:

```bash
# 1. Add 'plugins.installed.discount_engine' to MORPHEUS_DEFAULT_APPS in morph/settings.py
# 2. Generate the migration:
python manage.py makemigrations discount_engine
python manage.py migrate

# 3. Verify:
python manage.py check                # plugin appears in the activation log
DATABASE_URL='sqlite:///:memory:' python manage.py test plugins.installed.discount_engine
```

That's it — the plugin is live.

---

## 2. Anatomy of a plugin

```
plugins/installed/<name>/
├── __init__.py             # default_app_config -> apps.<NameConfig>
├── apps.py                 # Django AppConfig (label = <name>)
├── app.py               # ★ MorpheusPlugin subclass: the manifest
├── help.md                 # ★ the app's guide for store staff (§5.4)
├── models.py               # optional: Django models
├── migrations/
│   ├── __init__.py
│   └── 0001_initial.py
├── views.py                # optional: HTTP endpoints
├── urls.py                 # optional: URL config
├── tasks.py                # optional: Celery tasks
├── services.py             # ★ all business logic lives here
├── graphql/
│   ├── __init__.py
│   ├── queries.py          # <Plugin>QueryExtension
│   └── mutations.py        # <Plugin>MutationExtension
├── tests/
│   └── test_*.py
└── management/             # optional: Django management commands
    └── commands/
```

The **required files** are `app.py` and `help.md` (CI fails on an app without a guide). Everything else is opt-in.

---

## 3. The lifecycle

```
                ┌──────────────────────────────────────────────┐
                │            settings.py boot                  │
                │ MORPHEUS_DEFAULT_APPS + EXTRA_APPS        │
                └─────────────────────┬────────────────────────┘
                                      ▼
                ┌──────────────────────────────────────────────┐
                │ app_registry.discover(paths)              │
                │   imports each <plugin>.app module           │
                │   discovers MorpheusPlugin subclass          │
                └─────────────────────┬────────────────────────┘
                                      ▼
                ┌──────────────────────────────────────────────┐
                │ app_registry.activate_all()  (AppReady)   │
                │   1. validate dependency graph               │
                │   2. topological sort by `requires`          │
                │   3. for each plugin in order: call ready(), │
                │      unless it cannot run here (skipped)     │
                └─────────────────────┬────────────────────────┘
                                      ▼
                ┌──────────────────────────────────────────────┐
                │ Each ready() registers hooks, GraphQL,       │
                │ URLs, admin, tasks, beat schedule entries    │
                └──────────────────────────────────────────────┘
```

If `ready()` raises, **only that plugin** is deactivated — siblings keep loading.
The exception is logged with a full traceback (see `plugins/registry.py:_apply_active`).

**An app that cannot run is not started (v0.179.0).** The registry skips an app
whose `min_morpheus` / `max_morpheus` leaves out the running release, or whose
`requires` names an app that is missing or not running, and records why in
`app_registry.skipped`. The Apps page shows the reason under the app ("Not
running"), Linda's `plugins.list` returns it as `not_running`, and the merchant's
switch refuses it with the same sentence. Each switch-on tries again, so an app
waiting for a requirement starts as soon as that one does. Protected and system
apps always start, with an ERROR in the log: the store does not work without
them. Before v0.179.0 an unmet `requires` only logged at ERROR and the app
started anyway.

---

## 4. Metadata reference

| Field | Type | Required | Purpose |
|---|---|---|---|
| `name` | `str` | ✅ | Snake_case identifier. **Must equal the directory name.** |
| `label` | `str` | ✅ | Human-readable name shown in the dashboard. |
| `version` | `str` | ✅ | PEP 440-style (e.g. `0.1.0`, `1.2.3a4`). |
| `description` | `str` | recommended | One-line what-it-does. |
| `author` | `str` | optional | Default `"Morph Team"`. |
| `url` | `str` | optional | Plugin homepage / docs. |
| `requires` | `list[str]` | optional | Plugin names this depends on (topological order). An app whose requirement is missing or not running is not started (§3). |
| `min_morpheus` | `str` | optional (default `''`) | The oldest Morpheus this app runs on, inclusive: `'0.179.0'`, or `'v0.179'` for every 0.179.x. Compared part by part as far as it names. |
| `max_morpheus` | `str` | optional (default `''`) | The newest Morpheus this app runs on, inclusive; `'0.180'` allows every 0.180.x. Empty means any. Protected and system apps ignore both bounds. |
| `conflicts` | `list[str]` | optional | Plugins this cannot coexist with. |
| `enabled_by_default` | `bool` | optional (default `True`) | `False` ships the plugin **installed-but-OFF** — the merchant opts in from Dashboard → Apps. Only affects the first run (when no `PluginConfig` row exists); after that the DB flag wins. Use it for anything that's inert without operator setup — an external integration that needs credentials/an IdP (`staff_sso`), or a protocol surface a merchant opts into (`agentic_checkout`) — as well as merchant-specific features (`booking_marketplace`). |
| `has_models` | `bool` | ✅ if you have models | If True, the plugin needs to be in `INSTALLED_APPS`. |
| `protected` | `bool` | optional (default `False`) | `True` means **no surface offers a disable** — the merchant's toggle refuses it and so do Linda's disable tools, because turning it off would soft-brick the platform. See the note below: this flag can only *add* protection. |
| `system` | `bool` | optional (default `False`) | `True` hides the app from the Apps catalogue entirely. For an app the merchant meets under a different name and never installed on purpose — `agent_core` is surfaced as Linda. Use sparingly: an app the merchant *can't see* is an app they can't reason about. |

The base class **validates** all metadata at class-definition time — typos
fail fast at import, not at runtime.

### Upgrading an app's stored data: `on_upgrade(previous)`

Bump `version` and override `on_upgrade` when a new version needs to change
what the store already holds (rename a setting key, backfill a field a
migration cannot fill):

```python
def on_upgrade(self, previous: str) -> None:
    # 2.0.0 renamed the `greeting` setting to `welcome_text`. Safe to run twice:
    # a value already moved is left as it is.
    config = self.get_config()
    if 'greeting' in config and 'welcome_text' not in config:
        self.set_config('welcome_text', config['greeting'])
```

It runs after the deploy's migrations, once per store, for an app that is on:
`PluginConfig.installed_version` records the version the store last ran, and a
compare-and-swap on that column lets exactly one web or Celery process run the
step (`plugins/compat.py:run_upgrades`). `previous` is `''` when nothing was
recorded (a new store, or one that ran a release before v0.179.0). The step runs
in one transaction with the version write; if it raises (or the process is
killed while it runs), its writes and the new version roll back and the next deploy
tries again, so write it to be safe twice. A
release put back records the lower version and runs nothing. Schema changes stay
in migrations.

### `protected` is one-way, on purpose

There is exactly one gate — `core.safety.is_plugin_protected(name)` — and every
surface that offers a disable reads it. It returns the union of three things:

1. the static floor in `core/safety.py:PROTECTED_PLUGINS`,
2. any app whose manifest declares `protected = True`, and
3. any app the active theme lists in `requires_plugins`: the theme's pages link
   that app's URLs, so switching it off would answer 500 on every page.

`core.safety.protection_reason(name)` says which, in words for the merchant.

A manifest can therefore **add** protection but never **remove** it. That
asymmetry is deliberate: an `app.py` is a file the AI is allowed to edit, while
`core/safety.py` sits in `FORBIDDEN_PATHS` and is not. If the flag were
authoritative in both directions, the safety boundary would be editable by the
thing it constrains.

This gate exists because the two lists it replaced had already drifted apart.
`PROTECTED_PLUGINS` was defined twice — once in `core/safety.py` gating the AI's
disable tools, once as a frozenset inside `admin_dashboard` gating the
merchant's toggle — and they disagreed on four apps. The dashboard refused to
disable `catalog`, `orders`, `payments` and `morpheus_brain`; the AI path
allowed all four. **The automated path was looser than the human one.** When you
add a classification about apps, put it on the app or in core — never a second
list inside a shell. Guarded by
`admin_dashboard/tests/test_disable_guards.py::ProtectedAppGuardTests`.

---

## 5. Extension points

All extension calls go inside `ready()`. They take effect once per process.

| Helper | What it does |
|---|---|
| `register_hook(event, handler, priority=50)` | Subscribe to a `MorpheusEvents.*` constant or any string. Lower priority runs first. |
| `register_graphql_extension(module)` | Module path of a class named `<X>QueryExtension` or `<X>MutationExtension`. |
| `register_urls(module, prefix='', namespace=name)` | Mount a URLconf module under a prefix. |
| `register_admin(Model, AdminCls)` | Register a Django admin entry. Idempotent. |
| `register_celery_tasks(module)` | Surface a tasks module to Celery autodiscovery. |
| `register_celery_beat(name, entry)` | Add a scheduled task entry (won't overwrite an existing one). |
| `register_context_processor(func)` | Add a template context processor. |

Calling any of these *outside* `ready()` raises a clear runtime error.

### 5.1 Modularity contract (SDK base)

This is the core of the App SDK. An app **lives entirely under
`plugins/installed/<name>/`** and surfaces in the rest of the product
**only by contributing** through the declarative hooks below. It never reaches
into core templates, the dashboard chrome, or a theme. Because every surface
is registry-driven, **turning the app off removes all of them at once** — the
WordPress "deactivate plugin → its widgets/menu items/shortcodes disappear"
contract.

The contribution surfaces an app may use:

| Surface | Method | Lands in | Auto-removed on disable? |
|---|---|---|---|
| **Storefront block** | `contribute_storefront_blocks()` | a theme slot via `{% storefront_blocks "slot" %}` | ✅ |
| **Dashboard page** | `contribute_dashboard_pages()` | a tab of a dashboard section, or a tool card on a settings category | ✅ |
| **Dashboard card** | `contribute_dashboard_cards()` | a widget on a section's landing page, beside other apps' cards | ✅ |
| **Settings panel** | `contribute_settings_panel()` | `/dashboard/settings/<category>/` form | ✅ |
| **Settings veto** | `refuse_settings(changes, user)` | returns why the form may not save these values, or `''` (rbac guards its enforcement switch) | ✅ |
| **Email template** | `contribute_email_templates()` | central list at Settings → Email templates | ✅ |
| **Agent command** | `contribute_agent_tools()` | Linda's tool catalogue (the agent runtime + MCP) | ✅ |
| **Agent skill** | `contribute_skills()` | a named tool bundle Linda opts into | ✅ |
| **Janus skill** | a `janus_skills/<skill>/SKILL.md` folder in the app (no method) | Linda's skill index, every turn | ✅ (gone the next turn) |
| **Hook subscriber** | `register_hook(event, handler)` in `ready()` | the `core.hooks` event bus | ✅ (handler isn't re-registered) |

Beyond `ready()`-time imperative registration, plugins **declaratively
contribute** features. The registry calls the `contribute_*` methods after
`ready()` and aggregates the results into platform-wide indexes
(`plugins/registry.py:_collect_contributions`) — when a merchant **enables**
the plugin, every contribution lights up at once; when they disable it,
`_drop_contributions` strips them back out.

```python
from morpheus.app import DashboardCard, DashboardPage, SettingsPanel, StorefrontBlock

class AdvancedShopPlugin(MorpheusPlugin):
    name = 'advanced_shop'
    label = 'Advanced Shop'
    version = '0.1.0'

    def contribute_storefront_blocks(self) -> list:
        return [
            StorefrontBlock(
                slot='home_below_grid',
                template='advanced_shop/blocks/recently_viewed.html',
                priority=10,
            ),
            StorefrontBlock(
                slot='pdp_below_form',
                template='advanced_shop/blocks/related_products.html',
            ),
        ]

    def contribute_dashboard_pages(self) -> list:
        # Routed at /dashboard/apps/advanced_shop/<slug>/; a tab of Products.
        return [
            DashboardPage(
                label='Bulk price edit',
                slug='bulk-price',
                view='plugins.installed.advanced_shop.views.bulk_price_view',
                icon='edit-3',
                section='products',    # which sidebar section's tabs it joins
                order=80,              # where among them
            ),
        ]

    def contribute_dashboard_cards(self) -> list:
        # A widget on the Products list, next to other apps' cards. The data
        # callable returns {value, caption, rows, tone, empty} or None.
        return [
            DashboardCard(
                section='products',
                title='Low stock',
                data='plugins.installed.advanced_shop.cards.low_stock_card',
                url='/dashboard/apps/advanced_shop/bulk-price/',
                icon='alert-triangle',
                capability='catalog.read',
            ),
        ]

    def contribute_settings_panel(self) -> SettingsPanel | None:
        # Rendered as a form under /dashboard/settings/<category>/.
        return SettingsPanel(
            label='Advanced Shop',
            schema=self.get_config_schema(),
            category='storefront',     # which settings category to file under
        )

    def get_config_schema(self) -> dict:
        return {
            'type': 'object',
            'properties': {
                'show_recently_viewed': {'type': 'boolean', 'default': True},
                'low_stock_threshold':   {'type': 'integer', 'default': 5},
            },
        }

    def ready(self) -> None:
        # The 4th surface: subscribe to the cross-plugin event bus. The
        # handler is wired only while the app is active, so disabling the
        # app stops it firing — no dangling subscriber.
        from core.hooks import MorpheusEvents
        self.register_hook(MorpheusEvents.ORDER_PLACED, self.on_order, priority=80)

    def on_order(self, order, **kwargs):
        ...   # always accept **kwargs; wrap the body so a bad row can't break the chain
```

### A storefront block's scripts carry the page's nonce (v0.137.0)

A block can land on the cart, the checkout or another page where a shopper types
a card, and those pages enforce a policy that runs a script only when its tag
carries the response's nonce. So every `<script>` a block template writes says
`nonce="{{ csp_nonce }}"`, and a template tag that writes one takes the context
(`takes_context=True`) and adds `core.security_headers.script_nonce(context)`.
Attach behaviour with `addEventListener`; an `onclick=` attribute does nothing on
those pages. A script from a new third-party origin goes into
`PAYMENT_PAGE_SCRIPT_ORIGINS` and [`CHECKOUT_SCRIPTS.md`](CHECKOUT_SCRIPTS.md) in the
same change. `core/tests/test_payment_page_csp.py` renders every payment page with
every script-writing app switched on and fails on a script without the nonce.

### Where an app's dashboard entries land (v0.81.0)

The dashboard has **one taxonomy**, owned by the shell
([`admin_dashboard/navigation.py`](../plugins/installed/admin_dashboard/navigation.py)
and [`settings_categories.py`](../plugins/installed/admin_dashboard/settings_categories.py)).
An app files each entry into it; it never adds a sidebar link of its own.

* **The sidebar is the sections**: Home · Linda (`ai`) · Orders · Products ·
  Customers · CRM · Vendors · Affiliates · Marketing · Sales channels (`channels`) ·
  Content · Analytics · SEO, then Settings. A section with nothing in it is not listed.
* **`DashboardPage(nav='main', section=…)`** is a **tab** at the top of that
  section's pages, ordered by `order`. Pages that share a **`group=`** label
  fold into one tab with sub-tabs (use it when an app has several pages —
  affiliates' seven, a channel's catalog + ads). A big app keeps its own pages;
  it just gets one tab instead of seven sidebar links.
* **`nav='hidden'`** routes the page and keeps its section (the sidebar and
  breadcrumb still know where you are) but gives it no tab — the right choice
  for a detail page, or a page a card links to.
* **`nav='settings', section=<category>`** is a **tool card** on that settings
  category's page (with `hint=` as its one-line description). Settings pages are
  never sidebar links. It is for setting something up; a page staff work in (a
  stock list, translations, a report) is a tab of its section.
* **`DashboardCard(section=…)`** is a widget on a section's landing — `orders`,
  `products`, `customers` (above the list, when it is unfiltered), `marketing`
  (the overview at `/dashboard/marketing/`), `analytics` (below the report). The
  data callable returns `{value, caption, rows, tone, empty, url}` (or `None` to
  stay off the page); the shell draws every card alike, shows an error state if
  it raises, and gates it on `capability` under rbac `enforce`. **When an app's
  whole page is a summary, make it a card** and hide the page behind it.
* **`SettingsPanel(category=…)`** is a form on that category: `general`,
  `products`, `payments`, `shipping`, `storefront`, `channels`, `marketing`,
  `seo-analytics`, `ai`, `notifications`, `team`, `developer`, `data`. Leaving it blank files it under
  "Other apps", which no in-tree app uses.

Older keys (`growth`, `cms`, `catalog`, `marketplace`, `b2b`, `crm`; `taxes`,
`access`, `security`, `checkout`, `content`, `customers`, `settings`) are
aliased to their new homes. A key that matches nothing is a `manage.py check`
warning (`morpheus.W003`–`W005`) — a warning, not an error, so an older
out-of-tree app never stops a boot — and the entry is reachable only from the
Apps catalogue. The catalogue groups apps by the same areas and lists what each
one adds.

**Storefront slot names the reference theme (`dot_books`) renders today:**

| Slot | Page · position |
|---|---|
| `home_above_grid`, `home_below_grid` | Home — top / bottom of content |
| `pdp_below_price`, `pdp_below_form`, `pdp_above_long_description` | Product detail |
| `cart_summary_extra` | Cart — order-summary panel, below the total |
| `global_below_body` | Every page — end of `<body>` |

This is the **full implemented set**; the canonical catalog (with positions
and per-slot context) lives in the Theme SDK,
[THEME_DEVELOPMENT.md § 6 Placeholders / slots](THEME_DEVELOPMENT.md#6-placeholders--slots--the-themes-core-job).
Custom themes may expose additional slots — slot names are loose strings, so a
block targeting a slot the active theme doesn't render simply shows nothing.
(There is **no** `account_nav` / `account_page` slot yet — see "planned" in the
Theme SDK; account surfaces can't be contributed the clean way until the
[modular-OS plan](plans/modular-os-2026-06.md) ships them.)

### 5.2 Email templates (the central registry)

Morpheus has **one** place for transactional email — Settings → Email
templates — the WooCommerce *Settings → Emails* analog. Core ships the
order/refund/welcome lifecycle; **plugins add their own emails to the same
list** so a merchant edits every message the store can send in one screen,
never plugin-by-plugin. Contribute an `EmailTemplateDef` per email:

```python
from morpheus import EmailTemplateDef

class AffiliatesPlugin(Plugin):
    name = 'affiliates'

    def contribute_email_templates(self) -> list:
        return [
            EmailTemplateDef(
                key='affiliate_approved',          # globally-unique, namespace it
                label='Affiliate approved',
                default_subject='You’re approved — welcome aboard',
                group='Affiliates',                # display group in the central list
                description='Sent when you approve an affiliate application.',
            ),
        ]
```

Three pieces make one email:

1. **The def** (above) — registers the email in the central list, grouped
   under `group`, editable like any core template.
2. **The default bodies** — ship `templates/emails/<key>.txt` and
   (optionally) `templates/emails/<key>.html` inside your plugin. The `.html`
   extends the shared `emails/_layout.html`. These are what the editor shows
   and what "Reset to default" restores to.
3. **The send** — call `core.emails.send_templated_email(key, to=…,
   subject=…, ctx=…)`. It renders your bodies through Django's template
   engine (so `{{ order.total }}`-style placeholders work) **but a merchant's
   dashboard override wins** — same pipeline as the core lifecycle emails.
   Failures are logged, never raised, so a flaky SMTP host can't break the
   action that triggered the email.

```python
from core.emails import send_templated_email

send_templated_email(
    'affiliate_approved',
    to=affiliate.user.email,
    subject='You’re approved — welcome aboard',   # fallback if no override
    ctx={'affiliate': affiliate, 'dashboard_url': url},
)
```

**Disable contract:** the def is contributed only while the plugin is
enabled, so disabling the plugin removes its emails from the central list
(its `templates/emails/` defaults go with the plugin directory). Don't send
plugin email with a hand-rolled `EmailMultiAlternatives` — that bypasses the
central editor and the override pipeline.

### 5.3 Giving Linda commands (`contribute_agent_tools`)

**This is how a plugin teaches Linda — the built-in assistant — to operate its
domain.** When a plugin is enabled it contributes `Tool`s; the registry adds
them to Linda's catalogue (and the MCP surface); when the plugin is disabled
the registry drops them. So Linda's power is **plugin-driven and disable-safe** —
install a plugin and she gains its commands, remove it and they vanish. A tool
is a plain function + metadata (name, description, JSON-Schema args, **scopes**);
the runtime enforces scopes before every call, so a command is only as
privileged as the scopes it declares.

```python
from morpheus import Plugin
from core.agents import tool
from core.agents.tools import ToolResult

@tool(
    name='loyalty.adjust_points',                 # namespaced: <domain>.<verb>
    description='Add or remove loyalty points for a customer. Use a negative '
                'amount to deduct. Confirm with the user before deducting.',
    scopes=['crm.write'],                          # enforced by the runtime
    schema={
        'type': 'object',
        'properties': {
            'email': {'type': 'string'},
            'points': {'type': 'integer'},
            'reason': {'type': 'string'},
        },
        'required': ['email', 'points'],
    },
)
def adjust_points(*, email: str, points: int, reason: str = '') -> ToolResult:
    ...  # do the work; return a dict or ToolResult
    return ToolResult(output={'ok': True, 'new_balance': 1234})

class LoyaltyPlugin(Plugin):
    name = 'loyalty_points'
    def contribute_agent_tools(self) -> list:
        return [adjust_points]
```

Conventions:
- **Name** `<domain>.<verb>` (`orders.refund`, `seo.set_meta`). The domain
  prefix is what `platform.capabilities` groups by.
- **Description** is the prompt the model reads to decide when to call it —
  write it for the model, and say when to *confirm with the user* for writes.
- **Scopes** gate it (see [§5.1](#51-modularity-contract-sdk-base) /
  `agent_mcp/scopes.py`). Read tools can use `scopes=[]` (public).
- For a related set of tools + a prompt prelude, bundle them with
  `contribute_skills()` so Linda opts into them as a unit.
- To teach Linda a routine (how to work a returns queue, what to check before a
  refund), ship a Janus skill: a folder `janus_skills/<skill-name>/SKILL.md` in
  the app, with `name:` and `description:` front matter, plus any plain text files
  it refers to. Each turn copies the skills of core and of every active app into
  the conversation's home (`janus_home.stage_store_skills`), so a switched-off
  app's skills are gone from the next turn and an edit the agent makes lasts that
  turn only. Links and hidden files are not copied. A skill names only tools Linda
  has, from core or from its own app: another app's tool stops existing when that
  app is off (`agent_mcp/tests/test_linda_turn.py`). The merchant's "Use the
  built-in store skills" switch on the Janus page turns them all off.

**An app with no tools is invisible to Linda in everyday use.** Her
introspection tools — `plugins.describe(name)`, `platform.capabilities`, the
`db.*` schema and row tools and the `fs.*` file readers — are offered only in
Developer mode (`core/assistant/gates.py:DEVELOPER_TOOLS`), so a merchant's
Linda cannot read your models or code to work out what the app does. Ship
`contribute_agent_tools` with every action staff can take (`manage.py
morph_create_plugin` scaffolds `agent_tools.py` for it): a merchant action
without its tool is half-built (ADR 0039).

**Name the tool next to the view (v0.182.0).** CI's `scripts/check_agent_coverage.py`
finds every staff view that accepts a POST (one with `@staff_member_required`,
`@staff_required` or `@require_capability`, or a `DashboardPage` view) and fails
unless the module that defines it maps it:

```python
# views.py, next to the views
AGENT_TOOLS = {
    'coupon_edit': 'coupons.update',  # the tool that makes the same change
    'mfa_enroll': 'none: a second factor is set up by its owner, never by an agent',
}
```

The value is a tool some app registers, or `none:` with the reason an agent must
never make that change. "Not built yet" is not a reason: build the tool. A
`SettingsPanel` needs no entry, because `settings.set` saves the same schema; a settings
page you wrote yourself does. Views without a tool
when the check shipped are listed in `scripts/agent_coverage_baseline.json`. When you
cover one of them, also remove its entry: run `python scripts/check_agent_coverage.py
--save` in the same change.

### 5.4 Help for store staff (`help.md`)

Every app ships `plugins/installed/<app>/help.md`, the page staff read at
`/dashboard/help/<app>/` and Linda reads through `help.read`:

    ---
    summary: One plain sentence, at most 140 characters, about what the app does for the store.
    ---

    ## What it's for
    ## Set it up
    ## Common tasks
    ## Good to know

- Only those headings, in that order; "What it's for" is required; 60–400 words.
- Describe only what the code does today, in plain words. Call the assistant Linda.
- Never write a URL to the store's own pages. Use markers, resolved live:
  `[text](page:<slug>)` (one of your `DashboardPage` slugs; `page:<app>/<slug>` for
  another app's), `[text](settings:<app>)`, `[](field:<app>.<key>)` (a field of your
  settings panel, shown by its live label), `[](section:<key>)` (a sidebar section),
  `[text](app:<name>)` (another app's help). Empty link text shows the live label.
- Everything else on the page is generated from your manifest: where your pages and
  settings are, what you add to the shop, your agent tools, the events you listen to.

`release_notes/tests/test_help_files.py` and `test_help_markers.py` fail on a missing
guide, a marker that names nothing, a heading outside the set, or developer words.

### Enable / disable lifecycle

Toggled from `/dashboard/apps/`. Enable and disable are exact mirrors —
**that symmetry is the whole point.**

**On enable:**

1. Toggle flips `PluginConfig.is_enabled` in the DB.
2. On boot the registry calls `ready()` (imperative registration) and the
   `contribute_*` methods, then `_collect_contributions` merges the results
   into the platform indexes.
3. `{% storefront_blocks "slot" %}` now finds the app's blocks
   (`storefront_blocks_for`).
4. The dashboard shows the app's pages — `admin_dashboard/navigation.py` turns
   `dashboard_pages()` into its section's tabs and its settings tool cards, and
   `admin_dashboard/base.html` loops over them. No hard-coded entry anywhere.
5. The settings panel shows under its category in `/dashboard/settings/`.

**On disable** (`registry.deactivate` → `_drop_contributions`):

- Storefront blocks are dropped from the index → every `{% storefront_blocks %}`
  slot the app fed renders **empty**. Its `/dashboard/apps/<plugin>/...` and
  storefront routes 404.
- Dashboard pages leave `dashboard_pages()` → the app's tabs and settings
  tool cards **vanish** (the section leaves the sidebar too if nothing else
  was in it).
- Dashboard cards leave `dashboard_cards()` → the app's widgets leave their
  landing pages.
- The settings panel leaves `all_settings_panels()` → its form **vanishes**
  (and its category leaves the settings sidebar if it had nothing else).
- Hook subscribers are not re-registered → the app stops reacting to events.

Nothing the app added survives the toggle — provided the app followed the
contract and didn't smuggle a surface into core/theme code.

**Every process follows the switch** (v0.172.0). The toggle runs in one web
worker; the others, and the Celery workers, follow before their next request or
task (`AppRegistry.reconcile`). Three things follow from that:

- `on_disable()` runs **once**, in the process that took the click, also when the
  app's `ready()` failed there. Put store-wide
  tear-down there (removing a provider row, say). Anything per process (a setting,
  a module-level flag) belongs behind `app_registry.is_active("<name>")`, which
  every process answers for itself.
- `ready()` can run at request time, in a worker that started with the app off.
  It must not assume it runs at boot. When it raises, the app stays off in that
  worker and the error is logged.
- A beat schedule entry the app adds in `ready()` (`register_celery_beat`) starts
  or stops at the next restart, because beat runs no tasks to follow the switch.
- The GraphQL schema is built once per process: an app that started off gets its
  GraphQL fields at the next restart, and an app switched off keeps its fields in
  the schema until then, so a resolver of an app that can be switched off asks
  `is_active` first.

Switch an app from code with `plugins.services.set_enabled(name, enabled,
actor)`, never by writing `PluginConfig.is_enabled`: a stored switch with no token
bump reaches the other workers only at their next timed re-read.

**Protected apps.** `core.safety.is_plugin_protected(name)` is the one gate
the dashboard and Linda's disable tools ask. It covers the floor in
[`core/safety.py:PROTECTED_PLUGINS`](../core/safety.py) (read the tuple for the
current list), any app whose manifest says `protected = True`, and any app the
active theme lists in `requires_plugins`. These *are* shipped as plugins (the
engine is plugin-native all the way down), but disabling one would soft-brick
the install — e.g. turning off `admin_dashboard` 404s the whole `/dashboard/`.
The guard exists precisely *because* disable genuinely removes surfaces.
Everything else is freely toggleable.

> To check enabled state in code, use `app_registry.is_active("<name>")`
> (Python) or the `active_plugins` context list in templates
> (`{% if 'reviews' in active_plugins %}`). There is **no** `is_enabled()`
> method on the registry and **no** `{% plugin_enabled %}` tag yet (the tag is
> [proposed](plans/modular-os-2026-06.md)). Reading from the registry/context
> is what makes a surface auto-hide; an `{% if %}` over hard-coded markup does
> not — the markup still ships, it's just hidden.

### Two litmus tests

Every app must pass both. They're the acceptance criteria for "is this
properly modular":

1. **Delete-dir test.** `rm -rf plugins/installed/<name>/` and remove it from
   `MORPHEUS_DEFAULT_APPS` → the app is gone with **no dangling reference**.
   No other plugin, no theme, no core template names it. (Cross-plugin
   coupling goes through `core.hooks`, never a direct import — see
   [LAW 4](../RULES.md#law-4--plugins-communicate-via-hooks--outbox).)
2. **Disable test.** Toggle the app off in `/dashboard/apps/` → **every
   surface it added vanishes** — sidebar pages, settings panel, storefront
   blocks, account tiles, cards. If any surface remains, it was hard-coded
   somewhere it shouldn't be.

### Anti-patterns — do NOT do these

Each of these welds an app's surface into code the app doesn't own, so it
**fails the disable test** — the surface outlives the toggle:

- ❌ **Hard-coding a plugin's nav into `admin_dashboard`.** Adding
  `<a href="/dashboard/apps/<plugin>/...">` to the dashboard chrome instead of
  returning a `DashboardPage`. (Even guarded by `{% plugin_enabled %}` it's a
  smell — the navigation already lists contributed pages, and a guarded link
  is a second listing that drifts. Since v0.81.0 `base.html` links no app page
  at all; reviews, draft orders and tracking, the last three, contribute their
  own entries.)
- ❌ **Hard-coding a plugin's settings UI into `admin_dashboard`.** A
  `settings_<x>()` view + `if category == 'x'` dispatch instead of
  `contribute_settings_panel()`. The **payments** plugin is the current debt —
  its settings live in `admin_dashboard` and it ships **no**
  `contribute_settings_panel()`, so the panel can't follow the plugin.
- ❌ **Hard-coding a plugin's account tile/page into the storefront or a
  theme.** The **loyalty** points tile is baked into the storefront account
  view + the theme's `account_home.html`, so it survives disabling loyalty —
  the canonical violation. (It can't be done right yet — the `account_nav` /
  `account_page` slots are still [planned](plans/modular-os-2026-06.md). Until
  they land, don't add new account surfaces this way.)

See [`plans/modular-os-2026-06.md`](plans/modular-os-2026-06.md) for the full
audit of current violations and the plan to migrate each one onto a real
contribution mechanism.

---

## 6. Models, migrations, indexes

* Use `UUIDField(primary_key=True, default=uuid.uuid4, editable=False)` — see [LAW 7](../RULES.md#law-7--all-primary-keys-are-uuids).
* Use `MoneyField` from `djmoney` for currency — see [LAW 6](../RULES.md#law-6--safe-money-and-immutable-states).
* State machines use `django-fsm` `FSMField` with `@transition` decorators.
* Index every field you `filter()` on: `db_index=True` for single columns, `models.Index(fields=[…])` in `Meta` for composites.
* Run `python manage.py makemigrations <plugin>` after every model change.
* Run `python manage.py makemigrations --check --dry-run` in CI to catch missing migrations.
* A migration must leave the previous release working, because the store may go back to it. `manage.py release` refuses one that removes or renames a column or table, runs raw SQL, makes a nullable column NOT NULL, or adds a NOT NULL column without `db_default` (`core/migration_safety.py`). Changes to a table the same release creates are fine. The steps:
  * **A new NOT NULL column** gets `db_default`; a boolean is `models.BooleanField(default=False, db_default=False)`. A field that cannot have one (a `MoneyField`) goes in with `null=True`, every write fills it, and a later release makes it NOT NULL.
  * **Removing a column** takes two releases. The first takes the field off the model in state only, so the column is still there for the previous release:

    ```python
    migrations.SeparateDatabaseAndState(
        state_operations=[migrations.RemoveField('product', 'legacy_sku')],
        # Only for a NOT NULL column, which the new model no longer writes:
        database_operations=[
            migrations.AlterField('product', 'legacy_sku', models.CharField(max_length=64, null=True)),
        ],
    )
    ```

    Deleting the field from `models.py` alone makes `makemigrations` write a plain `RemoveField`, which drops the column at once. The second release puts the field back in the state for a moment and removes it for real, so Django writes the drop for each database (sqlite refuses a raw `DROP COLUMN` on an indexed column), and says why that is safe on its `Migration` class:

    ```python
    morpheus_contract = 'nothing reads product.legacy_sku since v0.120.0'
    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.AddField('product', 'legacy_sku', models.CharField(max_length=64, null=True)),
            ],
        ),
        migrations.RemoveField('product', 'legacy_sku'),
    ]
    ```
  * **A table** goes the same way: a `DeleteModel` in `state_operations` first, then a release later a `CreateModel` in `state_operations` followed by a plain `DeleteModel`. **A rename** is an addition and a later removal.

See [`SKILLS.md` → Add a model](../SKILLS.md#skill-add-a-model).

### Extending catalog.Product (a vertical)

When your app sells something that is a product with extra data (a bookable
experience, a rental, a course), extend `catalog.Product` instead of keeping a table
of your own: a parallel table is invisible to the dashboard's Products page, the
assistant's product tools, web stories, translations and search.
`booking_marketplace` is the reference (`products.py`, `product_card.py`):

* A `OneToOneField('catalog.Product', related_name=...)` on your model, declared with
  `catalog` in `requires`. Product owns name, slug, descriptions, price, category,
  vendor, photos and status; your model keeps only what Product has no field for.
* If it is not bought from a cart, give the Product `product_type='service'`. Shopping
  surfaces list `Product.objects.shoppable()` (active, not a service) and
  `CartService.add_item` refuses a service; redirect `/products/<slug>/` to your page
  (an seo `Redirect` stored under a source other than `auto_slug`, which the slug
  watcher rewrites).
* Keep your copies in step from `PRODUCT_UPDATED` (in its own savepoint) and push your
  own editor's changes with an instance `save()`, never `QuerySet.update()`.
* Put your fields on the product editor with a `PRODUCT_FORM_CARDS` card (below).
* Copy files into a Product's images; never point a `ProductImage` at your file, because
  it deletes its file with its row.

---

## 7. GraphQL — queries, mutations, permissions

```python
# graphql/queries.py
import strawberry
from api.graphql_permissions import has_scope, require_authenticated

@strawberry.type
class DiscountEngineQueryExtension:

    @strawberry.field(description="Discount rules visible to the caller.")
    def discount_rules(self, info: strawberry.Info) -> list[str]:
        require_authenticated(info)
        if not has_scope(info, "read:discounts"):
            return []
        # … fetch + return
        return []
```

In `app.py`:

```python
def ready(self) -> None:
    self.register_graphql_extension(
        "plugins.installed.discount_engine.graphql.queries"
    )
```

Convention: the class name **must end in `QueryExtension` or
`MutationExtension`**. The schema assembler scans for these and merges them
into the root `Query` / `Mutation` types.

### Permission helpers

| Helper | Behavior |
|---|---|
| `require_authenticated(info)` | Raises `PermissionDenied` if no session/token/agent. |
| `has_scope(info, "read:foo")` | True for an admin staff user, an API key with the scope, or an agent with the scope. |
| `current_customer(info)` | Returns the logged-in user or `None`. |
| `current_channel_id(info)` | Returns the channel id from the API key / agent — for multi-tenancy filtering. |

`PermissionDenied` is mapped to a structured GraphQL error
(`extensions.code: PERMISSION_DENIED`) by the schema extension in `api/schema.py`.

### Eager-load to avoid N+1

```python
qs = (
    Order.objects
    .select_related("customer", "channel")
    .prefetch_related("items", "items__product", "events")
)
```

Add a regression test using `assertNumQueries(...)`.

---

## 8. URLs and views

```python
# urls.py
from django.urls import path
from . import views

app_name = "discount_engine"

urlpatterns = [
    path("", views.index, name="index"),
]
```

```python
# app.py
def ready(self) -> None:
    self.register_urls(
        "plugins.installed.discount_engine.urls",
        prefix="discounts/",
    )
```

URLs land at `/discounts/` (no leading slash on the prefix; Django adds it).

### Pages vs machine endpoints (`surface=`)

A route mounted at the root is assumed to be a **page**, which means
`i18n_patterns` language-prefixes it once the store has more than one language.
That is right for `/discounts/` and wrong for a file a crawler fetches — a
sitemap has no French translation, and publishing `/fr/robots.txt` alongside
`/robots.txt` just duplicates every discovery file per language. Declare it:

```python
self.register_urls(
    "plugins.installed.my_app.urls",
    prefix="",
    surface="chrome",     # never language-prefixed
)
```

Use `surface="chrome"` for `robots.txt`, `sitemap*.xml`, `llms.txt`,
`/.well-known/*`, feeds and JSON endpoints; leave it unset for customer-facing
pages.

### Your pages and SEO

You get title, description, canonical, robots, Open Graph and structured data
for free — but only if the SEO layer can tell what your page *is*. Answer
`SEO_RESOLVE_PAGE`:

```python
def ready(self) -> None:
    self.register_hook(events.SEO_RESOLVE_PAGE, self.on_seo_resolve_page, priority=40)

def on_seo_resolve_page(self, value, request=None, context=None, **kwargs):
    # First non-None answer wins — return `value` untouched unless the URL is yours.
    if value is not None or request is None:
        return value
    match = getattr(request, "resolver_match", None)
    if getattr(match, "namespace", "") != self.name:
        return value
    # From CORE — your app must be able to describe its pages without importing
    # the seo app, which it does not depend on and which may be disabled.
    from core.seo_page import KIND_LISTING, SeoPage

    return SeoPage(kind=KIND_LISTING, subtype="lookbook", path=request.get_full_path(),
                   title=(context or {}).get("seo_title", ""), context=context or {})
```

To add properties to the JSON-LD graph for data you own (a rating, a video, a
policy), subscribe to `SEO_JSONLD_GRAPH` instead of emitting your own
`<script type="application/ld+json">` — a page carries one graph, and a second
block competes with it. Never write `<title>`, a canonical or `og:*` from a
plugin template (ADR 0036).

**If your app owns a catalogue of its own**, contribute it to `/llms.txt` and
`/llms-full.txt` through `SEO_LLMS_SECTIONS`. seo can only enumerate
`catalog.Product`, so a vertical whose listings live in its own models (a
marketplace's bookings, a venue's rooms) publishes *nothing* to AI crawlers
otherwise — and worse, seo used to emit the `## Products` heading regardless,
so the file stated the shop had an empty catalogue. Return
`[*value, {"title": "Stays", "lines": ["- [Name](url)", ...]}]`; `base` (no
trailing slash) and `full` arrive as kwargs. A section with no rows is dropped.

**If your app replaces one of the shell's routes** (the book vertical swaps
`/categories/` for `/genres/`), the shell must gate the swap on
`app_registry.is_active("<you>")` **and** whoever lists that route in the
sitemap has to gate it the same way. An ungated swap leaves every other store
301'ing a sitemap url to a route only your plugin mounts — see
`storefront/sitemap.py`.

**If your page is a private surface**, say so through `SEO_ROBOTS_RULES` rather
than asking for an edit to the seo app. `value` is a
[`core.robots.RobotsDocument`](../core/robots.py) — call `disallow()`,
`allow()` or `sitemap()` and return it. The lines apply to every crawler group.

**If your page paginates**, two things are required of you. Return `404` for a
page number past the end (Django's paginator clamps it to page 1, which turns
every integer into an indexable duplicate of your first page), and put the
paginator page in your template context as **`page_obj`** — the canonical only
trusts `?page=` when a real paginator is present, so a listing that hides its
paginator will canonicalise all of its pages onto page 1 and de-index the rest.
`?page=1` is redirected to the clean URL for you. `core.utils.pagination`
does both (`paginate_or_404(rows, per_page, request)`), and `{% page_href n %}`
(`{% load morph %}`) builds a page link that keeps the listing's filters and
names page 1 by its clean URL.

**If your page lists things, say how many.** Put **`seo_item_count`** (an int)
in the context — or a real paginator as `page_obj`. A listing that shows
nothing answers 200 with "nothing here", which a search engine files as a soft
404; the SEO layer marks such a page `noindex, follow` on its own once it knows
the count. Leave it out and nothing changes: unknown is not zero. Two related
context keys: **`seo_noindex_reason`** (a string) holds a page back for a reason
you state — a placeholder, a preview — and a listing filtered by `?q=` is
treated as internal search results (`noindex, follow`) whoever owns it.

**List your pages in the sitemap only while they have content.** A
`SITEMAP_URLS` subscriber that appends an index page unconditionally invites
crawlers to an empty page on every store that has nothing in it yet. Check, then
append — `storefront/sitemap.py` and `booking_marketplace/sitemap.py` show the
shape.

**If your app's listings belong to a catalog vendor** (a marketplace host's
experiences, a venue's rooms), answer two hooks so the vendor's page is not an
empty "0 listings" page: `VENDOR_LISTING_COUNTS` (add `{str(vendor_pk): n}` —
the directory and the sitemap read it) and `STOREFRONT_VENDOR_SECTIONS` (append
`{'key', 'title', 'template', 'context', 'count', 'order', 'jsonld_items'}` — the
vendor page renders it). The count you report must be what your section
renders. **If your inventory is the store's inventory**, answer
`STOREFRONT_SEARCH_PATH` so a search lands on it (only when the catalogue is
empty — a mixed store keeps the catalogue's search). **If you render a CMS
page at a route of your own**, claim it with `CMS_PAGE_PATH` so it has one URL.

**Building URLs by hand?** Carry the language prefix:
`core.utils.i18n.localized_path(request, '/hotels/x/')` gives `/sr/hotels/x/` on
a Serbian page. A hardcoded redirect target sends the visitor back to the
default language and tells a crawler the two trees are one page.

### Adding a card to somebody else's edit form

Products, categories, collections and CMS pages each fire a pair of events: a
filter that collects cards, and an event fired after the entity is saved. Use
them instead of editing the shell's template — a card contributed this way
disappears when your app is disabled, which an edit to `admin_dashboard` does
not.

| Entity | Filter (`value=list[dict]`) | Fired after save |
|---|---|---|
| Product | `PRODUCT_FORM_CARDS` (`product=`) | `PRODUCT_FORM_SAVED` |
| Category | `CATEGORY_FORM_CARDS` (`category=`) | `CATEGORY_FORM_SAVED` |
| Collection | `COLLECTION_FORM_CARDS` (`collection=`) | `COLLECTION_FORM_SAVED` |
| CMS page | `PAGE_FORM_CARDS` (`page=`) | `PAGE_FORM_SAVED` |

Every filter also receives `request=`, which you need if your card re-fills
itself from POST on a validation re-render. Append
`{'template': ..., 'context': {...}, 'order': int}`; the save event carries
`post=` and `files=`.

### Adding to the dashboard shell itself

Two filters cover the parts of the shell that are not a page. Both receive
`request=` and both are gated on your app being active, so what you contribute
disappears on disable — an edit to `admin_dashboard` would not.

| Filter | `value` | Renders |
|---|---|---|
| `DASHBOARD_USER_MENU` | `list[dict]` | Entries in the top-right account dropdown |
| `DASHBOARD_BODY_END` | `list[str]` | Template paths included at the end of `<body>` |

A menu entry is `{'label', 'url', 'icon', 'order', 'attrs'}` — `order` sorts,
and `attrs` is a dict of extra HTML attributes, which is how you hang a
`data-*` hook your own script binds to. `DASHBOARD_BODY_END` is the shell's
equivalent of the storefront's `global_below_body` slot: it is the only way to
ship a dialog or overlay into every dashboard page without the shell importing
you. The `feedback` app uses both — one entry, one modal.

```python
def on_user_menu(self, value, **kwargs):
    value.append({'label': 'Send feedback', 'url': '#', 'icon': 'message-square-warning',
                  'order': 50, 'attrs': {'data-feedback-open': '1'}})
    return value
```

### Answering the dashboard's search box

Cmd+K lists the dashboard's pages, every app, each field of every settings
panel, the emails and the guides by itself. Records are yours to add: subscribe
`DASHBOARD_SEARCH` (a filter; `value` is the list of hits, kwargs `query`,
`words`, `user`) and append rows of your own models with
`plugins.dashboard_search.add()`. Name the fields a word may be in, the label,
the link and the capability the page needs; a row matches when every word, as
typed, is in one of the fields. A switched-off app's handler is skipped, so its
records leave the search with it; a handler that raises is skipped too, which is
why its test should call it directly.

```python
def on_dashboard_search(self, value, query='', words=None, **kwargs):
    from plugins import dashboard_search as ds
    from plugins.installed.marketing.models import Coupon

    return ds.add(
        value, Coupon, query, words, fields=('code', 'name'),
        section='Coupons', kind='coupon', icon='ticket', capability='marketing.write',
        label=lambda c: c.code, hint=lambda c: c.name,
        url=lambda c: f'/dashboard/marketing/coupons/{c.pk}/',
    )
```

Long text goes in `text=('description',)`: it is searched from three letters on,
ranked after the names, and the hit quotes the passage. A record without a page of
its own links the list it is on, `url=lambda r: ds.one('/dashboard/reviews/', r)`,
and that list shows it alone with `rows = ds.only(request, rows)` before the slice.
`ds.create(value, words, 'New coupon', '/dashboard/marketing/coupons/new/',
capability='marketing.write')` offers a form when someone types "new coupon".

The link must be a dashboard address (`/…`; anything else is dropped) and the
icon a name the dashboard draws (`base.html`'s glyph map).

**Your routes resolve before the app-discovery router.** Plugin URL mounts are
included most-specific-prefix first, so anything you register under
`dashboard/apps/<name>/` wins over the shell's
`apps/<str:plugin>/<slug:slug>/` discovery route — which acts as a *fallback*
for DashboardPage slugs you did not mount yourself. (Before v0.53.0 the order
was reversed and a one-segment route of your own was silently swallowed;
bookvault shipped dead endpoints that way. Guarded by
`core/tests/test_registry_url_ordering.py`.)

**Your save handler must key off something the card itself posts**, never off
the absence of a value:

```python
def on_product_form_saved(self, product=None, post=None, **kwargs):
    if not post or 'my_card_field' not in post:
        return  # the card wasn't rendered — do NOT write blanks
    ...
```

Without that check, a POST from a form that never rendered your card writes
empty values over whatever the merchant had stored. That is how the SEO panel
would have silently wiped every product's meta description and flipped noindex
pages back into the index.

### A portal for partners on the storefront

The affiliate portal (`/affiliates/me/`) and the vendor portal (`/vendor/me/`)
share one shell: `plugins/partner_portal.py` (the period picker, comparison with
the previous period, chart geometry, the tabs) and the templates in
`plugins/templates/partner_portal/`. `base.html` extends the theme's
`storefront/base.html` and styles the header, tabs, KPI tiles, cards, tables and
empty states only from the theme's tokens (`--paper`, `--ink`, `--accent`,
`--sans`, `--serif`…), so a portal looks native in every theme. A new portal
extends `partner_portal/base.html`, fills `portal_title` and `portal_content`,
and builds its context with `portal_context(...)`, which also sets
`seo_noindex_reason`: the seo app then makes the page `noindex`, so the
template never writes a robots tag of its own. Chart geometry leaves Python as
plain strings, never as localized numbers — a bar `42,5%` tall on a Serbian page
is no bar at all.

**Showing stock for products you don't own.** Fire `PRODUCT_STOCK_SUMMARY`
(`value={}`, `product_ids=[...]`). The inventory app answers
`{str(product_id): {'available', 'low', 'out'}}` for the products whose stock it
tracks. An untracked product is left out — never reported as zero — and with
inventory off the value stays `{}`: show no stock column, not an empty one.

---

## 9. Hooks and events

Subscribe to **built-in events** from `core.hooks.MorpheusEvents` or define
your own. Custom events should be documented as constants in your plugin so
others can subscribe.

```python
from core.hooks import MorpheusEvents

def ready(self) -> None:
    self.register_hook(MorpheusEvents.ORDER_PLACED, self.on_order, priority=80)

def on_order(self, order, **kwargs):
    # Always accept **kwargs — the signature can grow.
    # Wrap the body in try/except to keep the chain alive on bad data.
    try:
        ...
    except Exception:
        import logging
        logging.getLogger("my_plugin").warning("hook failed", exc_info=True)
```

`hook_registry.fire(event, **kwargs)` ALSO writes a row to the `OutboxEvent`
table, which the Celery `process_outbox` task drains to NATS / webhooks.
That gives you exactly-once side-effect delivery for free.

See [LAW 4 in RULES.md](../RULES.md#law-4--plugins-communicate-via-hooks--outbox).

### Answering what a customer chose for a return (`RETURN_RESOLUTION`, v0.188.0)

The dashboard's return page and its "Mark received and close" form ask
`hook_registry.filter(MorpheusEvents.RETURN_RESOLUTION, None, return_request=rr)`. An app
that records the customer's choice answers with `{'outcome': 'refund' | 'store_credit' |
'exchange', 'exchange': [orders.exchange.ExchangeLine], 'fee': Money, 'fees': {outcome: Money},
'label': str}` (`fee` is the chosen outcome's, `fees` every outcome's, for when staff switch), or
leaves the value alone. returns_portal is the answerer today. With nothing answering, staff
see a plain refund or store credit form. Everything an event payload carries must be JSON
data or a model, never a dataclass: `fire` also builds the webhook payload from it, and a
value it cannot serialise drops the event for every endpoint (`return.refunded` passes its
unmade exchange lines as dicts).

### Sign-in plugins must respect the second-factor gate

`MorpheusEvents.AUTH_SECOND_FACTOR` (`'auth.second_factor'`) is a **filter**
fired *before* `login()`: in `core/auth/views.py:otp_verify` after the email-OTP
succeeds, and in `core/auth/adapters.py:AccountAdapter.pre_login` before allauth
signs anyone in (email and password, a code, a sign-up, a reset, a social
login). It lets a plugin interpose a second factor by returning an
`HttpResponse`; with no subscriber the value stays `None` and login proceeds on
the first factor. `staff_mfa` subscribes to it and redirects an enrolled
staffer to its TOTP challenge.

**A new way to sign in that goes through allauth is gated already.** One that
completes `login()` itself, outside allauth and `otp_verify` (a magic link, a
custom token exchange), must fire the same filter before `login()` and refuse
the sign-in if the call raises, or it silently bypasses MFA:

```python
from core.hooks import MorpheusEvents, hook_registry

resp = hook_registry.filter(
    MorpheusEvents.AUTH_SECOND_FACTOR,
    value=None, request=request, user=user, next=next_url, raise_errors=True,
)
if resp is not None:
    return resp   # the second factor's challenge, before login completes
```

Fire the hook rather than importing `staff_mfa`: no plugin→plugin import, and
the path keeps working when MFA is off. `staff_sso` also interposes from its
adapter's `pre_social_login`, which is defence in depth since v0.123.2. Keep
email-OTP available as the break-glass path. allauth runs `pre_login` before
its login stages, so turning on mandatory email verification, a required login
code, `allauth.mfa` or headless adds stages that resume a login without it:
re-check the gate then.

---

## 10. Background tasks (Celery)

```python
# tasks.py
from celery import shared_task

@shared_task(bind=True, time_limit=120, soft_time_limit=100)
def reprice_all_products(self):
    ...
```

Always set `time_limit` + `soft_time_limit` so a runaway task can't pin a
worker forever.

To schedule it periodically:

```python
# app.py
from celery.schedules import crontab

def ready(self) -> None:
    self.register_celery_beat(
        "discount_engine.reprice_hourly",
        {
            "task": "plugins.installed.discount_engine.tasks.reprice_all_products",
            "schedule": crontab(minute=15),
        },
    )
```

---

## 11. Configuration schema

Plugins can expose a JSON Schema; the merchant admin renders it as a form.

```python
def get_config_schema(self) -> dict:
    return {
        "type": "object",
        "properties": {
            "enable_dynamic_pricing": {
                "type": "boolean",
                "default": False,
                "title": "Enable dynamic pricing",
            },
            "max_discount_pct": {
                "type": "number", "minimum": 0, "maximum": 100, "default": 30,
            },
        },
    }
```

Read values:

```python
self.get_config_value("max_discount_pct", default=30)
```

`get_config()` is cached in-process; `set_config(key, value)` invalidates the cache of the process
that saved, and no other. A setting that must reach every web and Celery worker soon after a save (a
switch that closes the shop, when cards are charged) sets `config_fresh_s = 10.0` on the app class:
each process then reads the app's row again at most that many seconds after it last did. storefront
and payments do (10 s), and book_product (30 s). A test that compares the queries of two requests
calls `plugins.testing.hold_app_settings(self)` first, or a slow runner lets the window lapse
between them and the second request counts the re-read.

**What the schema means (v0.173.0).** One module reads every app's schema,
`plugins/config_schema.py`: the dashboard's form, its save, Linda's `settings.set` and
`settings.describe`, and `set_config` itself. It understands `type` (`string`, `boolean`,
`integer`, `number`, `array` with `items`, `object`), `enum`, `minimum`/`maximum`,
`minLength`/`maxLength`, `pattern` (v0.186.0: the whole value must match; give an `examples`
list and the refusal quotes its first entry), `format: password` and `x-agent-writable`, and
nothing else; a property of any other type is stored as given. The dashboard edits a list as comma-separated
text and saves it as a list.

* A value that does not fit its declared setting is refused by `settings.set` and logged as a
  warning by `set_config`, which still stores it in this release. Keep each `default` inside
  its own setting: `plugins/tests_config_schema.py` fails on one that is not.
* `format: password` marks a secret: masked, never pre-filled, kept on a blank submit,
  redacted from agents, and not settable by an agent.
* `"x-agent-writable": false` on a property keeps an agent's `settings.set` off it; on the
  whole schema it covers every property that does not set its own. Use it for a setting that
  decides where the store sends a credential, its model traffic or its data (a base URL, a
  push endpoint, a provider, a backup folder), who can sign in, or a limit on agents. When
  your config schema and your panel's both declare a key, either one can make it secret or
  the merchant's.
* A key your app reads but declares nowhere is judged by its name: `settings.set` refuses one
  that reads like a secret or ends in `_url`, `_endpoint` or `_host`. Declare every setting
  an agent should be able to change, with its type.

---

## 12. Multi-tenancy / channel scoping

Every business model that is per-merchant should carry a nullable FK to
`core.StoreChannel`. The platform provides:

* **In GraphQL resolvers:** `current_channel_id(info)` resolves the channel
  from the authenticated API key / agent.
* **In REST viewsets:** `request._morpheus_api_key.channel_id` is set by
  `MorpheusAPIKeyAuthentication` on every authed request.
* **For routing:** the `EnvironmentMiddleware` on the request lets you scope
  by `Environment` for dev/staging/prod.

A typical scoped queryset looks like:

```python
qs = MyModel.objects.filter(channel_id=current_channel_id(info))
```

When `channel_id` is `None`, the row applies to **all channels**.

---

## 13. Testing

### Unit / integration

```python
from django.test import TestCase

class DiscountEngineTests(TestCase):
    def test_propose_creates_pending_rule(self):
        ...
```

Run:

```bash
DATABASE_URL='sqlite:///:memory:' python manage.py test plugins.installed.discount_engine
```

Uploads go to an in-memory storage under tests, so nothing lands in `media/`. A test of
code that works with real files (it walks `MEDIA_ROOT`, or `/media/` serves the file)
overrides `STORAGES` with `FileSystemStorage` and a temp `MEDIA_ROOT`
(`seo/tests/test_optimize_images.py`).

### Permission boundary tests (mandatory)

For any authed resolver / viewset, test all three cases:

1. Anonymous → empty result or 401/403.
2. Authenticated without scope → `PERMISSION_DENIED`.
3. Authenticated with scope → sees data.

See `api/tests.py:RestPermissionTests` for the canonical pattern.

### Query-count regression

```python
with self.assertNumQueries(2):
    list(my_resolver(...))
```

---

## 14. Distribution as a community plugin

Two paths.

### Path A — drop-in via `MORPHEUS_EXTRA_APPS`

The merchant clones your plugin into `plugins/installed/<name>/` and adds
the path to:

```
MORPHEUS_EXTRA_APPS=plugins.installed.<name>
```

That's it — the plugin auto-enables on first boot.

### Path B — pip-installable

Publish your plugin as a Python package on PyPI:

```
my_morph_plugin/
├── pyproject.toml
└── my_morph_plugin/
    ├── __init__.py
    ├── apps.py
    ├── app.py
    └── ...
```

Merchants then:

```bash
pip install my-morph-plugin
```

…and add `my_morph_plugin` to `MORPHEUS_EXTRA_APPS`. The discovery
loop imports `<path>.app` regardless of where the package lives on disk.
Name the Morpheus releases it supports with `min_morpheus` / `max_morpheus`, so
a store on another release skips it and says why instead of breaking.

**Naming convention:** prefix package names with `morph-` so they're
discoverable on PyPI.

### Shipping updates to installed copies (the per-app channel)

An app installed on its own (Path A) can be updated **without** the merchant
redeploying the platform: the publisher lists it in the signed release manifest
and the merchant's Updates page offers it. See
[`UPDATING.md` → "Updating one app or theme"](UPDATING.md#updating-one-app-or-theme-v0440).
What you, the author, must produce per release:

- a `.tar.gz` with **one** top-level directory (`my_app/` or `my_app-1.4.0/`)
  containing the app tree — `app.py` at its root, and if it has models,
  `migrations/__init__.py` (the client refuses an archive without it, because
  Django would never see the migrations);
- its `sha256`, and a `min_core` if the release needs a platform version;
- an entry in the publisher's `components.json`, signed into the manifest with
  `manage.py morph_sign_manifest --components`.

The client verifies the manifest signature, then the checksum, then inspects
the archive before it touches the installed tree; the previous version is
restored on any failure. Apps that ship with core (`MORPHEUS_DEFAULT_APPS`)
are **not** updated this way — they are part of the platform release.

---

## 15. Cookbook

### Add a custom event

```python
# In your plugin's services.py
from core.hooks import hook_registry, MorpheusEvents

# Document it as a constant for subscribers:
class DiscountEvents:
    DISCOUNT_APPLIED = "discount.applied"

# Fire it from your transition:
hook_registry.fire(DiscountEvents.DISCOUNT_APPLIED, cart=cart, amount=amount)
```

### React to an event from another plugin

```python
def ready(self) -> None:
    self.register_hook("discount.applied", self.on_discount, priority=90)

def on_discount(self, cart, amount, **kwargs):
    ...
```

### Add a Strawberry mutation that requires admin scope

```python
@strawberry.mutation(description="Create a discount rule (admin scope required).")
def create_discount_rule(self, info, input: CreateRuleInput) -> RuleType:
    require_authenticated(info)
    if not has_scope(info, "admin:discounts"):
        raise PermissionDenied("admin:discounts scope required")
    ...
```

### Schedule a daily rollup

```python
def ready(self) -> None:
    from celery.schedules import crontab
    self.register_celery_beat(
        "my_plugin.daily_rollup",
        {
            "task": "plugins.installed.my_plugin.tasks.rollup",
            "schedule": crontab(hour=0, minute=15),
        },
    )
```

### Drop into the merchant dashboard

The dashboard auto-renders **every active plugin** in its **Apps** view.
For a custom dashboard page, return a `DashboardPage` from
`contribute_dashboard_pages()` (see [§5.1](#51-modularity-contract-sdk-base)) —
the registry routes it and its section lists it as a tab automatically, **and
it auto-hides when the plugin is disabled.** Prefer this over hand-mounting a
URL under `dashboard/`: a hard-coded link won't disappear on disable and fails
the litmus test. For a number worth glancing at, add a `DashboardCard` instead
of a page ([where entries land](#where-an-apps-dashboard-entries-land-v0810)).

```python
def contribute_dashboard_pages(self) -> list:
    return [DashboardPage(label='My tool', slug='tool',
                          view='plugins.installed.my_plugin.views.tool',
                          section='products')]
```

---

## See also

- [`THEME_DEVELOPMENT.md`](THEME_DEVELOPMENT.md) — **the Theme SDK**, the other
  half of this contract: the slots an app fills, with the canonical catalog.
- [`THEME_EXTENSIONS.md`](THEME_EXTENSIONS.md) — narrative on the slot pattern.
- [`CLAUDE.md` § Plugin contract](../CLAUDE.md) — the house rule this SDK codifies.
- [`plans/modular-os-2026-06.md`](plans/modular-os-2026-06.md) — the refactor
  finishing "disable an app → its surfaces vanish" (account slots, settings
  override, the violation audit).
- [`SKILLS.md`](../SKILLS.md) — named, repeatable procedures (the "how").
- [`RULES.md`](../RULES.md) — platform laws (the "what's non-negotiable").
- [`ARCHITECTURE.md`](../ARCHITECTURE.md) — the "why".
- [`plugins/contributions.py`](../plugins/contributions.py) — the contribution
  dataclasses (slots / sections / categories).
- [`plugins/base.py`](../plugins/base.py) — the source of truth for the base class.
- [`plugins/registry.py`](../plugins/registry.py) — discovery + activation engine
  (`_collect_contributions` / `_drop_contributions`).
