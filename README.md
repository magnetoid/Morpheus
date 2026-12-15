<div align="center">

# Morpheus OS

### Launch a store you own. Let an AI run the back office. Keep every sale.

*Morpheus is a complete commerce platform you install on your own server. It has catalog, checkout, payments, shipping, tax, returns, email, SEO, ad channels and an AI operator called Linda, all in one codebase. Six live stores run on it. No share of your revenue, no app tax, no lock-in.*

[![Status: beta](https://img.shields.io/badge/status-beta-f59e0b.svg)](docs/RELEASE_NOTES.md)
[![License: BUSL-1.1](https://img.shields.io/badge/License-BUSL--1.1-blue.svg)](#license)
[![Live stores](https://img.shields.io/badge/live-6%20stores%2C%20one%20codebase-ff5722.svg)](#six-live-stores-one-codebase)
[![Apps](https://img.shields.io/badge/apps-98%20built%20in-2563eb.svg)](#every-app-in-the-box)
[![Revenue share](https://img.shields.io/badge/revenue%20share-0%25-16a34a.svg)](#what-it-costs)

**[Install it](#install-it) · [See a live store](https://dotbooks.store) · [Have it set up for you](#have-it-set-up-for-you) · [How it compares](#how-it-compares) · [Questions](#questions-founders-ask)**

</div>

---

## Why founders pick Morpheus

**You keep your margin.** Morpheus takes no percentage of your sales and charges no per-seat price: you pay one licence per store. Other platforms bill monthly, one app at a time, for things like reviews, loyalty points, gift cards, memberships, affiliates, cart-recovery and after-order email, newsletter campaigns, returns and exchanges, and feeds for nine ad channels. Here they are already among the 98 apps you switch on and off.

**You get an operator, not a chatbot.** Linda reads your catalog, orders and customers and does the work: refunds, stock counts, parcels and carrier labels, product copy, translations, newsletters, reports, and a brief every morning. Anything that would change your store waits for your "yes", in your own words, and that yes covers only that one change. A kill switch and a daily spend cap cover every AI call the store makes, and the chat shows what each answer cost.

**Shoppers find you where they now start.** Search engines and AI assistants get what they need to read your store and send buyers to it:

- structured data built from your real prices, stock, shipping and returns;
- sitemaps and `llms.txt`;
- a ChatGPT Shopping feed;
- MCP servers, an Agentic Commerce Protocol checkout and a UCP manifest.

Your Search Console figures, broken links and quick wins show up in the dashboard. The sale happens on your storefront, and the customer stays yours.

**You own all of it.** Your server, your Postgres database, your code. Every version becomes Apache 2.0 four years after it ships.

**Updates come to you safely.** Once a day, your store asks morpheus.direct whether a new version is out. It checks the answer against a signed key before it believes it. The only thing it sends is `User-Agent: morpheus-updater/<version>`: no store name, domain or id. Set `MORPHEUS_UPDATE_MANIFEST_URL=off` to switch it off ([`docs/UPDATING.md`](docs/UPDATING.md)). Every update backs your database up before it migrates.

**You are EU-ready on day one:**

- Every sale shows the lowest price of the last 30 days (Omnibus).
- Every product shows its manufacturer and safety details (GPSR).
- A "Withdraw from contract here" button you switch on, with a timestamped acknowledgement (the Consumer Rights Directive, in force since June 2026).
- A check for the environmental claims the 2024 directive bans.
- A mark on text an AI wrote (AI Act, Article 50).
- A cookie banner that every tag and every server-side send obeys.
- WCAG audits on every deploy.
- Checkout pages that run only the scripts they list (PCI DSS 4.0).

---

## Six live stores, one codebase

Every release goes out to all six. Five share one server, and Dawnchild runs on its own. Each store has its own database, theme and set of apps. Nothing is forked.

| Store | What it sells | What it proves |
|---|---|---|
| **[dotbooks.store](https://dotbooks.store)** | An independent bookshop: print, digital and audio | A deep vertical: print-on-demand through Bookvault, audiobooks, a buyer's library of downloads, and filters by genre, topic, author, format and length |
| **[supernatural-shop.com](https://supernatural-shop.com)** | A longevity pantry: supplements and pantry foods, with guides that cite their sources | A general catalog with editorial content and dropshipping suppliers |
| **[montenegro-experience.me](https://montenegro-experience.me)** | Tours, stays and hidden gems from local hosts | A travel marketplace: bookable experiences, hotels, events and an enquiry inbox, in English and Serbian |
| **[croatia-experience.me](https://croatia-experience.me)** | Experiences, hotels, places and events across Croatia | The same marketplace for a second country, in English and Croatian, with hotel stars from the Ministry of Tourism register |
| **[beta.irvingsurvival.com](https://beta.irvingsurvival.com)** | Survival and preparedness gear and guides, worldwide | A third catalog store with its own theme, a supply calculator and a readiness check |
| **[beta.dawnchildbooks.com](https://beta.dawnchildbooks.com)** | Illustrated books for children and the whole family, back in print | A publisher's storefront with its own theme, giving books away free in print, PDF and audio |

A seventh store starts the way these did: install Morpheus, then describe the shop in one sentence.

---

## A normal day with Linda

```
› mark order #1042 refunded
  ⚠ refund $84.00 to Ada Whitfield — this needs your confirmation
› yes
  ✓ refunded · gift-card balance re-credited · customer emailed · audit row written

› which hardcovers are nearly out of stock?
  4 titles under 3 units — The Huguenots (1), Dune (2), …

› draft the December newsletter from last month's best sellers
  ✎ saved as a draft campaign — review it before it goes out
```

The refund waited because it changes the store. Linda records your approval against that exact refund, and only your own next message can use it. A product description or a customer note can't talk Linda into a refund: the attempt gets a refusal and an audit row. Staff see only the tools their role allows, and an outside agent's "yes" never counts as yours.

You can use Linda in four places:

- the dashboard chat, which shows each step she takes;
- a command bar on every page;
- on a schedule you set (automations);
- from outside agents, over MCP and GraphQL.

You pick the model for each message from twelve providers (OpenAI, Anthropic, Gemini, DeepSeek, Qwen Cloud, a local Ollama and more), with your own API key.

---

## Install it

### 1. Try it on your laptop (about 15 minutes)

You need **Python 3.12** and **Redis**. To install Redis, run `brew install redis && brew services start redis` on a Mac, or `sudo apt install redis-server` on Ubuntu.

```bash
git clone https://github.com/magnetoid/Morpheus.git
cd Morpheus
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.lock.txt
printf 'DEBUG=True\nDATABASE_URL=sqlite:///db.sqlite3\nMORPHEUS_EXTRA_APPS=plugins.installed.demo_data\n' > .env
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

The first `migrate` builds every app's tables and takes a few minutes. Then open **http://127.0.0.1:8000/dashboard/** and sign in with the email and password you just chose. Fill the store one of two ways:

- **See a full store right away:** `python manage.py morph_seed_demo` loads a sample bookshop with 50 books, genres, collections and customers in under a minute.
- **Start your own:** add an AI key under **Settings → AI**, open **/dashboard/apps/store_bootstrap/start/** and describe your shop in one sentence. You get a brand voice, categories and ten to twelve starter products to edit.

The shop itself is at **http://127.0.0.1:8000/**.

### 2. Go live on your own server

The live stores run on [Coolify](https://coolify.io). Use a VPS with 2 GB of RAM (4 GB recommended):

1. Add the repository as a Docker Compose resource.
2. Paste in the environment variables.
3. Point your domain at the `web` service and deploy.

`docker-compose.yml` brings up the web app, a worker, the scheduler, Postgres and Redis. Step by step: [`docs/deploy-coolify.md`](docs/deploy-coolify.md).

Each later update backs the database up before it migrates. A release is refused before it ships if its migrations would stop the previous version running. A superuser can restore any backup from the dashboard.

### 3. Take real orders

Installing, evaluating and building on Morpheus is free. Before you sell, write for your per-store licence: [marko@morpheus.direct](mailto:marko@morpheus.direct). [What it costs](#what-it-costs) explains the terms.

### Have it set up for you

Rather not run it yourself? Your store can be set up, themed, moved over from Shopify or WooCommerce and run with Linda for you. Write to **[marko@morpheus.direct](mailto:marko@morpheus.direct)** with what you sell, where you sell it today and what you want to change.

---

## How it compares

| | Morpheus | Shopify | WooCommerce | Medusa · Saleor |
|---|---|---|---|---|
| **What the platform takes** | A licence per store; no share of sales, no seats | A monthly plan, a fee per sale unless you use Shopify Payments, and paid apps | Free plugin; hosting and paid extensions | Free and open source; you build what is missing |
| **Who owns the store** | You: your server, database and code | Shopify | You | You |
| **AI that does the back-office work** | Built in, with approvals, spend caps and an audit trail | Sidekick, inside Shopify | Plugins | Bring your own (read-only MCP) |
| **Ready for AI shoppers** | MCP servers, an ACP checkout (off until you switch it on), a UCP manifest, verified agents | Ahead: UCP on by default, catalog, cart and checkout for agents | Plugins | ACP apps and tutorials |
| **Built in, not bought** | 98 apps: loyalty, reviews, memberships, affiliates, a marketplace, returns, nine ad channels, four dropshipping suppliers | Many through apps, often paid | Many through extensions, often paid | Modules and recipes you assemble |
| **EU rules (Omnibus, GPSR, AI Act, consent, withdrawal)** | Built in | Partly, plus apps | Plugins | Not built in |
| **Parcels, labels, delayed card capture, payment links, returns** | Yes | Yes | Mostly, some through plugins | Mostly |
| **Editing a paid order, checkout in the shopper's currency** | **Not yet**, in the plan below | Yes | Through plugins | Mostly |

Morpheus is ahead on store ownership, the AI operator and EU compliance. Its order engine caught up during November:

- tax in v0.149.0;
- promotions in v0.150.0;
- stock in v0.152.0;
- parcels and labels in v0.154.0;
- delayed card capture in v0.155.0;
- payment links in v0.171.0;
- customer returns and exchanges in v0.188.0;
- editing an unpaid order in v0.201.0.

What is left is written down with evidence in [`docs/plans/platform-gap-analysis-2026-11.md`](docs/plans/platform-gap-analysis-2026-11.md), with the release that closes each part.

---

## What it costs

- **Free** to install, read, evaluate, develop on and test, under the [Business Source License 1.1](LICENSE).
- **A licence per store** once it takes real orders. No revenue share, no seat count, no app fees for the 98 apps.
- **Your own running costs:** a server (five of the live stores share one), your AI provider's usage under a daily cap you set, and your payment provider's fees.
- **No dead end.** Each version becomes Apache 2.0 four years after it is published. Versions up to v0.76.0 are already Apache 2.0.

---

## Questions founders ask

**Do I need a developer?**
Not to try it: the commands above are the whole install. Running it in production means running a server. Coolify turns that into a few screens, or you can [have it set up for you](#have-it-set-up-for-you).

**Can I move from Shopify or WooCommerce?**
Yes, for your products:

- Shopify products come across from the dashboard with an admin API token.
- WooCommerce products come across from the server's command line.
- A CSV import covers anything else.

Running an import twice does not duplicate anything. Customers and orders do not come across yet.

**What stops the AI doing something stupid?**
Every tool declares what it may touch, and a caller sees only what it may call. Anything that changes your store waits for your own reply, and that reply covers only that one change, once. You set the kill switch, the daily run and spend caps, and the per-action limits on price changes and refunds. Every call and every refusal is logged.

**Which payments work?**
Stripe (cards, Apple Pay, Google Pay and Link), PayPal, cash on delivery and bank transfer. A method is offered only once its credentials are in. You choose when a card is charged: at checkout, when the first or last parcel ships, or by hand. A placed order can be paid later from a link. The live stores currently sell with cash on delivery. The Stripe card flow has not yet been tested against a live Stripe account.

**Is it stable enough to run a business on?**
It is a 0.x beta that six stores run on daily. There have been 428 releases in 164 days, and 8,244 tests run before each one. Every deploy backs up the database before migrating, and a guard can put a store that a release leaves down back on the release before it.

**What happens if you disappear?**
The code is public and yours to run, your data sits in your own Postgres, and every version turns Apache 2.0 four years after release.

**Is it open source?**
No. It is source-available: free to read and build on, with a licence needed to sell through it. That licence pays for the work.

---

## What isn't finished yet

You would find these on day two, so here they are now:

- **Orders:**
  - An order can be edited only until it is paid.
  - No theme shows a parcel's tracking on the customer's order page yet; the shipping email carries it.
- **Money:**
  - Checkout charges in the store's currency. Markets work out each market's prices and exchange rates, but shoppers do not see them yet.
  - B2B has company price lists, quotes a customer accepts as an order, payment terms with a credit limit, and quick reorder from a list of SKUs. Each is off until you switch it on (the reorder page always works). It has no VAT ID check and no reminders for overdue orders.
- **Travel bookings:** the travel marketplace takes enquiries, not payment for a booking.
- **Apps that do less than their names suggest** (each one says so in its own guide):
  - `rails`, `media_3d`, `ai_stylist`, `discovery_quiz` and `drops` show nothing to shoppers yet.
  - `lookbook` has no editor.
  - `zendrop` leaves placing orders to staff.
  - A subscription box is modelled but cannot be started from the storefront.
- **Roles and permissions:**
  - They guard 311 staff views, but only record what they would deny until a store switches them to enforce.
  - Granting a role still needs database access.

The order these get done in is in [`docs/plans/platform-gap-analysis-2026-11.md`](docs/plans/platform-gap-analysis-2026-11.md), and each release is in [`docs/RELEASE_NOTES.md`](docs/RELEASE_NOTES.md).

---

## For your technical co-founder

### How it is built

The kernel in `core/` is a small set of extension points:

- auth, an event bus and settings;
- the request lifecycle, i18n and observability;
- the agent runtime and its one gate chain;
- the AI safety boundary (`core/safety.py`).

Everything else is an app under `plugins/installed/<name>/`. An app reaches the rest of the store only by contributing a storefront block, a dashboard page, a settings panel or a hook subscriber.

Two rules hold for every app, and CI tests both:

- **Delete its folder** and the feature is gone, with no dangling route, template or import anywhere.
- **Switch it off** in the dashboard and every surface it added disappears with it.

CI keeps the architecture honest:

- `core/` imports no app at all, and a ratchet in CI keeps that number at zero.
- A second ratchet stops apps importing each other except through declared dependencies.
- A third fails any staff action that writes without naming Linda's tool for it.

The storefront reads GraphQL, never the ORM, so a headless front end gets the same data ([`docs/HEADLESS.md`](docs/HEADLESS.md)). Apps are written against three SDK doors: `morpheus.app`, `morpheus.core` and `morpheus.theme`. Linda runs on Janus. Janus is pinned to a reviewed commit and tested end to end in CI against the store's real MCP edge before each release.

**Stack:** Django 6.1 on Python 3.12, PostgreSQL 16, Redis, Celery with beat, Strawberry GraphQL and DRF, djmoney, allauth, a Tailwind dashboard built ahead of time, and Janus as the agent engine. It is built to run in containers: `Dockerfile`, `docker-compose.yml` and Kubernetes manifests in `k8s/`.

### By the numbers

These were measured at **v0.203.4 (1 December 2026)** by `scripts/measure_readme.py`, which boots the app with every opt-in app on and reads the registries. Re-run the script rather than editing a figure by hand. Each row names its source of truth, and that source wins.

| Metric | Value | Source of truth |
|---|---|---|
| Apps in the tree | **98** (92 on by default + 6 opt-in: the travel booking vertical, four dropshipping apps and demo data) | `plugins/installed/` · `MORPHEUS_DEFAULT_APPS` in `morph/settings.py` |
| Typed events on the hooks bus | **146**, with **392** subscriptions | `MorpheusEvents` in `core/hooks.py` |
| Agent tools | **260**, 95 of them marked as needing a human's approval (Linda asks before every write) | `core/agents/registry.py` at boot |
| MCP token scopes | **43** | `plugins/installed/agent_mcp/scopes.py` |
| RBAC capabilities | **32**, gating **311** views | `plugins/installed/rbac/models.py` · `@require_capability` |
| GraphQL surface | **36** queries · **50** mutations · **101** types | `api/schema.py` |
| URL routes | **709**, of which **318** are on the dashboard | a walk of the URL resolver |
| Dashboard pages · settings panels · storefront blocks | **127** · **58** · **87** across 21 theme slots | the app registry at boot |
| Scheduled jobs · management commands | **68** · **67** | `CELERY_BEAT_SCHEDULE` · `manage.py help` |
| Payment gateways | **5**: Stripe, PayPal, cash on delivery, bank transfer, a staff-only test gateway | `payments.gateway_registry` |
| Production releases since v0.1.0 (2026-06-20) | **428 in 164 days** | `docs/RELEASE_NOTES.md` |
| Tests | **8,244** test functions | `def test_` in the tree |
| Python | **~413k lines** in `core/`, `plugins/`, `themes/`, `api/`, `morph/`, `morpheus/`, `scripts/` (~135k of it tests) | the tree |
| Templates, CSS and JS | **952** templates · **~97k** lines | the tree |
| Migrations | **324** | `*/migrations/` |
| Architecture decision records | **39** | `.torsor/architecture/decisions/` |
| `core/` imports from apps | **0, enforced** | `scripts/check_core_boundary.py` |
| Live stores on one codebase | **6** | [above](#six-live-stores-one-codebase) |

### Every app in the box

Each app below is described by the one-line summary in its own guide (`help.md`), the same sentence the dashboard shows. The always-current list is **Settings → Apps** in the dashboard, and each app's full guide is under **Help**.

<details>
<summary><strong>Commerce core</strong>: 8 apps</summary>

| App | What it does |
|---|---|
| `catalog` | Holds every product, its photos, variants, categories, collections and tags, and sets how product photos look store-wide. |
| `orders` | Runs the cart, checkout, and the whole life of an order, including payment, fulfillment, cancellation, and refunds. |
| `customers` | Holds your customers' accounts and addresses, and automatically groups them by how recently, how often, and how much they buy. |
| `inventory` | Counts stock per warehouse, holds it for orders, moves it between warehouses and forecasts stockouts. |
| `payments` | Takes payment by Stripe, PayPal or cash on delivery, refunds through the gateway that charged, and scores every new order for fraud. |
| `shipping` | Sets shipping zones and costs, including live carrier rates and carrier labels, and adds the right cost to every order. |
| `tax` | Calculates sales tax and VAT from the regions, rates and categories you set, applied automatically to every order. |
| `draft_orders` | Lets staff build a custom quote with its own prices, email the customer a link to pay it, or turn it into a real order by hand. |

</details>

<details>
<summary><strong>Pricing, promotions & tenders</strong>: 7 apps</summary>

| App | What it does |
|---|---|
| `promotions` | Runs automatic discounts, free shipping and free gifts that apply at checkout without a code, from rules you set. |
| `marketing` | Create discount codes shoppers enter at checkout, each with its own limits on when, where and how much it saves. |
| `gift_cards` | Issue, sell, and track gift cards that shoppers redeem for store credit at checkout. |
| `loyalty_points` | Shoppers earn points on paid orders and can spend them for a discount at checkout, at a rate you set. |
| `subscriptions` | Lets customers join a free or paid membership plan and bills them automatically, with reminders when a payment fails. |
| `markets` | Defines markets by country, currency and locale and converts your prices into each market's currency at an exchange rate. |
| `b2b` | Gives companies their own prices and lets signed-in customers reorder many products at once from a pasted list. |

</details>

<details>
<summary><strong>Merchandising & personalisation</strong>: 7 apps</summary>

| App | What it does |
|---|---|
| `dynamics` | Shows personalised product picks around the storefront and can learn, propose and apply merchandising changes on its own. |
| `rails` | Meant to show product rails based on what shoppers buy and browse together; none of them show anything yet. |
| `personalisation` | Quietly reorders product grids and search results so each shopper sees what they are likeliest to buy nearer the top. |
| `discovery_quiz` | Stores the shape of a quiz, but nothing in the store today shows one to a shopper. |
| `lookbook` | Gives a hand-built set of products its own public page, once that set already exists in the database. |
| `drops` | Stores the shape of a scheduled product drop and a waitlist, but nothing in the store runs one today. |
| `metafields` | Adds custom fields — your own, or an app's — to products, customers, orders and more, beyond the store's built-in fields. |

</details>

<details>
<summary><strong>Storefront & content</strong>: 16 apps</summary>

| App | What it does |
|---|---|
| `storefront` | Runs your public storefront: home, browsing, search, cart, checkout, order confirmation and customer accounts. |
| `cms` | Builds storefront pages, menus, reusable content blocks and forms that save every submission. |
| `richtext` | The text editor you type into when writing a product description, a category description or a content page. |
| `media` | Gives you one searchable library for every image, video, document and digital file your store has. |
| `product_gallery` | Builds the photo slider and extra views strip on a product's page from its uploaded photos. |
| `product_stories` | Adds a row of short panels to a product page making the case for why a shopper should buy it. |
| `product_videos` | Shows one or more videos on a product's page, added by pasting a link on the product's edit page. |
| `media_3d` | Meant to show a 3D or augmented-reality preview, or a shoppable video, on a product's page; neither does anything yet. |
| `bookstore_3d` | Adds a 3D, first-person storefront page where shoppers browse real products on virtual shelves. |
| `immersive_pdp` | Adds a sticky add-to-cart bar that follows shoppers down a product page. |
| `flipbook` | Adds a 3D page-flipping preview of a digital product's PDF to its product page. |
| `webstories` | Builds a short, tappable visual story for each product automatically and links to it from its page. |
| `live_commerce` | Schedule live shopping events with an embedded video stream and a set of pinned products shoppers can buy. |
| `pwa` | Makes your storefront installable like an app and shows a branded page when a shopper is offline. |
| `motion` | Adds a page fade, a loading shimmer and a button-press effect across your storefront automatically. |
| `advanced_ecommerce` | Adds a recently-viewed rail, featured-collection rails and a low-stock badge to the storefront. |

</details>

<details>
<summary><strong>CRM, retention & growth</strong>: 8 apps</summary>

| App | What it does |
|---|---|
| `crm` | Tracks leads and deals, brings email and live chat into one inbox, and creates follow-up tasks for your team. |
| `reviews` | Lets shoppers review products, shows the rating and recent orders under the price, and lets you approve or hide reviews. |
| `wishlist` | Lets a shopper save products to a wishlist on the storefront and share it as a read-only link. |
| `cart_abandonment` | Spots carts shoppers left behind and sends up to three reminder emails to bring them back, only to shoppers who allow marketing email. |
| `post_purchase` | Emails a delivery check, a review request and an NPS survey after each order, and suggests one product on the order confirmation page. |
| `newsletter` | Captures email signups with popups, and writes, schedules and sends campaigns and win-back emails to confirmed subscribers. |
| `affiliates` | Runs an affiliate program — people apply, get a tracked link, and earn a commission on the sales they bring in. |
| `returns_portal` | Lets customers return, exchange or withdraw from an order online, and states your return window to search engines. |

</details>

<details>
<summary><strong>Sales channels & marketplaces</strong>: 11 apps</summary>

| App | What it does |
|---|---|
| `channels` | One page showing connection, feed and pixel status for every sales channel, and the ad spend Analytics compares with revenue. |
| `google_shopping` | Publishes a Google Merchant Center product feed and runs Shopping ads, remarketing and Content API sync. |
| `meta_commerce` | Publishes a Meta catalog feed, runs the Pixel and Conversions API, manages Meta Ads and syncs retargeting audiences. |
| `tiktok_commerce` | Publishes a TikTok catalog feed, runs the TikTok Pixel and Events API, and manages TikTok Ads campaigns. |
| `pinterest_commerce` | Publishes a Pinterest catalog feed, runs the Pinterest Tag and Conversions API, and manages Pinterest Ads. |
| `microsoft_commerce` | Publishes a Bing Merchant Center feed, the UET conversion tag, and Microsoft Advertising campaign management. |
| `snapchat_commerce` | Publishes a Snapchat catalog feed for Dynamic Ads, runs the Snap Pixel and Conversions API, and manages Snapchat Ads. |
| `openai_shopping` | Publishes a product feed in OpenAI's format so ChatGPT and Perplexity can discover and show your products. |
| `reddit_ads` | Connects to Reddit Ads for the pixel, conversion tracking and campaign management, plus book-community targeting tips. |
| `amazon_ads` | Connects to Amazon Advertising to list, create, pause and budget Sponsored Products campaigns, with cached metrics. |
| `marketplace` | Lets outside vendors sell through your store, each with their own products, orders, and payouts. |

</details>

<details>
<summary><strong>AI & agents</strong>: 9 apps</summary>

| App | What it does |
|---|---|
| `agent_core` | Runs Linda's chat and scheduled runs, and gives you the tools to review, approve and limit what she does. |
| `agent_mcp` | Issues the tokens outside systems and AI agents use to read or change your store, and the files AI shopping agents use to find it. |
| `agentic_checkout` | Lets an outside AI shopping agent browse your catalogue and build an order; charging it is optional and off by default. |
| `ai_assistant` | Connects the store to an AI provider and turns it into product search, recommendations, daily insights and optional dynamic pricing. |
| `ai_content` | Sets the store's brand voice for AI-written text, and marks product text an AI wrote on the product page. |
| `ai_stylist` | A shopper-facing chat assistant that is set up here but not yet shown on the storefront. |
| `janus` | Controls for Janus, the engine behind Linda: her model, limits, standing instructions and what she has learned. |
| `morpheus_brain` | A read-only console that gathers code health, errors, SEO and store signals into one place. |
| `store_bootstrap` | Turns one sentence about your store into a starter brand voice, categories and products. |

</details>

<details>
<summary><strong>Search, SEO, analytics & localisation</strong>: 4 apps</summary>

| App | What it does |
|---|---|
| `seo` | Manages titles, descriptions, structured data, sitemaps, redirects, 404s, and what AI crawlers can read. |
| `analytics` | Tracks visits and where they came from, funnels, cohorts and ad attribution on the storefront, with real-time traffic and anomaly alerts. |
| `tracking` | Runs Google Analytics 4 or Tag Manager on every page, sends purchase and cart events from the server, and audits every event. |
| `localization` | Translates your products, categories, experiences, places, hotels, events and pages, with AI drafts you review first. |

</details>

<details>
<summary><strong>Operations, security & compliance</strong>: 18 apps</summary>

| App | What it does |
|---|---|
| `admin_dashboard` | The dashboard shell itself — the sidebar, Settings, the Apps catalogue, search and Linda that every app's screens sit inside. |
| `rbac` | Defines roles and what each one can do, and controls whether those limits are enforced yet. |
| `staff_mfa` | Adds an authenticator-app code as a second step when staff sign in. |
| `staff_sso` | Lets staff sign in through your company's own identity provider instead of an email code. |
| `gdpr` | Gives shoppers a page to export or delete their data, and seeds your store's legal pages. |
| `consent` | Shows shoppers a cookie-consent banner and only loads marketing and analytics tags once they agree. |
| `observability` | A searchable log of who changed what and when, across the dashboard. |
| `backups` | Backs up the store's database and uploaded files automatically every night. |
| `demo_data` | Loads a sample bookstore, or generates random demo products, for trying the store out. |
| `webhooks_ui` | Sends your store's events to another system's web address in real time, with a log of every attempt and a retry for failed ones. |
| `notifications_center` | Collects things staff should look at — a return request, low stock, a failed automatic task — in the bell and a list, with repeats stacked. |
| `workflows` | Runs an action automatically when something happens in your store, such as an order being placed or a product going out of stock. |
| `cloudflare` | Connects your store to Cloudflare so cached pages clear automatically when you edit a product, plus DNS, firewall and bot protection. |
| `importers` | Brings products in from a CSV file or a Shopify store, and exports your products back out. |
| `product_safety` | Shows each product's manufacturer, EU responsible person and safety warnings on its page, and the EU legal guarantee notice if you want it. |
| `feature_adoption` | Shows which apps and tools actually get used on this store, and scores how healthy the install looks. |
| `feedback` | Lets any staff member send a bug report with a screenshot and recent errors attached, collected as tickets for you to review. |
| `release_notes` | The help you are reading, plus About Morpheus OS and the version this store runs with every release's notes. |

</details>

<details>
<summary><strong>Verticals</strong>: 10 apps</summary>

| App | What it does |
|---|---|
| `book_product` | Adds book details like author and series to products, and builds genre, author, publisher and series pages for shoppers. |
| `audiobooks` | Adds a priced audiobook edition to a book, recorded by you or narrated from the book's PDF by ElevenLabs or Qwen. |
| `bookvault` | Sends paid book orders to Bookvault for print-on-demand fulfilment and can quote its shipping cost. |
| `eco_impact` | Shows a book's estimated paper and carbon footprint on its page and offers shoppers a small tree-planting pledge at checkout. |
| `digital_products` | Delivers digital products to the buyer at once and lists them in the buyer's library and order pages. |
| `booking_marketplace` | Lists bookable experiences and stays from local hosts and captures enquiries; it does not take payment for a booking today. (opt-in) |
| `dsers` | Bridges your store to DSers with two files, since DSers does not connect to a store like this one directly. (opt-in) |
| `zendrop` | Connects to Zendrop to show which of its tools your account can reach; staff still place and track orders by hand. (opt-in) |
| `cjdropshipping` | Connects to CJdropshipping to import products, send and pay orders, and ship them with CJ's own tracking. (opt-in) |
| `aliexpress` | Connects to AliExpress's own dropshipping program to import products, send paid orders, and ship them with AliExpress's tracking. (opt-in) |

</details>

### Run the tests

```bash
# Pin an in-memory database: a bare `manage.py test` looks for the Docker `db` host.
DATABASE_URL='sqlite:///:memory:' python manage.py test plugins.installed.<name>

# The whole suite, with the opt-in apps on so their tests run too
DATABASE_URL='sqlite:///:memory:' MORPHEUS_EXTRA_APPS='plugins.installed.booking_marketplace,plugins.installed.dsers,plugins.installed.zendrop,plugins.installed.cjdropshipping,plugins.installed.aliexpress' python manage.py test
```

CI also runs:

- `ruff`, `manage.py check` and `makemigrations --check`;
- the boundary, app-standard and agent-coverage ratchets;
- every migration against real Postgres;
- `release --check`;
- the dashboard CSS build;
- the Janus contract and conformance suite;
- `bandit` and `pip-audit`.

After each deploy, it waits for every store to report the new version, then runs axe on each store's live pages and Lighthouse on dotbooks.

### Documentation

| Topic | Doc |
|---|---|
| Architecture and the request lifecycle | [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) · [`ARCHITECTURE.md`](ARCHITECTURE.md) |
| Building an app · a theme | [`docs/PLUGIN_DEVELOPMENT.md`](docs/PLUGIN_DEVELOPMENT.md) · [`docs/THEME_DEVELOPMENT.md`](docs/THEME_DEVELOPMENT.md) |
| GraphQL and REST · what is stable | [`docs/MORPHEUS_API.md`](docs/MORPHEUS_API.md) · [`docs/API_STABILITY.md`](docs/API_STABILITY.md) |
| Agents: MCP, ACP, UCP | [`docs/MCP_SERVER.md`](docs/MCP_SERVER.md) · [`docs/AGENT_PROTOCOLS.md`](docs/AGENT_PROTOCOLS.md) |
| Going live: payments, email, keys | [`docs/REVENUE_PATH.md`](docs/REVENUE_PATH.md) · [`docs/deploy-coolify.md`](docs/deploy-coolify.md) |
| Updating · operations and recovery | [`docs/UPDATING.md`](docs/UPDATING.md) · [`docs/OPERATIONS_RUNBOOK.md`](docs/OPERATIONS_RUNBOOK.md) |
| Compliance and security | [`docs/COMPLIANCE.md`](docs/COMPLIANCE.md) · [`SECURITY.md`](SECURITY.md) |
| Gap analysis and the plan | [`docs/plans/platform-gap-analysis-2026-11.md`](docs/plans/platform-gap-analysis-2026-11.md) |
| House rules for AI-assisted work | [`CLAUDE.md`](CLAUDE.md) · [`AGENTS.md`](AGENTS.md) |
| Every release | [`docs/RELEASE_NOTES.md`](docs/RELEASE_NOTES.md) · breaking changes in [`docs/MIGRATING.md`](docs/MIGRATING.md) |

---

## Get in touch

Morpheus is built and run by **Marko Tiosavljevic**, who answers every message personally.

**[marko@morpheus.direct](mailto:marko@morpheus.direct)** · [morpheus.direct](https://morpheus.direct)

Write if you want to:

- run a store on Morpheus;
- get your production licence;
- build an app or theme on it;
- get a walkthrough of a live store.

Say what you sell, where you sell it today and what you want to change, and you will get a straight answer.

## Contributing

Read [`CONTRIBUTING.md`](CONTRIBUTING.md) and the house rules in [`CLAUDE.md`](CLAUDE.md). In short:

- It is an app unless it is genuinely foundational.
- It ships with its migration, its tests, its help and Linda's tool.
- It disappears cleanly when switched off.
- Anything that deploys bumps the version.

## License

**[Business Source License 1.1](LICENSE)**. In plain words:

- **Free:** read the code, run it to evaluate, develop and test, change it, and pass it on under the same terms.
- **Needs a licence:** running a store on it, or any other production or business use. You need a commercial licence from the licensor: one per store, with no revenue share and no seat count. Write to [marko@morpheus.direct](mailto:marko@morpheus.direct).
- **Apache 2.0 later:** four years after a version is published, it becomes Apache 2.0 automatically. Versions up to v0.76.0 were published under Apache 2.0 and stay that way.

The licence is source-available rather than open source, by design: it keeps the code readable and your store yours while paying for the work. Third-party components keep their own licences.

<div align="center">

**[dotbooks.store](https://dotbooks.store) · [supernatural-shop.com](https://supernatural-shop.com) · [montenegro-experience.me](https://montenegro-experience.me) · [croatia-experience.me](https://croatia-experience.me) · [beta.irvingsurvival.com](https://beta.irvingsurvival.com) · [beta.dawnchildbooks.com](https://beta.dawnchildbooks.com)**

*Morpheus OS: a store you own, run by an AI you can trust, found by people and by agents.*

**Source-available under the [Business Source License 1.1](#license): free to try and build on, with a licence per store to sell.**

**[Install it](#install-it) · [marko@morpheus.direct](mailto:marko@morpheus.direct)**

</div>
