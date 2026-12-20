# Quote requests, and the Hyper theme (Dec 2026)

Owner's ask (2026-12-20): hyper.aispona.com (the seventh store, on tetra) sells the OXYAIR
hyperbaric chambers of Olive Oxygen (https://oxyairhbot.oliveoxygen.com/) and needs a theme of its
own, "designed very excellent". Shoppers do not pay in the cart: they **request a quote**.
Approach A was chosen: a request becomes a draft quote, and the requests are an app of their own.

## Why

The chambers cost roughly $5,000 to $25,000+ and are sold to clinics, gyms, recovery centres and
athletes. A sale starts with a conversation (use, room, country, quantity), so the shop's job is to
collect a good request and land it where the merchant writes the reply. Today the shop has no way to
ask for a quote, a product priced 0 reads "free", the cart would sell it at that price, and the
markup and feeds would claim it.

## Goals

- A visitor asks for a quote from any product page, in any theme, in one short form.
- The request lands as a draft quote (B2B → Quotes) with the product on it, a lead in Contacts,
  an email to the store and a dashboard notification. The merchant prices it and sends it with the
  quote editor that exists; the buyer accepts and pays as today.
- A product sold by quote shows no price and no cart button, cannot be put in a cart by any door
  (page, GraphQL, wallet, ACP, draft conversion excepted: a quote's own order), and no markup, feed
  or sitemap claims a price for it.
- Hyper gets its own theme: premium sports-science look, product pages built around specs and
  the quote form, every page the shop renders looking like Hyper and not like a bookshop.

## Non-goals

- No online payment for chambers; no price calculator; no live chat changes.
- No copying of Olive Oxygen's pages, text or photos into the theme. Product photos and text are
  the merchant's own uploads.
- Not switching the live store's theme or settings: the owner (or I, on his yes) does that after
  the release is live.

## Anti-goals

- **No health claims in theme copy.** The supplier's site promises "15x plasma oxygen", "800%
  stem cells", "50% faster lactic flush". EU rules (and the store's claims conventions) treat
  such claims strictly; the theme describes the equipment (pressure, size, materials, safety,
  service), never a medical result.
- No price shown, marked up or fed for a product that is sold by quote.
- No form that writes, emails or creates a lead without the bot check.

## Release 1 — the quote requests app (v0.228.0)

A new app, `plugins/installed/quote_requests/` (owner, 2026-12-20: "quote request is app"). It owns
the request (its form, its record, its setting); the quote it creates stays b2b's, so the app
`requires = ['catalog', 'orders', 'crm', 'b2b']` and calls b2b's quote service. Switched off, every
surface it adds (form, block, "Price on request", cart refusal, dashboard tab) goes with it.

**Which products.** The app is a default app and on, and changes nothing until a product is
marked: each product has a "Sold by quote" switch (the app's own table `QuoteProduct`, a OneToOne to
the product; a card on the product editor through `PRODUCT_FORM_CARDS` / `PRODUCT_FORM_SAVED`; Linda
`quote_requests.mark`). A setting `sell_by_quote` — `marked` (default) | `all` — lets a store that
sells everything by quote say so once. A service product is never sold by quote (its own booking
flow), and price is never read to decide it (a variable product stores 0 on the product).

**One seam in core**, so no shell imports the app: a new filter `PRODUCT_SOLD_BY_QUOTE`
(`core/hooks.py`), value `False`, kwargs `product`; read through `core/quote_only.py:by_quote(product)`
(fail-soft False, cached per request on the product). The app answers it.

**Readers of the seam:**
- `CartService.add_item` and `create_from_cart` refuse such a product (`SOLD_BY_QUOTE`, the same
  shape as `NotSoldInCountry`); the wallet buttons step aside (`payments/express.py:form_only`).
- Templates: core tag `{% sold_by_quote product as q %}`; the default storefront product page and
  card, and every theme's `_product_card` / `product_detail`, show "Price on request" and hide the
  add-to-cart form when true (each theme touched once, mechanically).
- seo: `product_jsonld` omits `offers` for such a product; the feeds leave it out (a feed row needs
  a price).
- GraphQL `Product` gains `soldByQuote: Boolean!`.

**The record:** `QuoteRequest` (the app's model): name, email, phone, use (home | clinic, gym or
spa | resale), country, quantity, message, product (FK, SET_NULL), page_url, created_at, state
(`new` | `quoted` | `closed`), and `quote` (OneToOne to `b2b.Quote`, SET_NULL). No change to b2b's
tables. Migration `0001_initial`, with `migrations/__init__.py`.

**The form:** `POST /quote-request/` with `{% bot_check "quote" %}` (new kind `quote`, switched on
by the Cloudflare app like the others), rate-limited per address. Fields above; country is a
`<select>` of codes from `country_choices()`; quantity 1–50. On success it:
1. stores the `QuoteRequest` and creates a draft `b2b.Quote` (contact_email, destination country,
   one line for the product at price 0) through b2b's quote service, linked to the request;
2. upserts a CRM lead and logs the message on it (`crm.services.upsert_lead` / `log_interaction`, as
   the contact form does);
3. emails the store's contact address and sends the visitor a short "we have your request" email;
4. fires `QUOTE_REQUESTED` after commit (analytics records a `lead`; tracking sends GA4
   `generate_lead` with the same consent rules as bookings).
The answer is the same whether or not the email is known.
The form is a `StorefrontBlock` on `pdp_below_price`, shown only when the product is sold by quote,
so every theme gets it; Hyper places it itself through the same block.

**When b2b quotes are switched off** (`quotes_enabled`), the request and its draft quote are still
made (drafts do not need the switch); the request's page says that sending a quote needs it on, with
a link to the setting. A request is never lost and the visitor is never shown an error for it.

**Carts and orders.** `create_from_cart` refuses a product sold by quote, so a cart line left from
before it was marked cannot check out (the cart page says why). A quote's own order and a draft
order go through `orders/placement.py:place_order`, which does not ask: the merchant priced them.

**Dashboard:** a "Quote requests" tab under the B2B group (list: new first, with product, country,
use, quantity; a request's page shows its answers and links its draft quote; "Mark closed").
Pricing and sending stay in the quote editor. Dashboard search finds requests (`DASHBOARD_SEARCH`).

**Linda:** `quote_requests.list` (read) and `quote_requests.close` (write, everyday); the b2b quote
tools price and send. Every staff POST view mapped in `AGENT_TOOLS`.

`help.md`, a `CLAUDE.md` convention, release notes.

**Tests:** `quote_requests/tests/` (form → request, quote, lead, two emails, event; bot check
refused; bad country/quantity; rate limit; app off → 404, no block, cart sells again; permission
boundaries on the dashboard views), `orders/tests/test_sold_by_quote.py` (cart and order refuse),
`seo/tests/test_sold_by_quote_markup.py` (no offers, no feed row),
`themes/test_sold_by_quote_cards.py` (every theme: "Price on request", no cart form).

## Release 2 — the Hyper theme (v0.229.0)

`themes/library/hyper/` (`theme.py`, `templates/storefront/…`, `static/hyper/…`), signed
`head_contract = 1`, all four global slots, `{% brand_icons %}`, `{% breadcrumb_trail %}`,
nonces on every script, `{% bot_check %}` on its forms. It overrides only the pages it changes;
the rest (account, checkout, legal) come from the storefront defaults inside Hyper's `base.html`.

**Look:** a clean clinical-athletic feel. Deep navy ink, white and a cool light grey surface, one
bright oxygen blue accent (in the family of the supplier's #1863DC, not a copy), generous
whitespace, large product photography, thin rules, numbers set in tabular figures. Type: one
self-hosted geometric sans for headings and text (no Google Fonts call). Motion only on scroll
reveal and hover, stopped under reduced motion.

**Pages:**
- **Home:** full-bleed hero (the merchant's banner image, headline, "Find your chamber" and
  "Request a quote"); a three-way chooser by use (home, clinic/gym, team/facility) linking to
  categories; featured chambers as large cards with pressure grade and type; a band of plain
  facts the merchant edits (theme settings: years, countries, certifications — empty means not
  shown); how buying works (ask → quote → delivery and installation); journal; inquiry band.
- **Product list:** cards with photo, name, type, pressure; filters from the facets the store
  has; "Price on request".
- **Product page:** gallery; name, short description; a spec table from the product's metafields
  in the `specs` namespace, in their order (the merchant names them: pressure, type, size, …), then
  weight and size from the shipping details; cards show the first two specs; the quote form beside the gallery on desktop, below on a
  phone; long description; related chambers; FAQ from the product's metafields when present.
- **About, Contact:** the store's own pages, Hyper's layout.
- Header with the store logo (`STORE_LOGO_URL`), menu from categories, search, "Request a quote".

**Theme settings** (schema read by the theme's own files): hero headline and sub-line, the facts
band (up to four label/value pairs), WhatsApp number shown in the header and footer (empty =
hidden). Store name, logo and contact come from the store's settings.

**Tests:** the theme guards already run every registered theme (head contract, global slots,
payment-page CSP, breadcrumb, checkout fields, bot check, return claims, shipping claims, default
variant picker); `themes/test_hyper_theme.py` adds: no health-claim phrases in its templates, no
bookshop words, no external font or image host, "Price on request" on a sold-by-quote product.

## After release 2 (needs the owner's yes)

Activate `hyper` on hyper.aispona.com, switch on the quote requests app (and b2b quotes) there. Its products, photos,
logo and pages are the merchant's to add.

## Left to the builder

Exact copy, spacing and component details; the spec table's fallbacks when an attribute is
missing; the rate limit's numbers (in line with the contact form).
