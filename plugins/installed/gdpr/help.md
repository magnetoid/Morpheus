---
summary: Gives shoppers a page to export or delete their data, and seeds your store's legal pages.
---

## What it's for

This app adds a "Privacy & data" page to the customer account area, where a signed-in shopper can download a copy of their own data or ask to have their account deleted and their personal details scrubbed. It also writes six legal pages for your storefront footer — Privacy Policy, Terms & Conditions, Cookie Policy, Imprint, Accessibility, and FAQ — and keeps them from going missing. Cookie consent itself is handled by a separate app.

## Set it up

Fill in [](field:gdpr.data_controller_name) and [](field:gdpr.data_controller_email) in [Settings](settings:gdpr) — they are written into the Privacy Policy and the other legal pages. You can also write your own notice about AI use, with [](field:gdpr.ai_disclosure_text), for AI features that shoppers use; no storefront page shows that notice yet.

## Common tasks

- Edit the wording of a seeded legal page like your Privacy Policy from [Pages](page:cms/pages), the same way you'd edit any other page.
- Check the Accessibility Statement before you rely on it. The European Accessibility Act asks an online store for one. The seeded page holds your store's name, email and phone as they were when it was written. Fill in what is still hard to use, and update its date when you review it.

## Good to know

This whole area can be switched off from the general store settings; its pages then answer "not found".

A download holds what every switched-on app keeps about the shopper: orders, bookings, quotes, chats, emails in your CRM, notes about them, newsletter and stock alerts. A deletion removes or empties the same, cancels their subscriptions at once, and keeps orders, bookings and credit as accounts without the person. It cannot be undone. An app you switched off keeps its data, so switch it on before a deletion that must cover it.

What is filed only under an email address counts once the shopper has confirmed it, so nobody can take or delete another person's data by registering with their address.

While an order is still to be sent or a booking is still to come, the shopper is told so and nothing is deleted yet; [a setting](field:gdpr.deletion_waits) changes that. Staff accounts are not deleted from the shop.

If one app cannot finish, nothing is deleted, the shopper is told, and the request stays pending: check the error log. No dashboard screen lists the requests; ask Linda.
