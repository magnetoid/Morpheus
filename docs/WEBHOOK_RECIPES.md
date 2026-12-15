# Webhook recipes

How to wire Morpheus webhooks into common external systems. Every recipe assumes you've already created the endpoint in `/dashboard/apps/webhooks_ui/` with HMAC-SHA256 signing enabled.

## Signature verification

Every webhook is signed twice with the endpoint's secret:

| Header | Covers |
|---|---|
| `X-Morpheus-Signature: sha256=<hex>` | the body |
| `X-Morpheus-Signature-Timestamped: sha256=<hex>` | `<X-Morpheus-Timestamp>.<body>` (since v0.219.0) |

Check the second one: it lets you refuse a copy of an old request. The first stays as it was, so a
receiver written before v0.219.0 keeps working.

```python
import hashlib, hmac, time

def verify(body: bytes, headers, secret: str) -> bool:
    stamp = headers.get('X-Morpheus-Timestamp', '')
    if not stamp.isdigit() or abs(time.time() - int(stamp)) > 300:
        return False
    expected = 'sha256=' + hmac.new(
        secret.encode(), f'{stamp}.'.encode() + body, hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, headers.get('X-Morpheus-Signature-Timestamped', ''))
```

**Body.** The request body is the event's payload as canonical JSON (sorted keys, no spaces); the event name is in the `X-Morpheus-Event` header. A model appears as its identifying fields — `{"id", "model", "order_number"/"sku"/"email"/"name"/"slug"/"status" when it has them}`, never a record dump. Each delivery carries `X-Morpheus-Delivery` (its id in the delivery log) and `X-Morpheus-Attempt`. Since v0.113.0 every endpoint receives one POST per event, after the transaction commits, and redirects are not followed.

Reject anything that fails verification. A delivery you do not answer with a 2xx is sent again for about two days (see [Replay + retry](#replay--retry)).

## Available events

- `order.placed` — cart converted to Order; `payment_status: pending`
- `order.paid` — Stripe `payment_intent.succeeded` confirmed
- `order.cancelled`, `order.fulfilled`, `order.delivered`, `payment.refunded`
- `fulfillment.created` (one parcel), `fulfillment.tracking_added`
- `product.created`, `product.updated`, `product.low_stock`, `product.out_of_stock`
- `customer.registered`, `customer.login`
- `cart.abandoned` — fires 60 minutes after last interaction
- `return.requested`, `return.refunded`

## Recipe 1: Zapier — Slack on every paid order

```
Trigger:  Webhooks by Zapier → Catch Hook
Filter:   header X-Morpheus-Event equals "order.paid"
Action:   Slack → Send Channel Message
Body:     ":moneybag: New order *{{order.order_number}}*: 
          {{order.total.amount}} {{order.total.currency}}
          from {{order.customer.email}}"
```

Point the Catch Hook URL at Morpheus's webhook endpoint. Done in 4 minutes.

## Recipe 2: n8n — tell the buyer when a product runs out

```
Trigger:  Webhook (POST, capture body)
Filter:   header X-Morpheus-Event == "product.out_of_stock"
Action:   SMTP → Send to purchasing
Subject:  "{{product.name}} is out of stock"
```

## Recipe 3: Make.com — sync paid orders into a Google Sheet

```
Trigger:  Webhook (custom)
Filter:   header X-Morpheus-Event == "order.paid"
Action:   Google Sheets → Add a Row
Columns:  order_number, customer.email, total.amount,
          total.currency, line_items.length, created_at
```

Morpheus sends one webhook per order; idempotency on your side is `order.id`.

## Recipe 4: Plain `curl` for a self-hosted listener

```bash
# In your listener (Flask/Express/whatever)
@app.post("/morph-hook")
def morph_hook():
    if not verify(request.data, request.headers, SECRET):
        return "bad signature", 401
    payload = request.json
    if request.headers.get("X-Morpheus-Event") == "order.paid":
        ship_it(payload["order"])  # {"id", "model", "order_number", "email", "status"}
    return "", 200
```

## Recipe 5: Stripe → Morpheus reverse-flow

Morpheus webhook handling for INBOUND Stripe events is at `/payments/webhooks/stripe/`. The handler:

1. Writes to `StripeWebhookEvent` first (unique constraint on `stripe_event_id` makes the call idempotent).
2. Routes by `event.type` to `_mark_transaction_success` / `_mark_transaction_failed` (both `atomic()` + `select_for_update()`).
3. Returns 200 only after the side effects commit.

So if you're receiving these on your own infrastructure for analytics, just *also* point Stripe at us and consume the resulting `order.paid` event downstream. One source of truth.

## Replay + retry

The delivery log (Settings → Deliveries) shows every delivery with its status and the answer it got.
One that is not accepted is sent again after these waits, then marked dead:

| Attempt | Wait before it |
|---|---|
| 2 | 1 minute |
| 3 | 5 minutes |
| 4 | 30 minutes |
| 5 | 2 hours |
| 6 | 6 hours |
| 7 | 12 hours |
| 8 (last) | 24 hours |

The waits are a setting of the Webhooks app. "Replay" sends one failed or dead delivery again and
"Replay failed" sends every one the filters show; Linda does the same with `webhooks.replay`. A
delivery can reach you twice (your answer may get lost), so treat `X-Morpheus-Delivery` as its id.

## Contributing recipes

Open a PR adding to this file. The bar: must be a real integration you've actually wired up, with the trigger + filter + action + sample payload included.
