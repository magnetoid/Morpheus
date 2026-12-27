---
summary: Sells chosen products by quote, with no price or cart button, and turns each visitor's request into a draft quote.
---

## What it's for

For products you price per buyer, such as equipment for clinics. A product sold by quote shows "Price on request" instead of a price, has no cart button, and its page carries a short form: name, email, phone, what it is for, country, how many and a message. Each request becomes a draft quote with that product on it, the person is added to Contacts, you get an email and they get a short note that you have it.

## Set it up

- Open a product and tick Sold by quote on its card, or set [](field:quote_requests.sell_by_quote) to all in [](settings:quote_requests) to sell every product that way. Set it to none to sell everything at its price; the ticks are kept for later. Bookable services are never sold by quote.
- Choose where the form is with [](field:quote_requests.form_display): under the price, or in a dialog that the button under the price and the theme's "Request a quote" links open. Left on theme, the store's theme decides; the dialog lets the visitor pick the product, so it works from any page.
- Switch on Send quotes in [](settings:b2b), so you can send the quotes you price.
- Set the store's contact email, which receives the requests.

## Common tasks

- Read the requests in [](page:requests), newest first; open one to see every answer.
- Choose Price and send the quote: it opens the draft, where you set the price and send it.
- Mark closed a request you answered or that is not going ahead.
- Ask Linda to list the requests, close one, or mark a product as sold by quote.

## Good to know

A product sold by quote shows no price anywhere. Switch on [](field:quote_requests.show_prices) and its page and listings say "Guide price" with the price you keep on it. Either way it makes no offer to search engines and stays out of shopping feeds. No cart or checkout takes it, so a cart that held it from before cannot check out. A quote's own order still can, because you priced it. Requests are limited to five an hour from one address, and the robot check guards the form when Cloudflare protects it.
