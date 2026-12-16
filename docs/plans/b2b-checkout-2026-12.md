# R6: B2B at checkout (v0.223.0)

A company gets a quote, accepts it as an order, and may pay later within a credit limit. Row A9 of
`platform-gap-analysis-2026-11.md`; R6 of `completion-roadmap-2026-12.md`. No VAT ID in this cut.

## What was there

- `Quote` / `QuoteLine` / `NetTermsAgreement` had models and services, no page, no email, no effect.
- The bulk reorder wrote `CartItem` rows itself: no stock hold, no one-currency rule, no check that a
  product is for sale, no sale-country check.
- Converting a draft order loses the product of a line that names no edition.

## Decisions

1. **One way to place an order by hand:** `orders/placement.py:place_order`. Drafts and quotes both use it
   (the roadmap built a draft from each quote; a draft line cannot name a product without an edition).
2. **A quote is locked once sent.** Staff reopen it to change it. Accepting names the total the customer
   saw, so a page left open never accepts another amount.
3. **Accepting leads to `/pay/<token>/`**, which already offers every way to pay, and emails that link.
4. **Net terms is a payment gateway** (`net_terms`, offline) owned by b2b. `PaymentGateway.on_credit`
   means: switched on by its own app, offered only to its customer while signed in, and written on the
   order by the gateway itself after the limit is checked under a lock.
5. **Credit needs a confirmed email.** Signing up proves nothing, and staff name buyers by email.
   `core/auth/verified.py` keeps the proof in allauth's `EmailAddress`.
6. **Owed** = unpaid, open orders carrying `metadata['net_terms']` for the company, whatever way to pay is
   tried later. Such an order has `pay_by = None`, so the unpaid-order sweep leaves it.

## Settings (b2b, all off or as before)

`quotes_enabled` off, `quote_valid_days` 30, `net_terms_enabled` off.

## Not in this release

Reminders for overdue orders, quote requests by customers, VAT IDs, statements.
