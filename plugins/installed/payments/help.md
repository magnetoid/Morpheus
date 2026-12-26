---
summary: Takes payment by Stripe, PayPal or cash on delivery, refunds through the gateway that charged, and scores every new order for fraud.
---

## What it's for

This app takes payment by Stripe, PayPal or cash on delivery and refunds through whichever took it. A method appears at checkout once switched on and set up. With Stripe, the cart also shows Apple Pay, Google Pay and Link.

It also scores each new order for fraud, 0 to 100, on the order's page.

## Set it up

Add your Stripe secret key, public key and webhook secret on [Payment gateways](settings:payments); PayPal needs its client ID, secret and webhook ID. The same page switches cash on delivery and its instructions, the staff-only test payment, and the amount above which a first order looks large.

Cards are charged at checkout, or held and charged with the first parcel, with the last one, or when you press Charge now. A hold older than the days you set is charged or given back. Holding needs your Stripe webhook to send "payment_intent.amount_capturable_updated" and "payment_intent.canceled". Signed-in shoppers can see their saved cards and save a new one. A payment arriving after its order was cancelled is paid back, or kept if you set that.

## Common tasks

- Turn the cart's wallet buttons on or off.
- Show paying in installments beside prices (off by default).
- Mark a cash-on-delivery or bank-transfer order paid once the money arrives.
- Charge a held card from the Payment panel on its order.
- Refund an order from its page.
- Read an order's fraud score.
- Ask Linda.

## Good to know

A wallet order is placed only for the total the wallet showed; a declined one finishes on the payment page. A cart with a download uses the checkout form while the digital-content acknowledgement is on. Apple Pay also needs your domain registered with Stripe.

Stripe writes the installments message and names the lenders switched on in your Stripe account. A product sold by quote shows none.

Cash on delivery is offered only when everything in the cart ships.

Only Stripe and PayPal refunds move money; for other orders the refund becomes store credit, is recorded as paid back, or is left to settle.

A held payment cannot be marked paid or refunded until it is charged; cancelling the order gives it back. An order with a download is charged at checkout. After a declined card the customer can be emailed a link to try again (off by default).

The fraud score only informs you; it holds no order.
