# Architecture — orientation

Read this *before* [CLAUDE.md](../CLAUDE.md). CLAUDE.md is the
disciplinary house rules; this file is the map.

## The two halves

```
morpheus/
├── core/                          # The kernel — small, fixed.
│   ├── hooks.py                   # Event bus. Every cross-plugin call.
│   ├── safety.py                  # Safety boundary — what AI may touch.
│   ├── self_improvement/          # The "immune system" (autonomic engine).
│   ├── agents/                    # LLM tool-use loop, provider abstraction.
│   ├── assistant/                 # Linda — the always-on operator.
│   ├── audit/                     # Append-only audit log (AI decisions).
│   ├── observability.py           # OpenTelemetry init + PII scrubber.
│   ├── errors/                    # Error log: capture, detailed capture switch,
│   │                              #   report for Claude Code, health checks.
│   ├── deploys.py                 # Safe deploys: backup before migrating, DeployEvent.
│   ├── i18n/                      # Translation kernel.
│   └── …
└── plugins/installed/             # 60+ plugins (live list: settings).
    ├── catalog/                   # Products, variants, categories.
    ├── orders/                    # Orders + cart.
    ├── checkout/                  # Stripe + payment gateways.
    ├── agent_mcp/                 # MCP/UCP/Trusted Agent gateway.
    ├── ai_assistant/              # Pulse insights + brand voice + embeddings.
    ├── inventory/                 # Stock + Redis fast-path.
    ├── webhooks_ui/               # Subscription + outbox + DLQ + replay.
    └── …
```

**Architectural compass:** *features ship as plugins, not core.* Core
holds only the foundations: auth, the hooks bus, the i18n kernel,
audit, request lifecycle, the agent runtime, the **safety boundary**
(`core/safety.py` — the single source of truth for what AI may touch,
read by self-improvement / CI / pre-commit) and the **self-improvement
loop** (`core/self_improvement/` — the autonomic "immune system" of a
vibecoded platform; cannot be a togglable plugin). Everything else —
reviews, loyalty, markets, notifications, metafields, media, CMS, the
agent gateway, the merchant-facing `workflows` automation plugin —
lives in `plugins/installed/<name>/`.

Direction (owner, 2026-11-28): Janus is to run self-improvement through its skills and the
store's tools, and Morpheus keeps the pages that show the results. The loop is not extended
until that move is designed (`docs/plans/core-refactor-debug-2026-11.md`).

Core also holds a few one-rule seams an app answers and every door obeys; one of them is
`core/sale_countries.py` (v0.205.0): an app says where a product may be sold
(`PRODUCT_SALE_COUNTRIES`; the book app, for public domain), and the cart, the order, a
draft's conversion, an order edit, the product page and the structured data ask it.

When in doubt, it's a plugin.

## The hook bus

`core/hooks.py` is how plugins communicate. **Never import one
plugin from another's models or views directly.**

```python
# In core (publisher):
hooks.fire('order.paid', order=order)

# In any plugin (subscriber, wired in apps.py:ready()):
self.register_hook('order.paid', self.on_order_paid, priority=5)
```

Hooks are synchronous within a single request — handlers run in the
process that fired them. For async fanout, the
[`webhooks_ui`](../plugins/installed/webhooks_ui/) plugin writes an
Outbox row in the same DB transaction and ships it via Celery with
HMAC-SHA256 signing + exponential backoff + DLQ.

### Core extension point: the second-factor auth gate

Sign-in stays passwordless email-OTP in core — that is **factor one**,
always. The one place auth opens for extension is the
`AUTH_SECOND_FACTOR` **filter**
([core/hooks.py](../core/hooks.py)), fired by
[`core/auth/views.py:otp_verify`](../core/auth/views.py) *after* the
email-OTP first factor succeeds but *before* `login()` establishes the
session. A subscriber returns an `HttpResponse` (a redirect to its own
challenge view) to interpose a second factor; with no subscriber the
value stays `None` and login proceeds exactly as before.

This single core change is what lets the **`staff_mfa`** plugin add a
TOTP second factor for staff sign-in. Core fires the same filter for
allauth's own sign-ins (email and password, a code, a sign-up, a reset,
a social login) from `core/auth/adapters.py:AccountAdapter.pre_login`,
which allauth calls before it logs anyone in; until v0.123.2 a password
sign-in skipped it. **`staff_sso`** (OIDC / SAML via allauth, off by
default) also interposes from its own adapter, which is now defence in
depth. MFA and SSO are plugins; disabling them reverts sign-in to the
first factor.

### Sign-in log

Every successful sign-in is written to the audit log as `auth.sign_in`
(who, when, IP address, browser and device) by
[`core/auth/sign_ins.py`](../core/auth/sign_ins.py), connected to Django's
`user_logged_in` signal in `CoreAuthConfig.ready()`. Every route (emailed
code, allauth password, staff two-factor, SSO) ends in `login()`, so none
can skip it. The dashboard's Contacts list shows each person's last
sign-in (`last_login`), and their page lists the ten most recent. The IP
comes from Cloudflare's `CF-Connecting-IP` first, the same rule the rate
limiter uses. The `core-sign-ins-prune` beat job deletes entries after 90
days, because an IP address is personal data.

## The agent layer

```
core/agents/                          ← runtime (LLM loop, providers) + run-state
                                        models (AgentRun/AgentStep/ApprovalRequest,
                                        ADR 0034 — the runtime owns its state);
                                        run_store.py saves a run's steps and its end,
                                        usage.py meters what it spent, per model
core/assistant/                       ← Linda (hard-coded merchant operator)
plugins/installed/agent_core/         ← runs dashboard/GraphQL, conversations,
                                        background-agent scheduler, custom agents
plugins/installed/agent_mcp/          ← MCP/UCP/Trusted-Agent gateway
plugins/installed/ai_assistant/       ← Pulse insights, embeddings, search
```

- **Linda** ([core/assistant/](../core/assistant/)) is hard-coded; her
  store tools live in `core/assistant/tools/` and in the apps that register
  them. Her engine is **Janus**, run as a subprocess per message
  ([janus_engine.py](../core/assistant/janus_engine.py)) that reaches the store's
  tools over MCP, where [gates.py](../core/assistant/gates.py) enforces scope,
  mode and the merchant's consent. The store's tools load on request through
  Janus's tool search, crossing the same edge, or, when the merchant picks it on
  the Janus page, go with every model call. Janus's own tools give her a plan, web search
  and recall of earlier sessions; the chat shows each step as it happens
  ([activity.py](../core/assistant/activity.py)). The image pins one reviewed
  Janus commit and checks it against Morpheus's contract at build time
  ([janus_contract.py](../core/assistant/janus_contract.py)), and CI runs that
  commit end to end against a stub model and the store's real MCP edge
  ([tests/conformance](../core/assistant/tests/conformance/)); a newer Janus
  arrives with the Morpheus release that moves the pin, proposed as a draft pull
  request by the `janus-bump` workflow after both ran against it
  ([bump_janus.py](../scripts/bump_janus.py)), and each turn records
  which Janus build answered it
  ([janus_runtime.py](../core/assistant/janus_runtime.py)). For jobs bigger than
  one message she spawns copies of the generic **Worker** through the agents
  kernel (`delegate.spawn_workers`) — not named specialist sub-agents.
- **The kernel** ([core/agents/](../core/agents/)) ships exactly **one**
  agent: `Worker`
  ([core/agents/builtin/worker.py](../core/agents/builtin/worker.py)).
  There are no specialist agent classes — specialization is a *Skill
  bundle + caller scopes*, never a new `MorpheusAgent` subclass (a
  pre-commit hook enforces this). Provider abstraction lives in
  [core/agents/llm.py](../core/agents/llm.py): OpenAI / Anthropic /
  Ollama / Mock concretes (OpenAI-compatible base-URLs cover
  Gemini / OpenRouter).
- **Every LLM tool call** that affects a customer should record one
  `agents.decision` row via
  [`core.audit.services.record_ai_decision`](../core/audit/services.py) —
  EU AI Act art. 12 + 13 expect the trail. See
  [`docs/COMPLIANCE.md`](COMPLIANCE.md).
- **External AI clients** reach Morpheus through the MCP cluster:
  `/mcp/{storefront,cart,checkout,admin}/v1/`. See
  [`docs/AGENT_PROTOCOLS.md`](AGENT_PROTOCOLS.md).

## Plugin contract

Every plugin in `plugins/installed/<name>/` has:

```
<name>/
├── apps.py            # AppConfig (+ ready() for signal/hook wiring)
├── app.py          # Plugin manifest (name, label, version, requires)
├── models.py          # Optional. Database models.
├── migrations/        # Required if models.py exists.
└── tests/             # Mandatory permission boundary tests
```

Registered in `morph/settings.py:MORPHEUS_DEFAULT_APPS`. The
[`plugin-skeleton`](../.claude/skills/plugin-skeleton/SKILL.md) skill
scaffolds the whole thing.

**Plugin crashes are isolated** — a broken `ready()` is logged and
that plugin is excluded; siblings keep loading.

**Switching an app on or off reaches every process** (v0.172.0). Each web and
Celery worker keeps the apps that are on in memory. Every surface that offers a
switch calls `plugins/services.py:set_enabled`, which stores it and bumps a cache
token; each worker's `AppRegistry.reconcile()` (from `PluginMiddleware` before a
request is resolved, and Celery's `task_prerun`) re-reads the stored switches
when the token moved and applies them in dependency order, one switch at a time
per process. A schedule an app adds to beat, and the GraphQL schema, still change
at the next restart.

**An app that cannot run is not started** (v0.179.0). The registry skips an app
outside its manifest's `min_morpheus` / `max_morpheus`, or one whose `requires`
is missing or not running, and keeps why in `app_registry.skipped` for the Apps
page and `plugins.list`; protected and system apps always start. After every
migrate, `plugins/compat.py:run_upgrades` runs each app's `on_upgrade(previous)`
once per version move (a compare-and-swap on `PluginConfig.installed_version`).

**An app's settings schema has one reader** (v0.173.0), `plugins/config_schema.py`:
how typed-in text becomes the declared type, what fits, which settings are secret and
which an agent may change (`x-agent-writable`). The dashboard's settings forms and save,
`Plugin.set_config`, Linda's `settings.set` / `settings.describe` / `settings.list` and the
MCP edge's argument check all go through it. Since v0.185.0 it reads the active theme's
schema too: the Theme card under Settings → Storefront (`storefront/theme_settings.py`)
and Linda's `theme.describe` / `theme.set` use the same form, save and description, and
`MorpheusTheme.set_config` stores the value, which every worker re-reads within 10 s.

**Plugin topology (non-obvious):**

- Three hubs almost everything depends on: **`catalog`**, **`orders`**,
  **`customers`**. Editing their models ripples across dozens of plugins.
- Four plugins are **protected** and cannot be disabled (disabling them
  soft-bricks the dashboard): `admin_dashboard`, `agent_core`, `rbac`,
  `customers` — enforced by `PROTECTED_PLUGINS` in
  [`core/safety.py`](../core/safety.py).
- Dependencies are declared per plugin in `app.py` (`requires`); the
  loader resolves order. No plugin declares `blocks` today.

## Request lifecycle

```
Cloudflare (Web Bot Auth)
   ↓ X-Verified-Agent-* headers
Plesk vhost → Coolify Traefik → web container
   ↓
Django middleware stack:
   - RestoreGateMiddleware (first, before anything reads the database): every
     page answers 503 "restoring" while a backup is being restored (core/restore.py)
   - PluginMiddleware (follows the stored app switches: one cache read while
     nothing changed, plugins/registry.py:reconcile)
   - request_id (uuid attached to every log line)
   - sentry / observability spans
   - market resolution (per-country pricing/currency; prices in a market
     come from markets/pricing.py:market_price, converted by core/pricing.py)
   - TrustedAgentMiddleware (attaches request.trusted_agent)
   - auth / session
   - LocaleMiddleware → LocalizedLinksMiddleware (on a /sr/ page, internal
     links that are pages — relative or absolute to this host — get the /sr/
     prefix; the seo graph's BreadcrumbList uses the same core/i18n_links.py)
   ↓
Routing:
   - /                   → storefront
   - /dashboard/         → admin
   - /graphql/           → GraphQL API
   - /mcp/<cluster>/v1/  → MCP JSON-RPC
   - /.well-known/*      → discovery manifests
   - /webhooks/<topic>/  → inbound webhooks
```

## The storefront `<head>`

The head is data, not markup (ADR 0036). A theme calls one core tag; core seeds
a document with the shell's fallback copy, fires a filter, and renders whatever
the subscribers left behind:

```
theme:  {% storefront_head title=… description=… %}
          ↓  core/head.py — HeadDocument, keyed entries (a second write REPLACES)
        hook: STOREFRONT_HEAD (filter)
          ↓  seo app: resolve the page → SeoPage
             title (brand from settings) · description · canonical + query-param
             policy · robots (+ the reason) · Open Graph / Twitter · hreflang
             (language × market) · pagination · verification metas · discovery
             links · ONE JSON-LD @graph
               ↓  hook: SEO_JSONLD_GRAPH — owners enrich the node they own
                  (reviews → aggregateRating, videos → VideoObject,
                   returns → MerchantReturnPolicy, book_product → Book)
          ↓
        doc.render()   ·   doc.as_dict()  ← the same document, for headless
```

Apps that own a URL shape answer `SEO_RESOLVE_PAGE` rather than being imported,
which is why the SEO app depends on `catalog` and nothing else. The page
vocabulary they answer with — `SeoPage` and its kind constants — lives in
[`core/seo_page.py`](../core/seo_page.py), so an app can describe its own pages
without importing seo (core knows the shape; the app knows the rules). Machine
endpoints (`robots.txt`, `sitemap*.xml`, `llms.txt`, `/.well-known/*`) register
with `surface='chrome'` so they are never language-prefixed.

**Where per-entity SEO lives.** One row per object in `SeoMeta`, one editor for
every entity type (ADR 0037). The panel reaches the product, category,
collection and CMS-page forms through `*_FORM_CARDS` contributions, so
`admin_dashboard` and `cms` know nothing about SEO and the editor disappears
with the app. `catalog`'s native SEO columns are read as a fallback for one
release; a value the merchant typed beats one `autofill_meta_for` guessed.

**Which URLs of a listing are real pages** (ADR 0038). A category is not one
URL — it is the category times every sort, filter, page and campaign tag, and a
crawler can fetch all of them. `seo/rules/` decides, from one `IndexRule` row per
query parameter, and the same decision feeds the canonical, the robots
directive, robots.txt and the dashboard's URL preview. Four policies, because
they are the four different things a merchant can mean: `consolidate` (drop from
the canonical, stay indexable), `noindex` (**self**-canonical — a page must never
say "don't index me" while naming another URL as canonical), `allowlist` (named
values become real landing pages, the rest are held back) and `block` (the only
one that saves crawl budget, since the fetch never happens). `page` is reserved
and takes no rule: page 2 is self-canonical and titled for itself, `?page=1`
301s to the clean URL, and a number past the end is a 404. robots.txt is a
document too — [`core/robots.py`](../core/robots.py) — so `storefront`
contributes `/cart/`, `/checkout/` and `/auth/` through `SEO_ROBOTS_RULES`
instead of seo hardcoding another app's routes.

## The dashboard's navigation

One taxonomy, owned by the shell
([`admin_dashboard/navigation.py`](../plugins/installed/admin_dashboard/navigation.py),
v0.81.0, [plan](plans/dashboard-hubs-2026-10.md)), read by everything that
tells a merchant where they are:

```
sidebar      = SECTIONS (Home · Linda · Orders · Products · Customers · Marketing ·
               Channels · Content · Analytics · SEO · Vendors) + Settings
tab strip    = the current section's pages: CORE_TABS + DashboardPage(nav='main'),
               folded by `group` into one tab with sub-tabs
landing page = + DashboardCard(section=…) widgets, drawn alike (admin_dashboard/cards.py)
settings     = SETTINGS_CATEGORIES; DashboardPage(nav='settings') + CORE_TOOLS are
               tool cards on a category, SettingsPanel(category=…) its forms
```

`navigation.build(request)` runs once per dashboard request (the
`dashboard_nav` context processor — never for the storefront): it resolves the
path to its tab or tool by the longest matching URL, falling back to an app's
`register_urls` mount for detail routes, and writes the result onto
`#main-content` as `data-nav-*` so the persistent sidebar re-syncs after an
htmx swap. The breadcrumb, the Cmd+K palette and the Apps catalogue use the
same resolver; an entry naming an unknown section is a `manage.py check`
warning. The shell links no app page itself — every app entry is a
contribution, so it leaves with the app.

## Key reference files when working in this repo

| File | Why you'd open it |
|---|---|
| [`core/hooks.py`](../core/hooks.py) | Event bus internals |
| [`core/agents/__init__.py`](../core/agents/__init__.py) | Agent runtime entry |
| [`core/assistant/runtime.py`](../core/assistant/runtime.py) | Linda's main loop |
| [`core/audit/services.py`](../core/audit/services.py) | `record()` + `record_ai_decision()` |
| [`morph/settings.py`](../morph/settings.py) | Plugin registry, middleware order |
| [`plugins/installed/agent_mcp/views.py`](../plugins/installed/agent_mcp/views.py) | MCP JSON-RPC dispatcher |
| [`plugins/installed/inventory/services.py`](../plugins/installed/inventory/services.py) | Stock reservation contract |

## See also

- [PLUGIN_DEVELOPMENT.md](PLUGIN_DEVELOPMENT.md) — the full plugin
  development guide. Read this when writing a real plugin.
- [SKILLS.md](SKILLS.md) — catalog of automation skills.
- [COMPLIANCE.md](COMPLIANCE.md) — EU AI Act + GDPR mapping.
- [AGENT_PROTOCOLS.md](AGENT_PROTOCOLS.md) — MCP / UCP / Trusted
  Agent integration guide.
- [`CLAUDE.md`](../CLAUDE.md) — house rules.
