# Morpheus MCP server + GraphQL Bearer auth

Every Morpheus install ships a [Model Context Protocol](https://modelcontextprotocol.io)
cluster — four Shopify-shaped servers mounted at `/mcp/*/v1/` — plus a
GraphQL endpoint at `/graphql/`. External AI clients (Claude Desktop,
Cursor, Continue, custom scripts) and SaaS automations can list,
read, and write through either surface using the **same** Bearer
token issued from the dashboard.

## Endpoints

```
# MCP cluster (JSON-RPC 2.0 per /mcp/v1/ legacy + per-audience servers)
POST /mcp/v1/                    Legacy curated reads. initialize/tools/list are
#                                open; tools/call requires a Bearer token.
POST /mcp/storefront/v1/         Catalog reads: shop.search_products / shop.get_product
#                                (the shopper's view) + the merchant's reads for tokens
POST /mcp/cart/v1/               Storefront reads + cart.create/add_item/get
POST /mcp/checkout/v1/           + checkout.get_session/set_buyer (quote)
#   ^ cart/checkout tools need agentic_checkout enabled; tools/call needs a
#     Bearer token, except the public set below. Completion stays on the
#     /acp/ REST money path.
POST /mcp/admin/v1/              Linda's full catalog — writes too (Bearer auth
#                                required at the transport). requires_approval
#                                writes need the token's approved_tools grant —
#                                except Linda turn tokens (see below), which need
#                                the merchant's own "yes" in the conversation.

GET  /mcp/v1/health/             Liveness probe (mounted on /mcp/v1/, not /admin/)
GET  /mcp/v1/manifest.json       ChatGPT-style plugin manifest

# GraphQL
POST /graphql/                   Typed schema, Bearer or session auth
POST /graphql/agent/             Agent-only path (Cloudflare TAP / MVI)
```

### Two protocol eras on every MCP endpoint

Each `/mcp/*/v1/` endpoint is a **dual-era** server (spec revision
`2026-07-28`, *Versioning and Compatibility*):

- **Modern, stateless (2026-07-28).** No `initialize`, no session. Every
  POST carries `MCP-Protocol-Version: 2026-07-28`, `Mcp-Method: <method>`
  and, for `tools/call` / `resources/read`, `Mcp-Name: <params.name|uri>`
  (the `=?base64?…?=` sentinel is decoded), plus
  `params._meta["io.modelcontextprotocol/protocolVersion"]` and
  `["io.modelcontextprotocol/clientCapabilities"]`. A header that disagrees
  with the body is HTTP 400 + `-32020` (HeaderMismatch); a version we do not
  speak is 400 + `-32022` with `data.supported`; a missing `_meta` field is
  400 + `-32602`; an unknown method (including `initialize` and `ping` in this
  era) is 404 + `-32601`; a notification is `202` with no body; a JSON-RPC
  batch is 400 + `-32600`; an `Mcp-Session-Id` is ignored and never echoed.
  Every result carries `resultType: "complete"` and
  `_meta["io.modelcontextprotocol/serverInfo"]`; `tools/list`,
  `resources/list` and `resources/read` carry `ttlMs` + `cacheScope`
  (`private` once a token shapes the list); tools are listed in name order.
  A tool that raises is an error *result* (`isError: true`), and the
  server's own application errors use codes outside the JSON-RPC reserved
  range: `40100` authentication required, `40300` approval required,
  `42900` rate limited.
- **Legacy (2024-11-05 handshake).** A client that opens with `initialize`
  is served exactly as before — session id minted and echoed, the error codes
  below, no `resultType`. Clients on 2025-03-26 … 2025-11-25 negotiate down to
  2024-11-05 through that handshake.
- **`server/discover`** answers in both eras (`supportedVersions`,
  `capabilities`, `instructions`, the server identity, cacheable for an hour),
  so a dual-era client can probe before choosing.
- An `Origin` header naming another site is refused with 403 on every
  request (the transport's DNS-rebinding rule); agents send none.

```bash
curl -sX POST https://your-morpheus/mcp/storefront/v1/ \
  -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' \
  -H 'MCP-Protocol-Version: 2026-07-28' -H 'Mcp-Method: tools/call' -H 'Mcp-Name: products.search' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"products.search",
       "arguments":{"name":"novel"},
       "_meta":{"io.modelcontextprotocol/protocolVersion":"2026-07-28",
                "io.modelcontextprotocol/clientCapabilities":{}}}}'
```

## Without a token: AI shopping agents (v0.236.0)

While the store switches on **Settings → Sales channels → AI shopping agents**
(`agent_mcp`'s `public_storefront_mcp`, off by default), an anonymous caller may run:

- on `/mcp/storefront/v1/`: `shop.search_products` (`query`, `category`, `limit` ≤ 20)
  and `shop.get_product` (`slug`);
- on `/mcp/cart/v1/`: those two plus `cart.create`, `cart.add_item`, `cart.get`, and
  UCP's `create_cart` / `get_cart` (v0.237.0; their answer is also in
  `structuredContent`, with a `continue_url` that hands the cart to the shopper's
  browser once — see `docs/AGENT_PROTOCOLS.md`).

`shop.*` read only what the shop sells (`Product.objects.shoppable()`): name, link,
summary, the price a shopper pays (none when sold by quote), availability, category
and picture. No drafts, SKUs, vendors, stock counts or sales. An anonymous
`tools/list` shows exactly that set; everything else, and the checkout server, still
needs a token. Calls are counted per address (`public_mcp_calls_per_minute`, 30), or
per name for a verified agent (`verified_agent_calls_per_minute`, 300). Anonymous
`shop.*` reads leave no audit row; cart calls do.

## Authentication

A Bearer token issued at **/dashboard/apps/agent_mcp/tokens/** works
on *both* surfaces:

```
Authorization: Bearer mph_<32 random urlsafe bytes>
```

Tokens carry a label, creation timestamp, and last-used timestamp.
Revoking removes the row from `PluginConfig['agent_mcp']['public_keys']`
and takes effect immediately on the next call. There is no expiration;
rotate by creating + revoking.

### Issuing a token

1. **Dashboard** (recommended): Settings → Developer tools →
   **API tokens** → Create token. Choose what it is for (since v0.96.0 a new
   token is never an implicit wildcard): *Janus: ask and read*, *Janus: ask,
   read and change*, *Read only*, *Full access* or *Custom* (no access until you
   set its permissions). The page then shows the token's **connection
   details** once, secret included: one block to copy for the other party
   (store, both endpoints, the header, how to reach Janus, what the token may
   do) plus ready configuration for Hermes Agent (`~/.hermes/config.yaml`),
   OpenClaw (`openclaw mcp set`), Claude Code (`claude mcp add --transport
   http`), Cursor-style `mcpServers` JSON and a curl test. Later, **Connect**
   shows the same details with a placeholder for the secret, and **New secret**
   replaces the secret (label, scopes and grants stay; the old one stops at
   once). The table shows first4…last4 only. Who created a token is recorded on
   it, and create, rotate, permission and revoke actions write audit rows
   (`mcp.token_*`).
2. **Shell** (for automation / scripted bootstrap):

```bash
docker compose exec web python manage.py shell -c "
from plugins.installed.agent_mcp.dashboard import _new_token, _load_entries, _save_entries
import uuid, datetime as dt
entries = _load_entries()
new = {
  'id': str(uuid.uuid4()),
  'label': 'bootstrap token',
  'token': _new_token(),
  'created_at': dt.datetime.utcnow().isoformat(timespec='seconds') + 'Z',
  'last_used_at': '',
}
entries.append(new)
_save_entries(entries)
print(new['token'])
"
```

> A token created without an `mcp_scopes`/`graphql_scopes` key inherits the
> **wildcard** (full access) for back-compat. Scope it down in the dashboard
> (Settings → Developer tools → API tokens → permissions) or add explicit
> `mcp_scopes`/`graphql_scopes` lists to the entry above. A present-but-empty
> list (`[]`) grants nothing.

### How Bearer auth flows server-side

When the request hits either `/mcp/admin/v1/` or `/graphql/`:

1. Header parsed; presented token compared against
   `_api_keys()` (reads `PluginConfig['agent_mcp']['public_keys']`).
2. On match, `request.user` is replaced with a synthetic staff
   Customer named `mcp-service` (lazily created, `is_staff=True`,
   `is_active=True`, no usable password). Every mutation attributed
   to this user in the audit log.
3. `last_used_at` on the token entry is updated (best-effort).

If the token is missing / wrong, the request falls through to
Django's session middleware — useful for browser-based admins.

### Linda turn tokens (Janus engine)

Linda's engine calls `/mcp/admin/v1/` with a short-lived signed **turn token**
(`Authorization: Bearer lt1.…`), minted per chat turn by
`core/assistant/turn_identity.py`. It is not an API key: it never appears in
`public_keys`, cannot be issued from the dashboard, and is rejected everywhere
else, including `/graphql/`. It names one staff user, one conversation and the
conversation's mode, and expires shortly after the turn's timeout.

An API token is never offered `run_python` (since v0.200.0), the shop memory or the Worker's
`delegate.*` tools (`gates.NOT_FOR_TOKENS`): a script, the memory and the Worker each reach
beyond the token's own scopes.

A call under a turn token runs as the real staff user, not `mcp-service`, and
passes the same gates as Linda's in-process loop (`core/assistant/gates.py`):

- **Catalogue** — a turn does not see the cluster's list. It sees every
  registered tool inside Linda's scope profile (`gates.LINDA_SCOPES`, the store
  domains), minus shopper cart/checkout/wishlist tools, duplicates, and platform
  internals (`db.*`, `fs.*`, `run_python`, `platform.capabilities`, …), which only
  Developer mode adds back (`agent_mcp/linda_turn.py:catalogue`). While the store
  enforces roles (rbac `enforcement_mode = enforce`), the profile is narrowed to the
  capabilities the staff member's role grants on the dashboard
  (`gates.person_scopes`, `gates.CAPABILITY_FOR_SCOPE`); superusers keep all of it.
- **Mode** — `tools/list` and `tools/call` see only the mode's tools; the user's
  entitlement to that mode is re-checked on every call.
- **Consent** — every write is refused with an `isError` result starting
  `approval_required:` until the merchant's own next message in that conversation
  (the first one after the proposal, v0.197.0) is an affirmative reply: any tool with `requires_approval`, any write-scoped
  tool, plus `delegate.spawn_workers` and `meta.sync_audience`
  (`linda_turn.needs_consent`), except two that only store their own report:
  `seo.audit_product` and `reports.file` (a defect in Morpheus's code, for the
  owner to review on AI → Reports). The grant is single-use and bound to the exact
  arguments, ignoring the model's own `confirmed` / `hard_gate_ack` / `echo`.
  `approved_tools` plays no part. The merchant kill switch stops the same set.
- **Result size** — a tool result over 20,000 characters is cut, with a hint to
  narrow the call.
- **Audit** — every write attempt, refused or executed, records
  `assistant.tool_write` with the merchant as actor, alongside the usual
  `agents.decision` row. Tool calls are also stored in the conversation history.
- **Memory** — `memory.remember`, `memory.forget` and `memory.recall` are not
  exposed to a turn. Linda learns and recalls through Janus's own memory, which
  Morpheus keeps in the database (`core/assistant/janus_learning.py`).

  Learning is scoped to the **chat turn**: `hydrate` runs before it and `harvest`
  after it, both inside `iter_janus_turn`
  (`core/assistant/janus_engine.py`). A `worker` run spawned through
  `delegate.spawn_workers` goes through the agent runtime instead and never
  touches `janus_learning`, so it neither reads store memory nor contributes to
  it. The `agents.decision` rows such a run writes are tool-call telemetry, not
  learning, and their `metadata.agent` names the caller.

### External agents talk to Janus (`janus.ask`, `askJanus`)

Since v0.96.0 an external agent can ask Janus, the store's own agent, instead of
driving raw tools: Janus answers with its memory, skills and knowledge of the
store, and does the work itself. Design:
`docs/plans/janus-external-agents-2026-10.md`; rule: Torsor ADR 0039.

- **Access.** The token must list the scope `janus.chat` explicitly on the
  surface it calls from (`mcp_scopes` for the MCP tools, `graphql_scopes` for
  GraphQL). Like `acp.checkout`, the wildcard does not confer it, so a legacy or
  unconfigured token never gains Janus without the merchant deciding.
- **MCP.** On `/mcp/admin/v1/`, `janus.ask {message, conversation?,
  wait_seconds?}` and `janus.reply {turn, wait_seconds?}`. They are built by
  agent_mcp and never registered in the agent registry, so neither Janus nor
  the Worker can call Janus.
- **GraphQL.** `mutation { askJanus(input: {message, conversation, waitSeconds})
  { turn conversation status reply error toolCalls } }` and
  `query { janusTurn(turn, waitSeconds) { ... } }`.
- **Answers.** `status` is `done`, `failed`, `queued`/`running` (fetch the answer
  later with the `turn` id) or `refused` (with `code`: `forbidden`, `invalid`,
  `rate_limited`, `busy`, `not_found`). A turn runs on a Celery worker
  (`agent_mcp.janus_turn`, up to 420 s); the call waits up to `wait_seconds`
  (default 20, max 25). Pass the returned `conversation` to continue it; a
  conversation and its turns belong to the token that started them.
- **Limits.** 10 questions a minute and 2 running at once per token; the
  merchant's guardrails (kill switch, daily caps, spend cap) apply as to every
  Janus turn, and each turn is an `AgentRun` (`metadata.via = "api"`, the token
  label).
- **Power.** Janus works with exactly the token's power, looked up on every tool
  call (a revoked token stops the turn): its catalogue is Linda's narrowed to
  the token's MCP scopes, a write runs when the scopes cover it, and a protected
  (`requires_approval`) tool runs only when the merchant ticked it for the token.
  Every tool that deletes, cancels, refunds or revokes is protected, and so is
  `loyalty.adjust_points` (v0.124.0). The shop memory's writes (`memory.remember`,
  `memory.forget`) are never offered to a token, directly or through Janus
  (`gates.NOT_FOR_TOKENS`): every Linda turn reads that memory. Since v0.197.0 the
  same set holds the four `delegate.*` tools: the Worker they start has every
  merchant scope, so a token must not hand it a job. An external turn also runs
  without Janus's memory tool and neither reads nor writes what Janus learned.
  Nothing said in the conversation is consent: on an external conversation
  (`ext:<token id>:chat:<id>`) the consent kernel is never consulted
  (`core/assistant/gates.py`). Audit rows name the token as `janus:<label>`.

## Write surface (catalog, inventory, orders)

The MCP **admin** server (`/mcp/admin/v1/`) and GraphQL endpoint
(`/graphql/`) both expose the full Linda write catalog. The server is
**not** read-only — agents can drive operations end-to-end.

### Catalog

| Tool / Mutation | Purpose | Approval? |
|---|---|---|
| `catalog.publish_digital_product` / `publishDigitalProduct` | Publish a PDF book — downloads PDF + cover, creates product | no |
| `catalog.create_product` / `createProduct` | Create any product type | no |
| `catalog.update_product` / `updateProduct` | Update any field (~30 fields) | no |
| `catalog.update_digital_pdf` / `updateDigitalPdf` | Replace the PDF on an existing digital product | no |
| `catalog.add_product_image` / `addProductImage` | Download + attach an image | no |
| `catalog.remove_product_image` / `removeProductImage` | Delete one image | no |
| `catalog.set_primary_image` / `setPrimaryImage` | Promote image to primary | no |
| `catalog.archive_product` / `archiveProduct` | Status → archived | no |
| `catalog.restore_product` / `restoreProduct` | Restore archived | no |
| `catalog.delete_product` / `deleteProduct` | Hard delete | **yes** |
| `catalog.create_category` / `createCategory` | New category | no |
| `catalog.update_category` / `updateCategory` | Update category | no |
| `catalog.archive_category` / `archiveCategory` | Delete category | **yes** |
| `catalog.create_variant` / `createVariant` | Add a new variant to a product | no |
| `catalog.update_variant` / `updateVariant` | Update any variant field (matched by SKU) | no |
| `books.render_social_card` (MCP only) | Draw a book's 1200×630 social card now; a page shares it only while the book app's `social_cards` setting is on | **yes** |

**GraphQL scopes.** Every catalog mutation needs `catalog.write`;
`deleteProduct` and `archiveCategory` need `catalog.delete`. A staff
dashboard session needs neither. A token is held to its own scopes, as on
the CMS mutations: an MCP token by its GraphQL scopes, a core `APIKey`
(`/graphql/agent/` only) by the key's `scopes` list (`admin` covers all).
The Approval column applies to the MCP tools.

#### Variant fields

`create_variant` and `update_variant` accept (every field optional except
`name` + `sku` on create):

| Field | Type | Purpose |
|---|---|---|
| `name` | str | Display name ("Hardcover", "Audiobook narrated by author") |
| `sku` | str | Stock Keeping Unit (unique across all variants) |
| `size` | str(50) | Free-text size label ("XL", "300 ml"). Independent of the AttributeValue M2M. |
| `short_description` | str | One-line per-variant pitch. Storefront falls back to `Product.short_description` when blank. |
| `description` | str | Full per-variant description (HTML/Markdown). Storefront falls back to `Product.description` when blank. |
| `price_amount` | decimal | Variant price. Pass with `price_currency` (defaults to USD). |
| `price_currency` | str(3) | ISO currency code (USD, EUR, …). |
| `compare_at_amount` | decimal | Strike-through price for sale display. |
| `variant_type` | enum | `physical` (default, ships), `digital` (downloadable), `virtual` (no fulfillment). |
| `requires_shipping` | bool | Auto-derived from `variant_type` when omitted. |
| `is_taxable` | bool | Per-variant override of Product.is_taxable. |
| `inventory_policy` | enum | `deny` (default, refuse oversell) or `continue` (allow backorder). |
| `barcode` | str(50) | UPC / EAN / ISBN. |
| `is_active` | bool | When false, the variant is hidden from the storefront. |
| `sort_order` | int | Display order (lower = first). |

Both calls return the full variant dict via `_serialize_variant` — useful
for chained agent flows ("create variant, then upload the digital file
using the returned `id`").

### Inventory

| Tool / Mutation | Purpose |
|---|---|
| `inventory.stock_levels` | One variant's (or one-form product's) stock per warehouse: on hand, held, free, backorders |
| `inventory.warehouses` | The warehouses: code, name, default, on or off, units on hand |
| `inventory.set_stock` / `setStock` | Absolute quantity per variant; a one-form product by SKU or slug gets its default variant, a store with no warehouse gets "Main warehouse" (approval-gated) |
| `inventory.adjust_stock` / `adjustStock` | Delta by `variant_sku`/`warehouse_code`; the tool stops at 0, the mutation refuses a negative result (approval-gated) |
| `inventory.transfer_stock` | Move free units between two warehouses (approval-gated) |
| `inventory.create_warehouse` | Add a warehouse, optionally the default (approval-gated) |

Every write goes through `InventoryService`: it leaves a `StockMovement` and fires
the low-stock / out-of-stock events (v0.152.0). A warehouse is named by its code or
its name; none = the default one. A product with several variants needs the variant SKU.

### Orders

| Tool / Mutation | Purpose | Approval? |
|---|---|---|
| `orders.fulfill_lines` | Ship a parcel: lines by SKU and quantity (none = every open unit), tracking number, URL, carrier; partial parcels leave the order partially fulfilled, the last one ships it; downloads never go in a parcel | **yes** |
| `orders.ship_many` | Ship several orders at once (up to 100), each in one parcel with every unit still to send and its own tracking number; only orders that wait to be shipped are taken, the answer names the others and why | **yes** |
| `orders.mark_fulfilled` / `markOrderFulfilled` | Mark a processing order fulfilled, recording one parcel with every unit still to send (v0.182.0); an order with nothing that ships is refused | no |
| `orders.mark_shipped` / `markOrderShipped` | Mark an order shipped with an optional tracking number, recording one parcel with every unit still to send (none when every unit is in a parcel already) | no |
| `orders.cancel` / `cancelOrder` | Cancel an order none of which has been sent (one with a parcel recorded, shipped or delivered is refused: it is a return); its payment follows orders' `staff_cancel_refund` (`keep` leaves it for `orders.refund`, `refund` pays back what is left), a held card payment is released; Linda's cancel is refused when its refund is over the per-refund cap; the result says what happened to the money (`refund_state`) | **yes** |
| `orders.mark_refunded` / `markOrderRefunded` | Record a refund made outside the store: the rest of the total as a processed refund, `PAYMENT_REFUNDED` fired, tenders re-credited | **yes** |
| `orders.refund` | Refund all or part of an order; `settle` pays it back through the payment method (''), into store credit (`store_credit`) or as already paid back (`external`); left out, an order paid offline follows orders' `offline_refund_default` | **yes** |
| `payments.capture` | Charge a card payment held on an order (payments' `capture_mode`: charged when a parcel ships or when the merchant says) | **yes** |
| `returns.list_withdrawals` | Withdrawals from the contract customers sent (the "Withdraw from contract here" page), newest first: who, when, the acknowledgement, each line's right and what followed (cancelled, a return opened) | no |
| `returns.process_withdrawal` | Record a withdrawal a customer sent another way (email, letter, call) and act on it as the page does: an order none of which has left is cancelled and paid back in full, otherwise a return opens; refused when the refund is over the per-refund cap; the customer gets the acknowledgement email | **yes** |

Every parcel goes through `orders/fulfilment.py:create_fulfillment` (the dashboard's
fulfil form, `orders.fulfill_lines`, the supplier apps), which fires
`fulfillment.created` after commit; `orders.get` lists each parcel with its id (v0.154.0). Left out, `mark_shipped` follows orders' `fulfil_marks_shipped` (v0.155.0).

### Shipping

| Tool | Purpose | Approval? |
|---|---|---|
| `shipping.list_zones` | Zones, their countries and rates, with what each rate charges | no |
| `shipping.add_flat_rate` | A flat rate on a zone, in the store's currency unless `currency` names another | **yes** |
| `shipping.set_rate` | Create or update a rate by zone and rate name: flat, free over an amount, weight or order-total tiers, pickup (carrier-quoted rates are set on the Shipping page) | **yes** |
| `shipping.buy_label` | Buy a Shippo or EasyPost label for a parcel (`parcel` = its id from `orders.get`), or ship every open unit with one label | **yes** |

A label buys a fresh shipment's rate by the Shipping page's `label_rate`: the cheapest (the default), the fastest, or a preferred carrier and service (v0.155.0). The order is
checked before anything is bought, a paid label is kept on the order even when recording
the parcel fails, and an answer that does not say whether the carrier charged comes back
as an error asking the merchant to check their carrier account (the label is kept as
*unconfirmed*).

All write operations enforce `info.context.request.user.is_staff` —
the Bearer-resolved `mcp-service` user satisfies this; sessionless
unauthenticated calls do not.

### Markets

Scopes `markets.read` ("Markets · read") and `markets.write` ("Markets · write", affects prices shoppers will see). They map to the `catalog.read` / `catalog.write` capabilities and are in Linda's profile and the Worker's scopes. `markets.list` used to declare `system.read`; a token that held `system.read` but not `markets.read` no longer sees it.

| Tool | Purpose | Approval? |
|---|---|---|
| `markets.list` | Markets: code, currency, locale, countries, adjustment, rounding, active, default | no |
| `markets.get` | One market by `code`: settings, its exchange rate (source, age, out of date) and five preview prices | no |
| `markets.save` | Create a market, or change the one with that `code`; only the fields given change; a foreign currency needs a rate before the market is switched on | **yes** |
| `markets.delete` | Delete a market and the prices fixed for its products | **yes** |
| `markets.set_product_price` | Fix a product's price in a market (`amount`, in the market currency) or `clear: true` | **yes** |
| `markets.set_rate` | Set your own exchange rate (`rate`) or `clear: true`; clearing is refused when an active market needs the currency and no daily rate can replace yours | **yes** |
| `markets.refresh_rates` | Fetch the European Central Bank's rates now (refused when rates are typed by hand); your own rates are kept | **yes** |

### Translations (i18n)

For external translators + translation tools, on `/mcp/admin/v1/` with a token (since v0.192.0;
before, only a Janus turn could reach them there). Any object is addressed by a kind key from
`i18n.translation_status` (e.g. `booking_marketplace.experience`) or by `content_type`
(`app_label.model`, e.g. `catalog.product`) + `object_id`. Scopes: `i18n.read` / `i18n.write`;
tick the writes in the token's approvals.

| Tool / Mutation | Purpose | Approval? |
|---|---|---|
| `i18n.languages` | The store's languages (the default first) and the ones content can be translated into | no |
| `i18n.translation_status` | Per language and kind: translated, drafts waiting, missing; the objects of one kind, each with its kind, content type and address | no |
| `i18n.source_text` | One object's text to translate, field by field, with each field's format, the stored translation and what is missing | no |
| `i18n.set_translations` | Set several fields of one object in one language; says what is still missing and whether its page now appears in that language | **yes** |
| `i18n.get_translations` / `translations(...)` | Read stored translations for an object, drafts included | no |
| `i18n.set_translation` / `setTranslation(...)` | Set one field's translation in a language; it is reviewed and published | **yes** (MCP) |
| `i18n.draft_translations` | Queue AI drafts (never shown until reviewed) for up to 50 objects of a kind (a Janus turn only) | **yes** |
| `i18n.approve_translation` | Publish one object's AI drafts in a language | **yes** |

The flow: `i18n.translation_status` (kind, language, `status: missing`) → `i18n.source_text` →
`i18n.set_translations`. Fields come in four formats: `text`, `html` (keep the tags), `lines` (one
item per line) and `pairs` (one entry per block, a blank line between; the first line is the question
or step, the lines below it the answer or detail). A field the object's page does not show, or a
language it cannot go into (its own, or the default), is refused rather than stored. Pass
`machine_translated: true` for machine output; the shop then marks it as AI-written (EU AI Act Art. 50).

**Pages and journal articles** (since v0.239.2) are written the same way: a token on `/mcp/admin/v1/`
with `cms.read` / `cms.write` is offered `cms.get_page`, `cms.create_page` and `cms.update_page`
(tick the two writes in the token's approvals). `is_journal: true` files a page in the journal;
`state: published` puts it live at `/p/<slug>/`. Until then a token could list pages and publish
them, and never write one. Since v0.239.3 the same token is offered the menu tools (`cms.menus`,
`cms.save_menu`, `cms.save_menu_item`, `cms.remove_menu_item`).

GraphQL also exposes `enabledLanguages` (the store's languages). The same Bearer token works
from MCP or GraphQL; the merchant grants `i18n.read`/`i18n.write` when minting the token. A
translation is shown to shoppers only once every field of the object that has text is translated
and reviewed (v0.160.0); an experience's page also needs its product's text (v0.191.0).

## Read surface

Read tools available on the curated `/mcp/v1/` (discovery is open; `tools/call`
requires a Bearer token):

| Tool | Purpose |
|---|---|
| `products.search` / `find_products` | Search catalog |
| `products.get` / `get_product` | Single product by slug/sku |
| `cms.pages` | Published CMS pages |
| `analytics.top_products` | Best-selling products |
| `memory.recall` | Linda's stored merchant preferences |

Read tools on `/mcp/admin/v1/` additionally include:
`orders.list_recent`, `orders.summary`, `analytics.revenue_summary`,
`catalog.stats`, `catalog.list_categories`, `catalog.find_products`,
`catalog.get_product`, plus all writes above, plus diagnostics
(`fs.*`, `logs.*`, `plugins.*`). The error log is two read tools under
`diagnostics.read`: `errors.recent` (the open error groups, errors first, with
counts, paths and the latest message) and `errors.get` (one group by
fingerprint: full traceback and request context). They return what "Copy for
Claude Code" on the error log page hands over.

Automations (the store's scheduler) are six tools Linda uses from a merchant's
own chat: `automations.list` (`system.read`) and `automations.create`,
`automations.pause`, `automations.resume`, `automations.run_now` and
`automations.delete` (`system.write`, each needs the merchant's yes). A new
automation runs on Linda as that merchant, on five cron fields read on the store
clock or every N minutes (15 or more). The tools refuse every other caller: an
external agent's conversation, an automation's own run and a plain API token.
An automation reads with Linda's profile, and `automations.list` returns its
answers, so any of those callers could otherwise read more than its own grant.

A category filter means the category and its active subcategories, everywhere:
`products.search` and `products.count` here, `products(category:)` in GraphQL, and
the storefront's category pages and shop filter (`catalog/category_tree.py`).

## Examples

### Publish a PDF book (MCP)

```bash
curl -X POST https://YOUR-MORPHEUS-DOMAIN/mcp/admin/v1/ \
  -H "Authorization: Bearer mph_..." \
  -H "Content-Type: application/json" \
  -d '{
    "jsonrpc": "2.0", "id": 1, "method": "tools/call",
    "params": {
      "name": "catalog.publish_digital_product",
      "arguments": {
        "title": "Crime and Punishment",
        "pdf_url": "https://your-cdn.com/crime.pdf",
        "cover_image_url": "https://your-cdn.com/crime.jpg",
        "price_amount": "9.99",
        "status": "active"
      }
    }
  }'
```

### Same call via GraphQL

```bash
curl -X POST https://YOUR-MORPHEUS-DOMAIN/graphql/ \
  -H "Authorization: Bearer mph_..." \
  -H "Content-Type: application/json" \
  -d '{
    "query": "mutation($i: PublishDigitalProductInput!){ publishDigitalProduct(input: $i){ id slug url error } }",
    "variables": { "i": {
      "title": "Crime and Punishment",
      "pdfUrl": "https://your-cdn.com/crime.pdf",
      "coverImageUrl": "https://your-cdn.com/crime.jpg",
      "priceAmount": "9.99",
      "status": "active"
    } }
  }'
```

### Full lifecycle from an external agent

```graphql
# 1. Create a draft
mutation { createProduct(input: { name: "T-Shirt", priceAmount: "29.99" }) { slug } }

# 2. Add a cover image
mutation { addProductImage(input: { slug: "t-shirt", imageUrl: "https://…/front.jpg", isPrimary: true }) { id } }

# 3. Set initial stock
mutation { setStock(input: { productSlug: "t-shirt", quantity: 100 }) { available } }

# 4. Flip to active
mutation { updateProduct(input: { slug: "t-shirt", status: "active" }) { slug status } }

# 5. Replace the PDF later (digital products)
mutation { updateDigitalPdf(input: { slug: "my-book", pdfUrl: "https://…/book-v2.pdf" }) { slug error } }
```

### Connecting from Claude Desktop

`~/Library/Application Support/Claude/claude_desktop_config.json`:

```jsonc
{
  "mcpServers": {
    "morpheus-admin": {
      "transport": {
        "type": "http",
        "url": "https://YOUR-MORPHEUS-DOMAIN/mcp/admin/v1/",
        "headers": {
          "Authorization": "Bearer mph_..."
        }
      }
    }
  }
}
```

Restart Claude. The server appears under Tools as `morpheus-admin`
with the full write catalog.

## Resources

Three discoverable resource URIs (`resources/list`):

- `morpheus://catalog/featured` — featured products
- `morpheus://catalog/recent` — newest 20 products
- `morpheus://analytics/today` — today's revenue + order count
