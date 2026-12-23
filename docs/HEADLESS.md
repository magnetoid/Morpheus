# Headless Morpheus

> *"I want to use Morpheus like Saleor — no Django templates, just the API."*

Yes, you can. The bundled `dot_books` theme is optional. Everything in it is replicable through the GraphQL + REST API.

## What you get on the headless path

- **GraphQL endpoint**: `https://your.shop/graphql/` (with an API token that must be present: `/graphql/agent/`)
- **REST endpoints**: `/v1/products/`, `/v1/categories/`, `/v1/orders/`, and `/healthz` and `/readyz` for monitors
- **The REST schema**: `/api/schema/` is the OpenAPI 3 document of `/v1/` (YAML; JSON with `Accept: application/json`). A list pages by `?page=` and `?page_size=` (at most 100), or by `?cursor=`: send it empty for the first page, then follow `next`; a cursor page has no `count`.
- **The schema** for your type generator: `manage.py dump_graphql_schema > schema.graphql` (production refuses introspection on `/graphql/`)
- **MCP endpoint** for AI clients: `/mcp/v1/`
- **Agent-readable surface**: `/llms.txt`, `/llms-full.txt`, `/md/products/<slug>`
- **Sitemap + SEO surfaces**: `/sitemap.xml`, `/sitemap-images.xml`, `/sitemap-news.xml`, `/robots.txt`, `/manifest.json`, `/opensearch.xml`
- **Webhooks** out of `/dashboard/apps/webhooks_ui/`

## Disabling the bundled theme

The theme is loaded by `ThemeLoader` in `themes/`. To run truly headless:

1. Set `MORPHEUS_THEME=none` in your `.env` (or unset `MORPHEUS_DEFAULT_THEME`).
2. Storefront URLs (`/products/<slug>/`, etc.) will return 404 — your frontend owns those paths.
3. The admin dashboard at `/dashboard/*` still works (it has its own templates, separate from the storefront theme).

## Minimal GraphQL operations

Each of these is checked against the schema by `core/tests/test_graphql_contract.py`.

### Read the catalogue

```graphql
query Products($first: Int!, $category: String) {
  products(first: $first, category: $category) {
    id
    slug
    name
    price { amount currency }
    compareAtPrice { amount currency }
    primaryImage { url altText }
  }
}
```

### Browse it a page at a time, with the shop's filters

```graphql
query Shelf($after: String, $filter: ProductListingFilter, $sort: String) {
  productsConnection(first: 24, after: $after, filter: $filter, sort: $sort) {
    totalCount
    nodes { slug name price { amount currency } }
    pageInfo { hasNextPage endCursor }
    facets { key label lazy options { value label count selected } }
    sorts { key label }
  }
}
```

`products` stops at 100. `productsConnection` narrows and orders exactly as the shop's product list does
(`catalog/listing.py`): `filter` takes `search`, `category` (with its subcategories), `collection`, `tag`,
`featured`, `priceMin`, `priceMax` and `choices`, a list of `{ key, values }` where a key is one the
`facets` list names (an attribute as `attr_<slug>`, or an app's filter such as the book app's `genre` or
`author`). Pass `endCursor` back as `after` for the next page. A facet marked `lazy` lists only its chosen
options; ask again with `expandFacet: "<key>"` for all of them. `sort` takes a key from `sorts`.

### Fill the basket

```graphql
mutation Add($input: AddToCartInput!) {
  addToCart(input: $input) {
    cart { id itemCount subtotal { amount currency } }
    errors { field message code }
  }
}
```

`updateCartItem` and `removeCartItem` take the line's `itemId` and answer in the same shape.

A client that keeps no cookie asks for the cart's token and sends it back as the `X-Cart-Token` header
on every later call: `addToCart` then adds to that cart, `cart` (with no id) returns it, and the cart
mutations and `completeOrder` accept it. The token opens an anonymous cart only.

```graphql
mutation AddKeepingTheCart($input: AddToCartInput!) {
  addToCart(input: $input) {
    cart { id itemCount cartToken }
    errors { code message }
  }
}
```

### Sign the shopper in

```graphql
mutation Ask($email: String!) {
  customerRequestCode(email: $email) { ok errors { code message } }
}

mutation SignIn($email: String!, $code: String!) {
  customerVerifyCode(email: $email, code: $code) {
    customerToken
    customer { email firstName lastName }
    errors { code message }
  }
}
```

The store emails a six-digit code; the answer to `customerRequestCode` is the same for every address.
Five wrong codes lock the address for 15 minutes (`LOCKED`). Send `customerToken` back as the
`X-Customer-Token` header; it lasts 30 days and `customerSignOut` ends every one of the shopper's tokens.
Staff never get one (`NOT_FOR_STAFF`), and an account with a second factor signs in on the store
(`SECOND_FACTOR_REQUIRED`). A cart named by `X-Cart-Token` on the sign-in call becomes the shopper's.
When the store protects sign-in with Turnstile, pass the widget's answer as `botToken`.

```graphql
query MyAccount {
  me { email firstName lastName }
  myOrders(first: 10) { orderNumber status }
  myAddresses { id city country isDefault }
}

mutation SaveAddress($id: ID, $input: CustomerAddressInput!) {
  saveAddress(id: $id, input: $input) { address { id } errors { code message } }
}
```

`deleteAddress(id:)` removes one. A request with either header, or with no session cookie at all,
needs no CSRF token; allow your shop's origin in `CORS_ALLOWED_ORIGINS`.

### Delivery choices

```graphql
query Rates($cartId: ID!, $address: AddressInput!) {
  shippingRates(cartId: $cartId, address: $address) {
    rateId
    name
    amount { amount currency }
  }
}
```

Send the country as a two-letter code. Pass the chosen `rateId` to `cartTotals` and to `completeOrder`
as `shippingRateId`. An empty list means the store has no rates there: send none. If a delivery price
was needed after all, `completeOrder` answers the error code `DELIVERY_CHOICE` and keeps the cart.

### Cart totals (never compute these client-side)

```graphql
query Totals($cartId: ID!, $address: AddressInput, $rate: String) {
  cartTotals(cartId: $cartId, address: $address, shippingRateId: $rate) {
    subtotal { amount currency }
    discount { amount currency }
    shipping { amount currency }
    tax { amount currency }
    total { amount currency }
  }
}
```

### Place the order

```graphql
mutation Checkout($input: CompleteOrderInput!) {
  completeOrder(input: $input) {
    orderNumber
    paymentClientSecret
    paymentRedirectUrl
    errors { field message code }
  }
}
```

Bind `paymentClientSecret` to Stripe Elements, or send the shopper to `paymentRedirectUrl` when the
gateway gives one. Both are empty for a method paid later.

## Send a write once

Give each mutation you POST to `/graphql/` an `Idempotency-Key` of your own (a UUID, at most 255
characters). If the connection drops, send the same request with the same key: for 24 hours you get
the first answer back, marked `Idempotency-Replayed: true`, and nothing runs twice.

| Answer | Meaning |
|---|---|
| 409 | The first request with this key is still running. Wait and ask again. |
| 422 | The key was already used for a different request. |
| 403 | What your token or sign-in may do has changed since the first request. |

Only a success is remembered, so a request that failed can be retried with the same key. Always ask for
the mutation's `errors` (or `error`, `success`, `ok`): that is how the store knows it failed. A query is
never remembered. The key is yours alone: it is tied to your token or session, and a caller with
neither gets no protection.

## Auth

- **Customers**: the store's session cookie, or a customer token from `customerVerifyCode` sent as `X-Customer-Token` (see "Sign the shopper in").
- **Staff / agents**: bearer token from `/dashboard/apps/agent_mcp/tokens/`. A `core.APIKey` works on `/graphql/` and `/v1/` with the scopes written on it (`read:orders` lists orders).
- **MCP clients**: bearer token with the `agent` scope.

## Webhooks for state sync

Don't poll. Subscribe to:

- `order.placed`, `order.paid`, `order.cancelled`, `payment.refunded`
- `product.created`, `product.updated`, `product.low_stock`
- `customer.registered`, `customer.login`

Verify the HMAC signature on each delivery (see [WEBHOOK_RECIPES.md](WEBHOOK_RECIPES.md)).

## SEO from a headless frontend

If your Next.js / SvelteKit / Astro app is serving the storefront:

- Fetch `https://api.your.shop/md/products/<slug>` at build time for LLM-friendly markdown.
- Mirror `https://api.your.shop/sitemap.xml` from your frontend's `/sitemap.xml`. The XML already uses your storefront's canonical URLs (set them in `/dashboard/apps/seo/settings/`).
- Embed the JSON-LD blocks that Morpheus's `seo` plugin generates — fetch them via the storefront query and inject into your `<head>` directly. Schema types: Product, ProductGroup, Offer with MerchantReturnPolicy + shippingDetails, BreadcrumbList, FAQPage, Organization, WebSite.

## What's NOT in the GraphQL surface (yet)

These still require REST or template scraping today; we're moving them to GraphQL on the public-API stability roadmap:

- Multi-warehouse stock allocation preview
- Gift-card redemption mid-cart (works at checkout via mutation, not as a separate operation)
- Bulk price edit (admin-only)
- CMS pages tree
- Affiliate-link attribution lookup

See [API_STABILITY.md](API_STABILITY.md) for what's frozen and what isn't.

## Reference implementations

- **`dot_books`** theme — the canonical Django-template consumer of the same GraphQL surface. Read its templates to see the queries we use in production.
- **`/dashboard/apps/agent_mcp/`** — the MCP server as a working JSON-RPC integration target.

If you build a headless storefront on Morpheus, open a PR adding it to this file with a "Built with Morpheus" link.
