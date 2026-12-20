# Quote requests app (release 1, v0.228.0) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A visitor asks for a quote on a product the merchant sells by quote; the request lands as a `QuoteRequest` plus a draft b2b quote, a CRM lead, two emails and a lead event, and no door sells or prices that product.

**Architecture:** A new default app `plugins/installed/quote_requests/` owns the switch per product, the request record, the form block and the dashboard tab. Core gets one filter seam (`PRODUCT_SOLD_BY_QUOTE`) read through `core/quote_only.py`, so the cart, orders, seo, feeds, GraphQL and themes ask core, never the app. The draft quote is made through `plugins/installed/b2b/quotes.py`.

**Tech Stack:** Django 6.1, the hooks bus (`core/hooks.py`), Strawberry GraphQL, Django templates.

**Spec:** `docs/plans/quote-requests-and-hyper-theme-2026-12.md` (Release 1).

## Global Constraints

- The app is in `MORPHEUS_DEFAULT_APPS`, on by default, and changes nothing until a product is marked or `sell_by_quote` is `all`.
- `sell_by_quote`: `marked` (default) | `all`. A service product (`product_type='service'`) is never sold by quote. Price is never read to decide it.
- No change to b2b's tables. App migration `0001_initial` with `migrations/__init__.py`.
- Bot check kind `quote`; country is a code from `core.utils.countries.country_choices()`; quantity 1–50.
- Every handler registered with `self.register_hook` (owner-tagged). Every staff POST view mapped in `AGENT_TOOLS`. `help.md` ships with the app.
- Tests: `DATABASE_URL='sqlite:///:memory:' REDIS_URL=redis://127.0.0.1:6379/15 .venv/bin/python manage.py test <label> < /dev/null`.

## Review Focus

- A product page rendered from a GraphQL dict (`product['id']` / `_id`) must be recognised as sold by quote, not only an ORM `Product`.
- A cart line added before the product was marked must fail at `create_from_cart`, with the reason on the cart page.
- The same email asking twice gets two requests and one lead; the visitor's page reads the same either way.
- The app switched off: no block, no "Price on request", the cart sells the product again (the hook owner is inactive).
- A product with no SKU still gets a quote line (by description).

---

### Task 1: The core seam

**Files:**
- Modify: `core/hooks.py` (two event names with comments)
- Create: `core/quote_only.py`
- Modify: `core/templatetags/morph.py` (tag `sold_by_quote`)
- Test: `core/tests/test_quote_only.py`

**Interfaces — Produces:**
- `MorpheusEvents.PRODUCT_SOLD_BY_QUOTE = 'product.sold_by_quote'` (filter, value `False`, kwargs `product_id: str`)
- `MorpheusEvents.QUOTE_REQUESTED = 'quote.requested'` (fire, kwargs: `kind='quote'`, `reference`, `value=None`, `items=[{'item_id','item_name','quantity'}]`, `product`, `customer_email`, `request`)
- `core.quote_only.by_quote(product) -> bool` — product is a model, a dict (`id` or `_id`) or a pk; fail-soft False; memoised per pk for the request (`core.errors.context.current_request`, attribute `_morph_by_quote`).
- `core.quote_only.SoldByQuote(ValueError)` with `.product_name`, message "%(name)s is sold by quote. Ask for a quote on its page."
- Template tag `{% sold_by_quote product as q %}` in the `morph` library.

- [ ] Write tests: no answerer → False; an answerer returning True for one pk → True for model, `{'id': pk}`, `{'_id': pk}` and the pk string; a raising answerer → False; the tag sets `q`.
- [ ] Run them, see them fail (ImportError).
- [ ] Implement.
- [ ] Run, pass. Commit `feat(core): a seam for products sold by quote`.

### Task 2: The app, its switch and its records

**Files:**
- Create: `plugins/installed/quote_requests/{__init__,apps,app,models,selling,help}.py|md`, `migrations/{__init__,0001_initial}.py`, `tests/__init__.py`
- Modify: `morph/settings.py` (`MORPHEUS_DEFAULT_APPS`)
- Test: `plugins/installed/quote_requests/tests/test_selling.py`

**Interfaces — Produces:**
- `QuoteProduct(product=OneToOneField('catalog.Product', CASCADE, related_name='quote_only'), created_at)`
- `QuoteRequest(id UUID, name, email, phone, use in ('home','clinic','resale'), country(2), quantity, message, product FK SET_NULL, page_url, state in ('new','quoted','closed') default 'new', quote OneToOne('b2b.Quote', SET_NULL, null), lead_id (CharField, blank), created_at)`; ordering `-created_at`.
- `selling.sold_by_quote(product_id) -> bool`: service → False; `sell_by_quote == 'all'` → True; else `QuoteProduct` exists.
- `selling.mark(product, on: bool) -> bool`
- App manifest: `requires = ['catalog', 'orders', 'crm', 'b2b']`, settings schema `sell_by_quote` enum `['marked','all']` default `marked`, `config_fresh_s = 10`; `ready` registers `PRODUCT_SOLD_BY_QUOTE` → `selling.sold_by_quote`.

- [ ] Tests: unmarked → False; marked → True via `core.quote_only.by_quote`; `all` → True for goods, False for a service; app deactivated → False; `mark` toggles.
- [ ] Fail, implement (`makemigrations quote_requests`), pass; `manage.py check`. Commit.

### Task 3: No door sells it

**Files:**
- Modify: `plugins/installed/orders/services.py` (`add_item`, `create_from_cart`), the GraphQL cart/checkout mutations' error mapping (`SOLD_BY_QUOTE`), `plugins/installed/payments/express.py:form_only`
- Test: `plugins/installed/orders/tests/test_sold_by_quote.py`

**Interfaces — Consumes:** `by_quote`, `SoldByQuote` (Task 1).

- [ ] Tests: `CartService.add_item` raises `SoldByQuote` for a marked product; a cart line added before marking makes `create_from_cart` raise; GraphQL `addToCart` returns code `SOLD_BY_QUOTE`; `place_order` for a draft with that product still succeeds; unmarked product unaffected.
- [ ] Fail, implement next to the existing `check_line` calls, pass. Commit.

### Task 4: No price shown, no cart button

**Files:**
- Modify: `plugins/installed/storefront/templatetags/pricing.py` (`storefront_price` returns `None` when `by_quote`)
- Modify: each theme's `_product_card.html` and `product_detail.html` (croatia, dawnchild, dot_books, irving_survival, montenegro, supernatural_shop) and `plugins/installed/storefront/templates/storefront/product.html`: `{% sold_by_quote product as q %}`; when `q`, print `{% trans "Price on request" %}` where the price goes and leave out the add-to-cart form and quick-add buttons.
- Test: `themes/test_sold_by_quote_cards.py`

- [ ] Test, under every registered theme: a marked product's page and a listing show "Price on request", no `/cart/add` form for it, no money string; an unmarked product unchanged.
- [ ] Fail, implement, pass; compile every changed template with `get_template()`. Commit.

### Task 5: No claim in markup or feeds; GraphQL field

**Files:**
- Modify: `plugins/installed/seo/services/jsonld.py` (`product_jsonld`: drop `offers` and `hasVariant` offers when `by_quote`), `plugins/installed/openai_shopping/feed.py`, `plugins/installed/agentic_checkout/feed.py` and the Merchant Center/Meta feed builders that read `shoppable()` (skip `by_quote`), `plugins/installed/catalog/graphql/types.py` (`sold_by_quote: bool`)
- Test: `plugins/installed/seo/tests/test_sold_by_quote_markup.py`, `plugins/installed/catalog/tests/test_sold_by_quote_graphql.py`

- [ ] Tests: marked product's JSON-LD has no `offers`; each feed leaves it out; `soldByQuote` true/false; `scripts/check_api_stability.py --save` records the addition.
- [ ] Fail, implement, pass. Commit.

### Task 6: The request

**Files:**
- Create: `quote_requests/services.py`, `views.py`, `urls.py`, `templates/quote_requests/{_form_block,thanks}.html`, email templates `quote_requests/emails/{staff_request,visitor_received}`
- Modify: `app.py` (`register_urls` storefront `/quote-request/`, `StorefrontBlock(slot='pdp_below_price', template='quote_requests/_form_block.html')`, `contribute_email_templates`), `core/bot_check.py` docstring kinds, cloudflare settings kinds list, `analytics/app.py` `_CONVERSIONS`, `tracking/app.py` (subscribe `QUOTE_REQUESTED` → `generate_lead`, same consent path as `on_enquiry`)
- Test: `quote_requests/tests/test_request_form.py`

**Interfaces — Produces:** `services.request_quote(*, product, name, email, phone, use, country, quantity, message, page_url, request=None) -> QuoteRequest` (raises `RequestError(ValueError)` with a visitor-facing message). In one transaction: the record; `b2b.quotes.create_quote(email=…)`, `update(quote, country=…, internal_note=…)`, `add_line(quote, sku=product.sku, price=0, quantity=…)` or `description=product.name` without a SKU; `crm.services.upsert_lead` + `log_interaction`. After commit: both emails, `QUOTE_REQUESTED`.

- [ ] Tests: a POST makes one request, one draft quote with one line at 0 and the country, one lead, two emails (`mail.outbox`), one event; bad email / country / quantity re-renders with the error and saves nothing; bot check refusing saves nothing; the 6th POST from one address in an hour is refused; the block renders only for a marked product; app off → 404 and no block; a product with no SKU gets a description line; the thanks page is the same for a known and a new email.
- [ ] Fail, implement, pass. Commit.

### Task 7: Dashboard, product card and Linda

**Files:**
- Create: `quote_requests/dashboard.py`, `agent_tools.py`, `templates/quote_requests/dashboard/{list,detail}.html`, `templates/quote_requests/_product_form_card.html`
- Modify: `app.py` (`DashboardPage(label='Quote requests', slug='quote-requests', section='orders', order=24)`, `PRODUCT_FORM_CARDS` / `PRODUCT_FORM_SAVED`, `DASHBOARD_SEARCH`, `contribute_agent_tools`)
- Test: `quote_requests/tests/test_dashboard.py`, `test_agent_tools.py`

**Interfaces — Produces:** tools `quote_requests.list` (read, scope `crm.read`), `quote_requests.close` (write, `crm.write`), `quote_requests.mark` (write, `catalog.write`). `AGENT_TOOLS = {'request_detail': 'quote_requests.close'}`; the product card's save goes through `PRODUCT_FORM_SAVED`, which is the product editor's own POST.

- [ ] Tests: list shows newest first with product, country, use, quantity; detail links the draft quote and says when b2b quotes are off; "Mark closed" sets `closed`; anonymous and non-staff are refused (permission boundaries); the product card ticks and unticks `QuoteProduct`; search finds a request by email; each tool does what it says; `scripts/check_agent_coverage.py` passes.
- [ ] Fail, implement, pass. Commit.

### Task 8: Docs and release

- [ ] `quote_requests/help.md` (markers only, 60–400 words), `CLAUDE.md` convention "a product sold by quote has no price anywhere (v0.228.0)", `docs/plans/completion-roadmap-2026-12.md` note.
- [ ] Ratchets: `check_core_boundary`, `check_plugin_boundary`, `check_plugin_standard`, `check_agent_coverage`, `check_api_stability`; `ruff check . && ruff format --check .`; `makemigrations --check --dry-run`; Tailwind rebuild if a dashboard class was added.
- [ ] `manage.py release --minor "Quote requests: products sold by quote, and a form that turns a request into a draft quote" -m …`.
- [ ] Full serial run with CI's app list (`scratchpad/wide7.sh`), local preview of a marked product and the dashboard tab, then push the branch.
