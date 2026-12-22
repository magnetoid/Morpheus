# R12 — Customer identity and a cart token over GraphQL (v0.234.0)

Roadmap row B3 (`completion-roadmap-2026-12.md`). A headless shop (another origin, an app) can
browse since R11 but cannot sign a shopper in, read their orders or addresses, or keep a cart
without the store's session cookie. This release gives it two signed tokens, sent as headers.

## What ships

- **Sign-in by emailed code, one rule for both doors.** `core/auth/services.py` gains
  `request_code(request, email)` and `verify_code(request, email, code)`. The second holds what
  `otp_verify` did inline: the per-address lock after five wrong codes, the per-address-and-IP
  limit, refusing while the cache is down, recording the address as verified and firing
  `CUSTOMER_EMAIL_VERIFIED`. The view and GraphQL both call it.
- **Customer token** (`core/auth/customer_tokens.py`): `issue(user)`, `user_for(token)`,
  `revoke(user)`. Signed (`TimestampSigner`, own salt), 30 days, carries the user id and a
  version kept in `Customer.metadata['token_version']`; sign-out bumps it. Never issued to or
  accepted for a staff member, a superuser or an inactive account: a token user would pass every
  `is_staff` check. Sent as `X-Customer-Token`.
- **GraphQL** (customers app):
  - `customerRequestCode(email, botToken)`: the same answer for every address; the bot check
    kind `sign_in` reads `botToken` (Turnstile's token) when the store protects sign-in.
  - `customerVerifyCode(email, code)`: fires `AUTH_SECOND_FACTOR` before anyone is signed in
    (`raise_errors=True`; any answer refuses), sends `user_logged_in` (the sign-in log and
    `last_login`), returns `customerToken`. A cart named by `X-Cart-Token` moves to the customer.
  - `customerSignOut`, `me`, `myOrders(first)`, `myAddresses`, `saveAddress(id?, input)`,
    `deleteAddress(id)`. Another customer's address answers "not found".
- **Cart token** (`orders/cart_tokens.py`): `CartType.cartToken` (only readable by whoever may
  read the cart). `X-Cart-Token` makes `may_access_cart` true for that cart, lets `cart` with no
  id find it, and makes `addToCart` add to it instead of minting a session.
- **Requests**: `graphql_view.dispatch` resolves `X-Customer-Token` when no Bearer is sent.
  `csrf_exempt_for_bearer` also exempts a request carrying either header (a cross-site page cannot
  send a custom header without the store's CORS). Either header makes the answer `no-store`.

## Not in it

Passwords, social sign-in and sign-up forms over GraphQL; profile edits beyond addresses.

## Tests

`core/tests/test_customer_tokens.py`, `customers/tests/test_graphql_identity.py`,
`orders/tests/test_cart_token.py`, and the existing `core/auth` view tests unchanged.
