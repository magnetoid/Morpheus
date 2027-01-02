# Morpheus OS — Release Notes

Detailed, user-facing updates to the **Morpheus OS core** and its modules,
surfaced in **Dashboard → Settings → Version & updates**.

> **House rule (enforced):** merging to `main` is a production deploy, so
> **every deploy MUST bump `MORPHEUS_VERSION` and add a matching dated
> `## vX.Y.Z — YYYY-MM-DD` entry** here describing the change. Don't hand-edit —
> run **`python manage.py release --minor "Headline" -m "bullet"`** (it writes
> both atomically); `release --check` is a blocking CI gate. This file is the
> single source of truth for the in-dashboard changelog, and the `release`
> GitHub workflow mirrors each version to a git tag + GitHub Release. See
> [`CLAUDE.md`](../CLAUDE.md) and torsor ADRs "Versioned release notes" + **0032**
> + **0033** (every production deploy bumps the version; app *and* theme code).

---

## v0.258.1 — 2027-01-02

**Linda answers in your language**

- Linda writes in the language of your last message, short ones too. Until now a question in Serbian could get an answer in English.

## v0.258.0 — 2027-01-02

**Linda uses less than half the tokens per step**

- Every step Linda takes sends about 55% less text. Notes meant for other programs are gone from her instructions, and tools she rarely needs load only when she looks for them.
- When she looks for a tool she sees at once what it takes, so most jobs need one step fewer per tool.
- One answer from a tool is kept shorter, and she can read only the settings a question is about instead of a whole app's.
- Linda runs on Janus b0872add. What she may do, and when she asks you first, is unchanged.

## v0.257.0 — 2027-01-01

**The dashboard closes as smoothly as it opens**

- Menus, the search, questions, forms over a page and the save bar leave with a short movement instead of vanishing.
- A row you changed a price or a stock count on lights up for a moment, and the number of selected rows turns as you tick more.
- Messages that go let the ones under them slide up, a saved message draws its tick, and a new notification bumps its count.
- A tab shows a line under it when you point at it, and a photo you just added settles into its place.

## v0.256.1 — 2027-01-01

**Linda's cost reads right for Grok and Claude**

- The cost under Linda's chat was up to six times too high when Grok 4.6 answered: it was priced as an older Grok, with no discount for text the provider had already read. Older chats show the right figure too.
- Claude models get the same discount. The daily spending limit for Linda now counts these prices as well.

## v0.256.0 — 2027-01-01

**One look on every dashboard page, and a lighter dashboard**

- Every dashboard page now has the same head, the same filter chips, the same fields and labels. Before, only the main lists did; about 130 pages set their own title size, buttons and search box.
- Settings read in plain words: a choice shows as Each parcel, not each_parcel, and field names are no longer in capitals.
- Small movements answer what you do: icons, menus, filters, ticks and the search box. They stop when your system asks for less motion.
- The dashboard opens faster on a first visit: its fonts and icons are cut to what it uses and come from the store itself, and the text editor loads only on a page that has one.
- On a phone, an empty list shows its whole message and buttons no longer run off the screen.
- Draft orders has a Create order button, and the marketing settings page is no longer wider than the window.

## v0.255.0 — 2027-01-01

**Linda falls through to the next AI provider**

- When an AI provider refuses (no credit, a refused key, a rate limit, an outage) or cannot start, the next provider with a key answers the same message. The chat says which one answered, and staff get a notification about the one that failed
- Settings → AI → Janus: every provider with a key stands in by default; the ticked ones are asked first. A provider that failed is asked last for ten minutes, or until its key or model changes
- Linda runs on Claude again: Janus's image lacked the Anthropic package, so no store could use a Claude model for her
- The dashboard's AI buttons and the background agents work with Claude again: they sent a setting the current library and models refuse
- OpenRouter can answer for Linda. Claude 4.5 to 5.6 have their real prices, and the default Claude model is claude-sonnet-5-6 (Anthropic no longer serves Claude 3)
- Chats use fewer tokens: what Linda knows about the store is sent once per session instead of with every message, recaps are shorter, and a long chat starts afresh from 20,000 tokens (was 30,000) unless the store saved its own number
- Janus moves to its newest version, with a fix for Claude 5 models

## v0.254.0 — 2027-01-01

**The dashboard in a Shopify-like frame**

- A dark bar runs over the whole window with the name, the search and your account; the page under it is grey and its cards are white.
- The main button of a page is near-black, links and charts are blue, and red, amber and green still only mean a state.
- The menu's rows are closer together, the page you are on is a white row, and sections still fold open.
- Notices and small notes stand on a clear background, and a shut menu no longer shades the left edge of a phone's screen.

## v0.253.0 — 2026-12-31

**Product photos: arrows beside the picture, and photos that take turns**

- On every store that sells goods, the arrows of the product photo slider stand beside the picture instead of on it, without a circle. The picture is a little smaller where the column has no room to spare. The whole strip beside the picture can be clicked.
- Every click on an arrow counts. The left arrow on the first photo and the right one on the last did nothing; now the photos go round. The next photo is fetched before it is asked for, and turning the phone keeps the photo you were on.
- Hyper: the photos beside the text on a product page change every five seconds, each fading into the next. They wait while the mouse rests on one, have a pause button, and stand still for a visitor whose device asks for less movement.
- Hyper: journal articles and the journal list are wider.
- Linda now says the right size limit for a 3D model sent inside a message (1.8 MB); a larger file goes by its address.

## v0.252.0 — 2026-12-28

**Products can be seen in 3D**

- A product can carry a 3D model. Its page then shows a "View in 3D" button under the photos: a large window where a shopper turns the product, comes closer and looks at it from the front, the side, the back or above.
- On a phone that can do it, "See it in your room" places the product in the room through the camera, at its real size. The room view and a note under the 3D view are settings of the 3D view app.
- Add the model (one .glb file) on the product's edit page, or ask Linda. A file that is not a whole model is refused with the reason, and the product keeps the model it had.
- The viewer is fetched only when a shopper presses the button, so product pages open as fast as before.
- On the dashboard's upload cards, a long file name stays inside its tile.

## v0.251.0 — 2026-12-28

**The dashboard has smaller type and more room between things**

- Text across the dashboard is a little smaller, and the space between cards, rows, fields and buttons is about 40% larger. Labels never go below a readable size, and a form field on a phone keeps its 16px so the phone does not zoom in.
- One number (`--air` in shell.css) now sets that space for the whole dashboard, the apps' own pages included, so it can be opened or closed in one place.
- On a phone, a help bubble opens inside the screen. It made Settings → General scroll sideways.

## v0.250.1 — 2026-12-28

**Product pages fit the phone they are on**

- On a phone, the product pages of the Hyper, Irving Survival and Supernatural themes were wider than the screen: the photo, the price and Add to cart could run off the side. They fit now.
- Supernatural's product list fits a phone too, whatever the length of its category names.
- The comparison under a product no longer widens the page when a product has nothing to show in a row.

## v0.250.0 — 2026-12-28

**A smaller, handier dashboard that shows what changed**

- Type, buttons and rows are a little smaller, so more fits on a screen; nothing went below a readable size.
- Change a price or a stock count right in the Products list: click the number, type, press Enter. The arrow keys go on to the next row and Undo waits a few seconds. If someone changed it meanwhile, you are told and nothing is overwritten.
- Products now has a Stock column, coloured when little or nothing is left.
- The home page shows what is in your newest orders with a Ship button beside each, your best sellers and where your visits came from.
- New in the top bar starts an order, a product, a discount code, a campaign or a page from anywhere.
- Movement that says something: figures roll to their new value, the mark in the menu and under the tabs slides to where you went, and the sales bars rise when the range changes. It all stands still if your device asks for less movement.
- Linda's list of best sellers no longer counts orders that were never paid.

## v0.249.0 — 2026-12-28

**Product pages that answer a buyer's questions**

- A product page can show its specifications in a table, what is in the box and what the product needs where it goes. All three are lists you fill in as custom fields.
- New under Settings: the first few specifications beside the price, a drawing of the product to scale beside a person or a sheet of paper, and a comparison with the closest products of the same kind. All three start switched off.
- The Hyper theme sets a long description out in parts beside the photos, with a small menu of the page's sections and questions that open on a click. It speaks of a quote only in a shop that sells by quote.
- Linda and outside tools can write a product's whole list of specifications in one go.
- On a phone the support chat button no longer covers Add to cart in the bar at the bottom.

## v0.248.1 — 2026-12-27

**Hyper: the home page shows each product whole**

- The cards under "Everything for a recovery room" show the whole chamber or device. Their pictures were cut at the top and bottom.
- On a wide screen the three chamber lines fill the first row and the other four sit under them, with no empty place.

## v0.248.0 — 2026-12-27

**The bell says when something fails, and a daily summary by email**

- The bell now tells staff when something needs them: a payment that arrived late or twice, a held card that could not be charged, a refund the provider did not pay back, a shipping label to check, an email or webhook that was given up, a failed backup and problems found by the nightly check. Declined cards share one notification with a count.
- New: a daily summary by email with yesterday's sales and visits, what went wrong and what waits for you. It is off until you switch it on under Settings, Notifications, where you also pick the hour and who gets it. No AI writes it.
- Dashboard pages explain a failed save in plain words, and no longer show raw database or server errors. The details stay in the error log.
- A low or sold-out stock notification opens that product. While roles are enforced, staff get only notifications their role may open.
- Store emails no longer run wider than the screen on phones.

## v0.247.0 — 2026-12-27

**Orders in fewer clicks, and the menu folds open again**

- The Orders list has a To ship tab: every order that waits for its parcel, longest first, with how much to send, where to, and a Ship button on the row.
- Tick several orders and Ship… sends them together, each with its own tracking number, or prints all their packing slips at once. An order money was refunded on is left for you to open, so nothing already paid back is sent. Linda can do the same (orders.ship_many), after your yes.
- An order's page has one main button for its next step: a paid order goes straight to its parcel. Arrows walk to the previous and next order of the list you came from, and the customer and their other orders are one click away.
- The refund form fills in what can still go back, in the order's currency; refunds on the order page no longer always say dollars.
- The left menu's sections fold open to their pages again. CRM, Vendors, Sales channels, SEO and Affiliates stay one line each.

## v0.246.0 — 2026-12-27

**The dashboard's new look: bigger, clearer, one accent**

- The whole panel is larger and easier to read: bigger text, clearer page titles, taller buttons and fields, and borders you can see. One accent colour, plum, marks the main button, the page you are on and what is chosen; light and dark mode both follow.
- Home shows what waits for you beside total sales. The day's main job, orders to ship, has its own button. The sales chart follows the days you pick (a bar a day up to a month, then weeks, months or years), and today's bar is outlined because the day is not over.
- Products, Orders and Customers have one main button each; the other actions are under More. Status filters, search, Columns and the order of the list sit on the list itself, and search runs when you press Enter.
- The product list starts with fewer columns (product with its SKU, category, status, price); tick the others under Columns. A row shows Edit, with Archive and Delete in its menu. On a phone each product is a stacked row.
- A section's tabs are words on a line; the ones that do not fit go under More instead of scrolling out of sight. Other apps' numbers above a list are one line each.
- Linda's floating button is a round portrait, so it no longer covers the last column of a list.
- Fixed on the way: the home chart always drew the last 14 days whatever days the figure above it was for; a long period's chart read every order one by one.

## v0.245.0 — 2026-12-27

**The home page starts with what waits for you today**

- Home opens with Today: orders to ship, payments to confirm, cancelled orders whose payment was not given back, returns, chats and mail, follow-ups, quotes, bookings and enquiries, reviews to approve, low stock, shipping labels and webhooks that failed. Each row has its number and opens the list of exactly those; a row leaves once nothing waits.
- Orders can be narrowed to the ones to ship, or to cancelled ones still paid, and the export follows. Payments to confirm now includes bank transfers from the day they are placed.
- Four numbers instead of eight: sales, orders, average order and visits. Each opens its report, and every range is whole days on your store's clock, so sales and visits cover the same days. The Sales page's chart now includes today.
- Sales of the last 14 days as a chart, and the six newest orders. Linda's briefing, what she noticed and the activity list are folded below.
- The setup checklist also asks for your store's name, logo, ways to pay and delivery prices. A store that finished it does not get it back.
- Ask Linda what waits for you today: she reads the same list.
- A review can be kept hidden, so it stops waiting for your decision.

## v0.244.0 — 2026-12-27

**The dashboard menu is the jobs you do: seven entries, nothing folded**

- The left menu is Home, Orders, Products, Customers, Marketing, Content and Analytics, then Settings. It was twelve sections that folded open to about ninety links, the same links the tabs above each page repeat.
- CRM is a tab of Customers, Vendors a tab of Products, and Sales channels, SEO and Affiliates are tabs of Marketing. Each shows its own pages on a second row once you open it. Every page keeps its address, so bookmarks and links still work.
- Linda left the menu and has a button in the top bar, with the count of what waits for you there. Her button on every page is unchanged.
- The built-in Django admin and its sign-in screen are gone everywhere (production never had them), and four texts in the dashboard no longer mention Django.

## v0.243.1 — 2026-12-27

**A page asks the database and the cache less often**

- A storefront or dashboard page ran the same reads several times: the store settings, the SEO settings, the tracking settings, the sales channel, the role mode, the dynamic product blocks. Each is now read once per page. In our test store the home page went from 56 database statements to 34, a category page from 53 to 31, a product page from 154 to 123 and the cart from 27 to 13.
- Reading an app's settings no longer opens and closes a transaction around its one query.
- An event with no webhook listening is no longer packed for sending, the visitor rate limit makes one cache call where it made two, and a GraphQL query's text is parsed once.
- Nothing changes in what a page shows or what a setting does.

## v0.243.0 — 2026-12-26

**Installments beside the price**

- Payments: a product page and the cart can show Stripe's own message about paying in installments (Klarna, Affirm, Afterpay). Stripe writes the figures and the terms and names the lenders switched on in your Stripe account. Off by default: Settings, Payment gateways.
- A product sold by quote shows no such message, and choosing a free edition takes it away.
- Quote requests: a new setting, Show a guide price, puts the price you keep on a product sold by quote on its page and in listings as "Guide price", with the quote form; it still cannot be bought from the cart. Off by default.
- Quote requests: "Products sold by quote" can be set to none, so every product shows its price and a cart button, and the products you marked stay marked for later.
- While a guide price is off, the price stays with the store: llms.txt, the text pages for AI tools, the public API, REST, price filters, wishlists, affiliate widgets, title patterns and the analytics data no longer name it.
- Hyper theme: a product sold by quote says "Price on request", or its guide price, never "Coming soon", and links in a product's description look like links.

## v0.242.0 — 2026-12-26

**Hyper shows its whole range, not only chambers**

- Hyper theme: the home page opens with a card for every product line (chambers, accessories, light panels, PEMF, hydrogen water), each with a picture, and a new section shows how the lines fit into one room at home, in a studio and at a club.
- Hyper theme: Products in the menu opens the lines; the phone menu and the footer list them too. A category with nothing on sale is left out.
- Catalog: a theme can ask for its categories as picture cards (the category's own picture, else one of its products').

## v0.241.0 — 2026-12-26

**Roles can be switched on, and a data export or deletion covers every app**

- Roles: every dashboard screen now names the permission it takes (about 60 asked for none), and the home page, the menu and the search show each person what their role opens. Before, every built-in role but admin was refused the home page once roles were enforced.
- Privacy: a data download and an account deletion now cover 20 more apps (newsletter, CRM, bookings, quotes, draft orders, stock alerts, chats and more). A deletion is all or nothing, cancels subscriptions, and waits while an order is still to be sent or a booking is still to come (GDPR settings: Deletion waits for open orders and bookings).
- Privacy: data filed only under an email address counts once the shopper has confirmed the address, so registering with someone else's address gives no access to it.
- Error reports sent to Sentry no longer carry the visitor's address or the page's query string.
- Fixes: two dashboard cards opened a page their viewer could not open; deleting a live shopping event needed only read permission.

## v0.240.2 — 2026-12-26

**42 library updates**

- Sign-in, payments, GraphQL, error reporting and PDF libraries move to their latest small releases (Dependabot #301). Nothing a merchant or shopper sees changes.
- django-fsm stays below 4 and anthropic below 2, for the reasons written in requirements.txt.

## v0.240.1 — 2026-12-26

**Hyper's banner tells a story with each photo**

- On hyper.aispona.com the third banner photo is centred with the whole chamber in view, at every screen size; before, a wide screen cut off its base. Its headline sits above the chamber and its buttons below.
- Each of the three photos now has its own headline, text and button. When the photo changes, the new headline comes into focus word by word and the photo settles from a slight zoom.
- Marks under the banner show how long each photo stays, switch between them, and can pause it. On a phone a sideways swipe does the same. A visitor who asks for less motion gets a still banner that changes only when they choose.

## v0.240.0 — 2026-12-25

**Journal articles can be linked as translations of each other**

- A page has a new "Translation of" box (and Linda's page tools the same field): name the original article there when each language has an article of its own.
- On a linked article the language button opens the other article instead of the journal, and both articles name each other for search engines.

## v0.239.3 — 2026-12-25

**Hyper: a third banner photo and a footer menu you can edit; store tokens manage menus**

- Hyper's home banner rotates three chamber photos in a 24-second round.
- A menu with the key footer shows in Hyper's footer as a column of links under the menu's name, edited under Content → Menus like the header menu.
- A store token with the content permissions can read and change menus over MCP.

## v0.239.2 — 2026-12-25

**Hyper: compare the three lines and find the one that fits; store tokens can write pages**

- Hyper's home page has a side-by-side comparison of the three chamber lines and a two-question guide that shows the option that suits, with links to it and to the quote form.
- Each Hyper chamber page ends with a note on the accessories sold on their own and a link to them.
- A store token with the content permissions can now create, read and change pages and journal articles over MCP; before, it could only list and publish them.

## v0.239.1 — 2026-12-25

**Hyper: a second chamber photo fades in on the home banner**

- The home banner now alternates between the theme's two chamber photos with a slow fade; visitors who ask for less motion see the first photo only.
- A banner photo chosen in the theme's settings still replaces both.

## v0.239.0 — 2026-12-25

**Checkout shows delivery and the full total before the button**

- The one-page checkout prices delivery for the address it starts from and again whenever the address or the delivery choice changes, so the total above the button is the one charged and the first press places the order.
- The total now also stands right above the button, which on a phone used to come before the summary.
- A form sent with something missing marks the fields and puts the cursor in the first one.
- A shopper who cancels or fails a PayPal payment lands on the page that pays the order they placed, not in the old three-step checkout with an empty cart.

## v0.238.6 — 2026-12-25

**Hardening: limits count the visitor, GraphQL checks every door, host photos are checked**

- The API limiter and the sign-in limits now count each visitor by their own address; a few failed sign-ins no longer block password sign-in for everyone.
- The API limiter lets calls through when its counter store is down, where every API call used to fail, and a made-up token no longer gets an allowance of its own.
- GraphQL's depth, alias and introspection checks apply to every way a query arrives and follow fragments; a request may ask for at most GRAPHQL_MAX_FIELDS fields (2,500).
- Travel stores: a host's cover and gallery uploads are stored only when they are JPG, PNG, WebP or GIF photos up to 10 MB.

## v0.238.5 — 2026-12-25

**Emails that work, and an alert for new orders**

- The review-request email's link now opens the product's reviews. It used to lead to an error page.
- Cart recovery sends one reminder at a time and none for carts left long ago, so switching it on no longer mails old carts three emails at once. A cart that is filled again later is reminded again. A guest's reminder links to their own cart, so it opens on another device.
- Back in stock: someone who asks again after an email is told again at the next restock, and an email that could not be sent is tried again instead of being marked sent.
- The win-back email no longer talks about books on stores that sell something else.
- Staff now see each new order in the bell. A new orders setting, 'Email new orders to', also emails an address you name. Card orders are announced once paid or held, cash-on-delivery and bank-transfer orders when placed.
- The email template editor's tick now reads 'Use this text': while unticked the email is still sent with its default text, as it always was.

## v0.238.4 — 2026-12-24

**Money that adds up: late payments, refund tax, equal refunds, refunded status**

- A card or PayPal payment that succeeds after its order was cancelled no longer marks the order paid. The order stays cancelled and the money is paid back at once; the new payments setting 'A payment that arrives after its order was cancelled' can keep it for you to decide instead. A second payment for an order already paid is noted on its timeline and no longer counts as a second sale.
- A return's refund now includes the tax that was added on top of the returned goods.
- Two refunds of the same amount with no note each move money. Only the same refund sent twice within two minutes is treated as one, and the dashboard says so.
- A refunded order now shows as Partly refunded or Refunded instead of staying Paid. Downloads, reviews and the vendor portal treat a partly refunded order as paid. Orders refunded before this release keep their old status.

## v0.238.3 — 2026-12-24

**Checkout fixes: the cart at sign-in, gift cards, saved addresses**

- A cart filled before signing in is now the shopper's own afterwards; it used to stay on screen and fail at ordering ("Cart not found").
- Gift cards can be used in the checkout every cart links to: the code box is in its order summary, in every theme.
- A signed-in shopper's saved address fills the checkout form, and "Save this info for next time" now keeps the address.
- Croatia and Montenegro: the quick checkout's summary shows item names and the total, and has the promo code box.

## v0.238.2 — 2026-12-24

**A journal article opens only in its own language**

- On a store with two languages, a journal article now opens only under the languages it is written in or translated into. A Serbian article's old English address moves to its /sr/ address for good, and an English article under /sr/ goes to its English address until it is translated. The AMP pages do the same.
- The language switcher works from every page: on a page of the second language, choosing the default one used to reload the same page. On an article that the other language does not have, it opens that language's journal.

## v0.238.1 — 2026-12-24

**Shop search lists exact matches first**

- A product that the meaning-based search adds (it does not hold every word typed) now always comes after every product that does; on Postgres, a partial word match had let such products outrank the real one ("grimms fairy" listed Grimm's Fairy Tales eighth).

## v0.238.0 — 2026-12-24

**Shop search finds every product by its words, accents and all**

- The shop's search now matches every word typed against each product's name, SKU, descriptions, tags, category and variants, and a book's author, publisher and series. It ignores capitals and accents, so "cokolada" finds Čokolada. The best match comes first unless the shopper picks another sort (a new "Best match").
- Fixed: with the AI assistant app off, the search page did not look at product names at all; results were sorted newest first whatever matched best; and a search that found nothing showed featured products.
- GraphQL search and the AI shopping agents' search use the same rule. On Postgres the words are a stored, indexed search vector; they are written for every product after this deploy, and nightly.

## v0.237.1 — 2026-12-24

**Janus updated to its newest version**

- Linda now runs on Janus dde8c83f (18 newer commits). It passed the store's contract and conformance tests before this release.
- What changes for her: several security fixes in Janus (redirect checks on fetched pages, approvals for scheduled jobs and other headless runs, OAuth issuer checks) and steadier scheduled jobs.
- Janus's new curiosity mode and its automatic 'think harder after an error' are off by default and stay off for Linda, so her answers and costs are as before.

## v0.237.0 — 2026-12-24

**AI agents can hand a cart to the shopper**

- The store now answers the Universal Commerce Protocol's cart: an agent makes a cart with create_cart and reads it with get_cart, and /.well-known/ucp says so (dev.ucp.shopping.cart) while agent checkout is on.
- The cart's link (continue_url) puts its products in the shopper's own cart, next to anything already there, and opens the cart page. It works once, and the agent can no longer read the cart after.
- Without a token this needs AI shopping agents switched on, as for the shop tools.

## v0.236.0 — 2026-12-23

**AI shopping agents can read the shop and fill a cart without a token**

- A new setting, AI shopping agents (Settings → Sales channels, off by default), lets an agent search the products the shop sells and read one over /mcp/storefront/v1/, and fill a cart over /mcp/cart/v1/, without an API token.
- Those new shop tools show what a shopper sees: the shopper's price (none when sold by quote), availability and picture, never drafts, SKUs, vendors, stock counts or sales. Checkout and every other tool still need a token.
- Calls are limited per address (30 a minute) or per verified agent (300), both adjustable.

## v0.235.0 — 2026-12-23

**The REST API describes itself, and its lists page by cursor**

- /api/schema/ serves the OpenAPI 3 document of /v1/ (products, categories, orders), built from the viewsets by drf-spectacular, so a client generator reads what the code does.
- A REST list takes ?page_size= (at most 100), and ?cursor= walks it without counting the table; ?page= answers as before.
- CI's API stability check now also holds the REST paths, parameters and fields: one that goes, or a new required parameter, fails the build.

## v0.234.1 — 2026-12-23

**Bookstore: series in reading order, shared books on every author's page**

- A series page lists its books by the number in each position, so Book 2 comes before Book 10 (positions were sorted as text).
- A book whose Author field names several people ("and", "&" or ";") appears on each person's author page, and the authors list, sitemap and menu name each person once. A comma stays part of a name.
- Pages named after the whole field (/author/mark-twain-and-charles-dudley-warner/) still answer with the book.

## v0.234.0 — 2026-12-23

**A headless shop signs shoppers in and keeps carts over GraphQL**

- customerRequestCode and customerVerifyCode sign a shopper in with the store's emailed code and answer with a customer token, sent back as the X-Customer-Token header; customerSignOut ends every one of their tokens. Staff never get one, and an account with a second factor signs in on the store.
- me, myOrders, myAddresses, saveAddress and deleteAddress give a signed-in shopper their own account.
- A cart answers with cartToken: sent back as X-Cart-Token it keeps an anonymous cart without the store's cookie, for adding, reading and checking out, and becomes the shopper's when they sign in with it.
- The storefront's code page and GraphQL check a code by one rule (the lock after five wrong codes, the per-address window). A GraphQL or API request that carries either header, or no session cookie at all, needs no CSRF token; CORS allows both headers.

## v0.233.1 — 2026-12-23

**Linda's chat: tables, Copy, Try again, and it stops jumping**

- Linda's answers show tables as tables, and each answer and code block has a Copy button.
- While you read further up, the chat stays put; a Latest button takes you back to her newest words.
- A reply that fails offers Try again, which sends your same message again.
- The full Linda page and the small Linda window now share one chat script, so a fix to one reaches both.

## v0.233.0 — 2026-12-22

**Browse the whole catalogue over GraphQL**

- GraphQL's new productsConnection lists every product a page at a time, with a total, cursors, and the same filters and sorts as the shop's product list: category with its subcategories, collection, tag, price, attributes, and each app's own filters (the book app's genre, topic, author, format and length).
- The shop's product list and GraphQL now narrow products through one rule (catalog/listing.py), so the two can never offer different filters.

## v0.232.1 — 2026-12-22

**A browser buys under every theme in CI**

- A new CI check, browser-checkout, has Chromium buy a product under each goods theme (dot_books, supernatural_shop, dawnchild, hyper, irving_survival) with the page's own buttons and links, the address typed in and cash on delivery; a script error or a script the checkout's security policy blocks fails it.
- Runs only with MORPHEUS_BROWSER_TESTS=1, so the main suite is unchanged; the CI job fails if the test is skipped.

## v0.232.0 — 2026-12-22

**Bundles**

- Products: a product of the type Bundle now lists what it holds, under In this bundle on its editor: products or variants by SKU or address, and how many of each (up to 20 lines). It sells at its own price.
- A bundle's stock is its contents': an order holds, sells, releases and restocks each product inside it, the cart refuses more bundles than they cover, and the shop page's markup and the shopping feeds say sold out when one of them is.
- The product page lists what is in the bundle under the price, in every theme. Linda reads and sets a bundle's contents (products.bundle, products.set_bundle).

## v0.231.1 — 2026-12-21

**Faster dashboard pages**

- Dashboard: the styles and scripts every dashboard page carried in its own HTML (about 80 KB, 21 KB compressed) are now files the browser keeps, so each click after the first downloads less. Nothing on the pages looks or works differently.
- The ChatGPT Shopping overview no longer reads each product's photo, custom fields and book details one product at a time: it was about three times faster on a test store of 88 products, and the gap grows with the catalogue.
- The SEO audit page loads each row's product together with the rows, and the traffic report's new-versus-returning count has the index it needed (196 ms to 4 ms on 3,558 visits).

## v0.231.0 — 2026-12-21

**Every store knows its visitors' countries, without Cloudflare**

- Analytics: a visit's country now comes from Cloudflare where a store is behind it, and otherwise from a free country database (DB-IP's IP to Country Lite) kept on the store's own server. Stores served without Cloudflare (Dawnchild, and any self-hosted store) used to show every visit as "Not known". Visitors' addresses are only looked up in memory and never sent anywhere; only the two-letter country is kept, as before.
- The same answer serves the rule that limits where a book may be sold and the markets app, so the three always agree.
- The image downloads the database when it is built, and it is refreshed in place twice a month; a download that does not read never replaces the file in use. manage.py update_geoip fetches it by hand. The Countries reports carry the database's credit line, as its licence asks.

## v0.230.5 — 2026-12-21

**One button selects every token permission; switching Marketplace off takes its landing page too**

- API tokens: the permissions form has a Select all permissions button at the top that ticks full access on MCP and GraphQL, every scope and every protected tool, and a Clear all beside it. Nothing changes until you save.
- Marketplace: the storefront's marketplace landing page (/marketplace/) now goes away with the app, so a store that switches Marketplace off no longer shows "a marketplace of independent suppliers". The dot_books theme's footer shows its Marketplace and Sell with us links only while Marketplace is on, and Become an affiliate only while Affiliates is on.

## v0.230.4 — 2026-12-21

**Product pages: the picture arrows move only the pictures**

- Product galleries, on every theme: a click on an arrow or a thumbnail used to scroll the whole page too whenever the top of the picture was above the screen, so the arrow moved out from under the pointer and the next click could miss it. On a phone, where a picture is nearly as tall as the screen, that happened on most clicks. The arrows now move the pictures alone.

## v0.230.3 — 2026-12-20

**Hyper: a fuller home page**

- Hyper: the home page gains the sections the maker's own page has. Who makes the chambers: Olive Oxygen, with its figures (ten years, an 8,000 m² factory, more than 100 countries, more than 2,500 facilities), marked as the maker's. Tested before it ships: a hundred pressure cycles, welded seams, 18 mm safety glass, and the CE, PED, ISO and UKCA certifications the maker lists. A fourth audience (sports clubs and gyms), a fourth custom-build option (size and layout), and seven questions buyers ask.
- As before, the copy makes no health claim: the maker's claims about healing and body chemistry are left out, and the pressure question points to the buyer's doctor.

## v0.230.2 — 2026-12-20

**Hyper: the menu says Products**

- Hyper: the header, the phone menu and the footer name the catalogue "Products" instead of "Chambers", since the store sells accessories, panels and other equipment beside its chambers. The footer's link reads "All products", and so does the button on an empty product list.

## v0.230.1 — 2026-12-20

**Hyper: small animations on the storefront**

- Hyper: the home banner's words rise in one after another and its photo settles from a slight zoom; each group of cards (who it is for, the chamber lines, the range, what is inside, custom builds, the steps, the journal) appears in a short stagger as it scrolls in, and so do the About page's rows.
- Hyper: cards lift a little under the pointer, a chamber line's pressure badge fills, arrows nudge forward, menu links grow an underline, buttons lift and settle when pressed, and the header gains a soft shadow once the page scrolls. A figure in the facts band that starts with a number counts up to it once.
- Quote requests: the dialog fades and rises in when it opens, on every theme.
- None of it runs for a visitor who asks their device for less motion, and nothing is hidden from a browser without scripts.

## v0.230.0 — 2026-12-20

**The quote form opens in a dialog, Hyper's home page shows the range, and the staff bar edits more pages**

- Quote requests: a new setting, Where the quote form is, puts the form in a dialog. A button under the price opens it, and so does any "Request a quote" link the theme marks; the dialog lets the visitor pick the product, so it works from every page. Left on theme, the theme decides: Hyper asks for the dialog, every other theme keeps the form under the price. The form is also a page of its own at /quote-request/ for a browser without scripts.
- Hyper: the home page now shows who the chambers are for, the three chamber lines with their pressure grades and features, what is inside, and custom builds; section headings carry a small label and the bands alternate. The About page says what the store sells, how it chooses with the buyer, and that it gives no medical advice.
- Staff bar: a page that shows no single record now names where to edit it. The product list leads to Products, the journal to its articles, and the home, about, contact, delivery and returns pages to the theme's settings.
- API tokens: the approved protected tools list has Approve all and Clear all buttons.

## v0.229.2 — 2026-12-20

**A store switched to another theme serves that theme's files**

- The server image now collects every theme's static files when it is built, not only the theme active during the build. A store switched to another theme afterwards (hyper.aispona.com to Hyper) asked for files the image never had, so Hyper's banner photo answered 404.

## v0.229.1 — 2026-12-20

**Hyper's home banner shows a photo behind the words**

- The Hyper theme's home banner is now a full-width photo with the headline and buttons on top of it, darkened on the side the words sit. It ships with a photo of two chambers in a bright room; the theme setting for the banner photo replaces it with one from the media library.

## v0.229.0 — 2026-12-20

**The Hyper theme, and product specifications**

- A new theme, Hyper, for a shop that sells hyperbaric chambers by quote: white, cool grey and navy with one oxygen blue, a home page with a banner, a choice by use, featured chambers, a facts band and how buying works, and its own product, listing, about and contact pages. Its copy makes no health claim, and it calls no font host.
- Theme settings: the banner's headline, text and image, up to four facts (an empty one is not shown) and a WhatsApp number for the header and footer (empty hides it).
- Any product can now have specifications: custom fields under the namespace specs. The product page shows them as a table in every theme, and cards show the first two.
- No store uses Hyper yet; switching hyper.aispona.com to it is a separate step.

## v0.228.0 — 2026-12-20

**Quote requests: products sold by quote, and a form that turns a request into a draft quote**

- A product marked Sold by quote shows Price on request in every theme, with no price, cart button, offer in search-engine data or row in any shopping feed, and no cart or checkout takes it.
- Its page carries a short form; each request becomes a draft quote to price and send, a lead in Contacts, an email to the store and a note to the visitor.
- Quote requests is a new tab under Orders; a product's editor has a Sold by quote card; Linda can list and close requests and mark products.
- The API's Product has soldByQuote, and adding one to a cart answers SOLD_BY_QUOTE.

## v0.227.0 — 2026-12-16

**Products with variants and photos by CSV, and variants from options**

- New on a product's Variants card: From options. Enter sizes, colours and so on, and every combination becomes a variant with its own SKU, price and stock. Shoppers can filter by them. Coming back later makes only the missing ones.
- A CSV file can now carry a product's variants and photos: repeat the product's slug for each variant, and put photo addresses in image_url. The download has the same columns, so it can be changed and brought back in.
- Fixed: a blank cell, or a column missing from the file, now leaves what the product has. Before, a file with only prices blanked descriptions and turned live products back into drafts. To empty a field, use the product's page.
- Fixed: a price that cannot be read is an error instead of 0, and prices without a currency use the product's or the store's, not US dollars. A product with a mistake is left out whole and the page says why.
- The CSV page reads files saved by Excel with semicolons, names columns it does not know, and lists recent imports with their problems.
- Linda can make a product's variants from options, with your approval.

## v0.226.1 — 2026-12-16

**Every order carries a delivery price**

- Fixed: an order sent through the API without a delivery choice, or with a country the store could not read, went through with free delivery. Where your store has shipping rates, such an order is now refused with the reason, and the cart is kept.
- AI shopping agents now see the same delivery choices and prices as your checkout, and their total includes delivery.
- A country written out in an API order, such as United Kingdom, is now read as its code for shipping and tax.

## v0.226.0 — 2026-12-16

**Parcels: real sizes, customs forms and live rates**

- Give a product its size, country of origin and HS code on its page, by CSV or by asking Linda. An edition can have its own size.
- Carriers are told the parcel's real size instead of a 10 cm cube. Set your usual box for products without a size.
- A label for a parcel that crosses a customs border carries its customs declaration. Enter who signs it, and defaults for origin and HS code, on the Shipping page.
- An order that crosses a customs border lists what to declare on its page, also when you fill the form in by hand.
- Fixed: live Shippo and EasyPost rates were never shown at checkout, because the buyer's address never reached the carrier. A live rate can have your own price for when the carrier gives none.
- Fixed: a download in the same cart no longer adds weight to the parcel.
- The one-page checkout shows the delivery price for the address before it places the order, and the last step says so when that price has changed.
- Fixed: an order is refused when its delivery choice can no longer be priced. It used to go through with free delivery.
- Fixed: delivery prices set for one state or province were offered at checkout and then left out of the total.
- New and off: a line under the shipping choices saying that import charges may be due.

## v0.225.0 — 2026-12-16

**Products: copy, change many at once, publish on a date**

- Duplicate a product from its page. The copy is a draft with its own photos, and takes no stock, SKU or barcode.
- Change many products at once: tick them in the list, choose Edit…, and move their prices by a percentage, add or remove tags, or change their categories. If the prices moved while the form was open, nothing is changed, so a double click never counts twice.
- Give a draft a date and time, and it publishes itself.
- Your reply to a review now shows under the review on the product page. Replies you saved before are kept and show too.
- Fixed: the category fields were missing on the second product opened in one visit to the dashboard, until the page was reloaded.
- Linda can duplicate a product; with your approval she changes many at once, schedules a draft and replies to a review.

## v0.224.0 — 2026-12-16

**Linda uses far fewer tokens, on the newest Janus**

- Everyday questions (orders, sales, products, stock, customers) take Linda two steps instead of four: she no longer looks up the tools she needs most.
- Lists from the store reach her in a compact form: a list of 50 products takes about half the tokens, and names in Cyrillic or with č, ž and š no longer cost extra.
- A long chat starts afresh with a recap once every step of it gets expensive, never while a change waits for your yes. Set the size, or switch it off, under Settings → AI → Janus (Start a chat afresh above).
- Janus, the engine behind Linda, moves to its newest version (49 changes, mostly clean-up and fixes for calls that hang). The version before stays as the fallback.

## v0.223.0 — 2026-12-15

**Quotes, and companies that pay later**

- Quotes (Orders → Quotes): write one, email it, and the customer accepts it as an order at the quoted total. Off until you switch it on in the B2B settings.
- Companies (Customers → Companies): see who buys for each company, what it owes and which orders are overdue.
- Payment terms: an approved company orders now and pays within 15 to 90 days, up to its credit limit. Only a signed-in buyer with a confirmed email can use them. Off until you switch them on.
- Bulk reorder follows the cart's own rules: stock, currency, where a product may be sold and what is for sale. A refused row says why.
- Linda writes and sends quotes and sets payment terms. Sending and terms need your approval.
- A confirmed email address is now remembered when someone signs in with an emailed code.

## v0.222.0 — 2026-12-15

**Every page shows the price the customer pays**

- A signed-in customer now sees the price they will be charged on every page: product pages, cards, search, the home page, the wishlist and the recently viewed shelf. Some of them showed the public price while the cart charged another.
- Price lists work. Put a company on a list with the customers who buy for it, set prices by SKU, and choose in the B2B app's settings whether its people pay the lower of the two prices or always the agreed one. It is off until you choose, so nothing changes on its own.
- An agreed price comes after every other price rule, so automatic pricing never changes it. Feeds and search engines always get the public price.
- A cart filled before signing in takes the customer's own prices when they sign in.
- Linda reads price lists and, with your approval, sets a price or puts a company on a list.
- Fixed: "You might also like" was remembered per product for 30 minutes, so a customer's own price, or the other language's text, could have shown to the next visitor. A product sold in several editions now shows its price there.

## v0.221.0 — 2026-12-15

**Search finds everything in the dashboard**

- Cmd+K (the box at the top of the dashboard) now searches every part of it. New in the results: reviews, payments, subscriptions, refunds, campaigns, newsletter subscribers, deals, tasks, customer notes, content blocks, forms, custom fields, product videos, web stories, translations, affiliate links and payouts, vendor applications and payouts, 404s, tracked keywords, webhook deliveries, notifications, your Linda chats, automations, reports, errors and the audit log. Travel stores also find bookings, stays, enquiries, places, hotels and events.
- It reads inside things: a product's description, an order's notes, items, phone and tracking number, a page's text, an email's body. The result quotes the passage.
- It finds settings it used to miss: the store's own (email server, permalinks), the theme's and the AI page's.
- Type "new coupon" or "new page" to open the form. "More in Products" lists up to 50 results of one group, and the last rows ask Linda or search the shop with your words.
- A slow answer to an earlier word no longer replaces the newer one, letters match with or without accents, and staff see only what their role may open once roles are enforced.
- Fixed: the subscriptions page showed a blank status, and the reviews list now shows each review's title.

## v0.220.0 — 2026-12-15

**Give staff their roles**

- Roles & users (Settings → Team & security) gives a staff member a role or takes it away, for the whole store or one channel. Until now that needed a developer.
- You can write roles of your own by ticking what each may see and change. Nobody can give a role that can do more than they can.
- Before you switch roles on, the page lists what each person did in the last seven days that their role does not allow, and who has no role yet. Switching on is refused while someone has none, unless you accept it.
- Only the owner or a store-wide Admin can change how roles are enforced, including from the settings form. Once roles are on, an app's settings need permission to change the system.

## v0.219.0 — 2026-12-15

**Webhooks retry for two days, and a repeated API request runs once**

- A webhook the other system does not accept is sent again for about two days (1 minute, 5 minutes, 30 minutes, then hours), where it used to give up after about a minute. The waits are a setting of the Webhooks app.
- The delivery log filters by endpoint, event and status, and sends one or every failed delivery again; a delivery marked dead had no Replay button. Linda does the same with webhooks.replay.
- An event name that does not exist is refused with the closest real one, instead of being saved and never heard from. Each webhook also carries a signature that covers the time, so a receiver can refuse an old copy; the existing signature is unchanged.
- An API client can send an Idempotency-Key with a write to /graphql/ or /v1/ and repeat it safely: the first answer comes back and nothing runs twice.
- An API key is judged by its own scopes on /graphql/, and one with read:orders can list /v1/orders/, which refused every key.
- The build fails when a GraphQL field, type or argument that clients use goes or changes. The headless and webhook guides named addresses, mutations and events that never existed; they are corrected and tested.

## v0.218.1 — 2026-12-15

**Store policies show the right currency, and no phone number**

- The currency in llms.txt and agents.md is the one the store's products are priced in. It came from a setting that starts as USD, so a euro store said it sold in dollars.
- The support phone from Settings is no longer listed there: it is kept for invoices and legal pages.

## v0.218.0 — 2026-12-15

**AI assistants can read the store's policies**

- llms.txt and agents.md now end with a Store policies section: contact, currency, the return window and who pays return postage, the countries the store ships to and how many days delivery takes, the payment methods offered and whether a guest can check out.
- Each line comes from the settings of the app that owns it, and a line whose setting is empty is left out, so a store never publishes a default as its policy. Linda reads the same list with store.facts.
- The agent checkout manifest no longer claims an agent can pay while agent payments are switched off.

## v0.217.0 — 2026-12-15

**Customers can cancel or pause their own membership**

- A store can let customers cancel, pause and resume their membership from the membership page (Settings, Subscription billing; off by default). A cancellation ends at the end of the paid period, or at once if the store chooses.
- Linda's pause, resume and cancel now reach Stripe before the store records the change. They used to change only the store's copy, so a member Linda cancelled went on being billed.
- Every door goes through one path and fires subscription.cancelled, subscription.paused or subscription.resumed once the change is made.
- The roadmap of what is still missing is in docs/plans/completion-roadmap-2026-12.md.

## v0.216.0 — 2026-12-13

**A dashboard where everything is where you would look for it**

- Tracking is now a tab of Analytics, Warehouses sit beside Stock under Products, and Translations are under Content. They were cards in Settings.
- Settings has two new pages: Products (catalogue, books, audiobooks, downloads, product safety and reviews) and SEO & analytics. Turnstile moved to Team & security, Marketing is now Customers & marketing, and the menu says Sales channels like Settings does. No page address changed and no setting was lost.
- Every breadcrumb now starts where the left menu has the page. Many pages wrote their own and named another place.
- The breadcrumb, the tabs and the menu's first entry share one line, and the menu scrolls to the page you are on.

## v0.215.0 — 2026-12-13

**More control over how Linda works**

- Six new settings for Linda under Settings → AI → Janus, taken from Janus desktop: how she writes (standard, brief, detailed, friendly or formal), how often she asks the model again after an error, the model's context window, when a long chat is summarised, and how much room she has for notes about the store and about each person. Until you change one, she works as before.
- Linda's full page now names the mode picked in her small window, such as Sales, and a click goes back to General. Before, she had fewer tools there without saying so.

## v0.214.2 — 2026-12-12

**Linda runs on the newest Janus**

- Janus, the engine behind Linda, moves from 7 November's build to 12 December's (141 changes). It passed the compatibility checks and the end-to-end suite first; what is new and optional in it stays off.
- When a stored conversation session is gone, Linda starts a fresh one again: newer Janus words that message differently, and she would have answered with an error.

## v0.214.1 — 2026-12-11

**Google's tag no longer files security reports**

- The shop's report-only security policy names the addresses Google's tag loads from and sends to, so a store with GA4 or a GTM container no longer files a violation report on every page view.

## v0.214.0 — 2026-12-09

**The shop's staff bar edits any page and checks its SEO**

- Signed in as staff, the top bar on every shop page links the editor of what the page shows: a product, category, collection, page, vendor or booking listing.
- An SEO menu beside it says whether the page is in good shape for search: its title and description lengths, whether it may be indexed, its canonical address, structured data and share image, with links to the page's editor, the SEO inspector and the structured data editor.
- Fixed: switching the support chat's email settings now reaches every web worker within 30 seconds; until now the shop asked for an email only after the next deploy.

## v0.213.0 — 2026-12-09

**Support chat and Linda reach people by email**

- The support chat can ask for an email before the first message (CRM settings, off by default). A signed-in shopper is never asked.
- A chat reply the shopper has not seen can be emailed to them after the minutes you choose (CRM settings, off by default). With a mailbox connected in the inbox, the email comes from it and the shopper's answer by email comes back into the chat; the link in the email reopens the chat on the shop.
- Linda's answer can be emailed to you when you left before seeing it (Settings → AI → Janus, off by default). Automations are not emailed.

## v0.212.1 — 2026-12-08

**Staff accounts are better protected**

- The email of a staff account, and whether it is verified, can be changed only by an owner or by the person whose account it is.
- While staff roles are enforced, adding or changing contacts, addresses and collections needs a role that may write them. Viewing a contact or a collection needs only a role that may read them.
- When someone's first single sign-on turns their shop account into a staff account, its old password, open sessions and other linked sign-ins stop working.

## v0.212.0 — 2026-12-08

**Linda keeps your shelves, customers, pages and menus**

- Categories and collections: Linda creates and changes them, fills a collection with products, hides one, and uses a picture from your media.
- Customers: she adds one, and changes their details and addresses. She cannot change the email they sign in with or their marketing choice, and never deletes anyone.
- Pages and menus: she copies a page, sets its publishing date, cover and journal details, and adds, moves or removes menu items.
- Coupons: she renames or deletes a code.
- Fixed: looking up a customer showed their addresses to Linda without the street.

## v0.211.0 — 2026-12-08

**Linda can do more of the store's everyday work**

- Returns: Linda reads a return, approves, turns down or closes it as a refund, store credit or exchange. She asks first and keeps to your refund cap.
- Draft orders: she starts one, adds and removes goods, and cancels it. New drafts use your store's currency instead of dollars.
- Orders, gift cards, reviews and vendors: she marks an order paid, saves tracking, switches a gift card off and on, hides a review, decides vendor applications, sets a commission and records a payout.
- She answers questions about your survey results, data requests and cookie choices.
- Fixed: a return approved on a store that does not sell in dollars was refunded in dollars on paper, and store credit for a return could be more than was left of the order.

## v0.210.0 — 2026-12-08

**Vendors are paid for what was paid**

- Marketplace: a vendor is now owed their share once the order is paid, not when it is placed. Cancelling takes it back, a refund takes back its part, and a return costs only the vendor whose goods came back.
- Marking a payout as paid now always takes it off the vendor's balance, once. The button on a single payout used to leave the balance as it was.
- The commission shown on a vendor's page is the one used for new orders: it used to have no effect. Vendors with no rate of their own now pay your default commission.
- Vendor orders and balances work on stores that sell in euros.
- New: each vendor's page shows their balance history, and Recheck balances on Payout accounts corrects balances from before this release. Linda can show balances and recheck them too.

## v0.209.0 — 2026-12-08

**Larger modals that do more**

- Forms that open over a list are now as large as they need to be: small for a few fields, most of the window for a long form. A long form's cards sit side by side and its parts are listed on the left.
- Save and Cancel stay at the bottom of the window, with a note while something is unsaved and a choice of what to do after saving: close, keep it open, go to the next one or add another. Your choice is remembered.
- Step through a list without closing: previous and next buttons, or Alt+Up and Alt+Down. Cmd+S or Ctrl+S saves.
- Coupons, promotions, markets, workflows, menus and index rules open over their lists too.

## v0.208.0 — 2026-12-07

**Forms open over the list**

- Small forms open in a window over the page you are on, and saving brings you back to the refreshed list: orders (create, ship, refund), addresses, categories, collections, book taxonomies, gift cards, vendors, emails, webhooks, metafields and signup popups.
- Shipping, tax, warehouses, redirects, keywords, mail accounts, DNS records, plans and affiliate creatives now show the list first; the form opens from an Add button.
- Closing a window with unsaved changes asks first, errors show inside it, and on a phone it fills the screen. Ctrl or Cmd click still opens the form on its own page.

## v0.207.1 — 2026-12-07

**Libraries brought up to date**

- Django 6.1.4, which fixes seven security issues, and new versions of the encryption, GraphQL, PDF, AI and monitoring libraries.

## v0.207.0 — 2026-12-07

**A dashboard that answers you**

- Pages, buttons and menu links show when they are working: the progress line at the top, which never appeared before, now does.
- Menu sections and folding panels open and close smoothly, charts draw themselves in, and bars slide into place. All of it stops if your computer is set to reduce motion.
- When a save is refused, the field is marked in red with the reason, the page goes to it, and your changes stay marked as unsaved. Saving from the bottom of a long page now says it saved.
- In product, order and customer lists, hold Shift and click to select several rows at once. Selected rows are tinted, and a shade shows when a wide table has more columns.
- Error messages stay long enough to read; point at any message to keep it.

## v0.206.0 — 2026-12-07

**Traffic you can see, and stories you control**

- The Traffic page now has a chart of visits, visitors, pageviews or sales, day by day (hour by hour for today) against the period before. Point at it, or use the arrow keys, to read a day.
- It also shows where visits came from, countries and devices as bars, the most viewed pages with how long people stayed and how far they scrolled, and new and returning visitors. Time on page starts counting from this release.
- Visits are counted more truly: closing a tab an hour later no longer counts as another visit. The Visitors tile now counts each person once in the period.
- Real-time shows pageviews minute by minute.
- The product editor has a Web story card: show or hide that product's story, keep it out of search, leave pages out and change their wording. Edit panels opens the product's story panels.
- Linda can read the traffic report, and switch a product's story and its pages.

## v0.205.1 — 2026-12-07

**Web Stories owns all of its code**

- Everything about the automatic product stories now belongs to the Web Stories app: the card on product and experience pages, the sitemap entries and the stories themselves. Shoppers see no change.
- Switching Web Stories off now also removes the Stories link from the dot books footer, which used to lead to a missing page.
- Security: the dashboard's Real-time page now shows visitors' events strictly as text. Before, a crafted event sent to the store could have run a script in the browser of a staff member who had that page open.

## v0.205.0 — 2026-12-06

**A book is sold only where it may be**

- Each book can now say where it may be sold, because public domain differs from country to country: everywhere, only in the countries you list, or everywhere except them. Set it on the Book details card. A book with no rule is sold everywhere, as before.
- Suggest works the countries out from the year the book was first published and the years its author, translator and illustrator died. Enter a death year once on the author's page, then apply the suggestion to many books from the product list's new Sold in column. It is a suggestion, not legal advice.
- A restricted book is still shown everywhere, and its page says where it is sold. The cart and checkout refuse it elsewhere: a parcel by where it goes, a download by the country the buyer gives and the one they connect from.
- Linda can list books to review, set where a book is sold, record authors' death years and apply the suggestions, each change with your yes.

## v0.204.3 — 2026-12-05

**Nothing on the right of a dashboard page covers a button**

- Linda's button rises above the unsaved-changes bar. It sat on the bar's Save button, on a computer and on a phone, so a click in the middle of Save opened Linda.
- On a phone, a page's buttons drop below its title. Fifty apps' title rows could not wrap, and the product editor squeezed a product's name into a column one word wide.
- A page's help is a question mark in the top bar, where a Settings gear was. It took a line of its own above every page; Settings is still in the sidebar and the account menu.
- The account button shows the name part of your email when your account has no name, instead of the address cut off.

## v0.204.2 — 2026-12-04

**The dashboard answers faster, and a page opened from the menu works without a reload**

- Pages are built faster on the server: on a test store, dashboard pages took a quarter to a half less time (the product editor 86 ms instead of 199 ms) and shop pages a third to three fifths less. The templates pages are made from are now kept ready in memory; before, each visit read and compiled them from disk again.
- The product editor and the category and collection editors set up their side cards once, not once per card. Every dashboard page reads the store settings, the market and the notification count once, not several times.
- A page opened from the menu or a link now works without a reload: the text editor (it did not load), the bulk-action bar on the order, product and customer lists, the unsaved-changes bar and the forms that save in place.
- The same parts work on a page the Back button brings back, and so do its image uploads and the unsaved-changes bar's Discard and Save buttons.

## v0.204.1 — 2026-12-04

**Dashboard menus no longer cover one another, and a tidier sidebar**

- One menu opens at a time: opening notifications, your account menu, a row's actions, the date range or Columns closes whichever was open, and a click outside or Escape closes it. Before, each opened over the others and Columns never closed on its own.
- A menu near the bottom of the window opens upward and stays inside the window, and every menu sits above Linda's button. A list's last rows leave room for that button.
- Menus on a page reached through the sidebar work at once; before, a row's actions only opened after a reload.
- On a phone, the menu drawer sat under its own dimmed backdrop, so tapping a link in it only closed it. It now sits on top, its close button no longer peeks in at the left edge while it is shut, and Linda's button steps aside while it is open.
- The sidebar: a section's pages hang off a thin line with the current page marked on it, narrowed to icons it names the icon you point at, and the version moved out of the sidebar's header into your account menu, where it fits on one line.

## v0.204.0 — 2026-12-04

**Linda sends far fewer tokens with each message**

- Linda looks up the store tool she needs by default (Settings → AI → Janus, "How Linda gets her store tools"). Sent with every step, the tools' descriptions were most of each model call: a "hi" on Montenegro took 42,003 tokens with them and 8,522 without. A store that chose "All at once" keeps it; dotbooks and Montenegro had already switched to looking up.
- Morpheus's architecture notes, app guide, API reference and old release notes go with a message only in Developer mode. Every message in every mode carried four passages from them, a "hi" too: about 1,100 tokens, kept in the chat and sent again with each later step.

## v0.203.4 — 2026-12-01

**Linda's chat shows cached tokens and DeepSeek's real prices**

- The chat says how many of a turn's and a conversation's tokens came from the AI provider's cache, for example "132.3k tokens (85.9k from cache)". They count in the total but cost far less. Janus reports them for each model call (`cache_read_tokens`), and Linda's replies and runs keep them in a new `cached_tokens` column.
- Cost estimates price fresh input, cached input and output apart. `deepseek-v4-pro` now carries DeepSeek's published peak price per million tokens: $1.32 fresh, $0.044 cached, $3.96 output. Off-peak is half, and the estimate keeps the peak price. It was a guessed flat $0.55 in and $2.19 out. The daily spend cap, Observability and Settings → AI use the same figures.
- Settings → AI's usage card counted every Linda turn twice, once for her reply and once for her run. It counts each turn once.

## v0.203.3 — 2026-11-30

**Libraries brought up to date**

- Forty-nine of the libraries the stores run on move to their current releases, among them Django 6.1.3, Celery 5.7, Stripe's library 17, Sentry's 3, gunicorn 27 and pypdf 7. The three open Dependabot requests are folded into this one: their own lock files could not be installed.
- Error reporting keeps working on Sentry's new library, which refuses three of the options Morpheus passed: a store with Sentry switched on would have booted with reporting silently off. It still sends no personal data, request bodies, cookies, query text or GraphQL variables, and log lines go as breadcrumbs, never as Sentry logs.
- Two libraries stay where they are, each with its reason beside it in requirements.txt and Dependabot told to leave them: django-fsm 5 changed licence (AGPL) and now sets an order's new status before its transition runs, so order history would record the wrong previous status; Anthropic's library 2 no longer takes a temperature and sends its key another way, so both Claude calls would fail.
- The new babel renames two currencies (the Kyrgyz som and CNX), so the money fields of sixteen apps get a migration that changes only the names in their choice lists; on Postgres it runs no SQL. django-taggit 7 adds one of its own that changes no table either.

## v0.203.2 — 2026-11-30

**Journal pictures are wider than the text on every store**

- A large picture in a journal article now shows a little wider than the text on every store. The width a post's own text gave its pictures (dotbooks) and the themes' own picture rule (Montenegro, Croatia) kept them at the text's width, so v0.203.1 widened almost none. A picture is never shown wider than its own size, and one under 800 px keeps the theme's size.
- The journal list serves smaller copies of a post's picture also when the post names it by the store's full address, as Supernatural's posts do. It served the original file, and the list moved as each one loaded.

## v0.203.1 — 2026-11-30

**Journal pictures open larger, and the journal list shows them**

- A picture in a journal article is now a little wider than the text and centred on it, in every theme. Clicking it, or pressing Enter on it, opens it full size over the page; a click or Escape closes it. A picture that is a link keeps its link.
- The journal list shows each post's picture above its title, linked to the post: the cover set on the post, else the first picture in its text. A post without one looks as before. The list serves smaller copies of each picture, keeps its shape (a panorama stays a panorama) and crops only a tall one at the height of the card.
- Dawnchild: the Trade links in the header, on the home page and on the about page appear only once a published page with the address trade exists. They pointed at a page the store did not have, which answered 404.
- With the SEO app switched off, pictures the shop serves as resized copies (product cards, menus, the journal list) show their original file. The copies are the SEO app's, so those pictures used to show nothing.

## v0.203.0 — 2026-11-30

**The SEO app finds broken links and canonicals, and shows Google quick wins**

- The site scan on SEO, Overview now reports links to pages that are not there, also when the link goes through a redirect first, and pages whose canonical names a page of the shop that is missing or redirects. A canonical that leads nowhere takes the page out of Google, with its rich results.
- The SEO card on a product or page no longer saves a canonical that names a missing page of your shop, or one that redirects. It saves everything else and says why. GraphQL upsertSeoMeta refuses such a canonical the same way. A canonical on another site is yours to choose and is never checked.
- Clearing a box in the SEO card now removes the value. A value stored on the product itself, such as an older canonical, used to come back after the save, so it could not be removed from the dashboard.
- Search performance has a Quick wins card: searches you rank for just below the top results, pages on Google's first page that are clicked far less than your other pages at the same positions, and pages losing clicks against the period before. Each is judged against your own numbers, and a list stays empty while there is too little to compare. Linda reads the same lists with seo.opportunities.
- The shop's own checks no longer fill the 404 list or count redirect hits, so both show only what visitors and crawlers reached.

## v0.202.1 — 2026-11-29

**A phone's home screen shows your symbol on a clean background**

- A symbol with a see-through background is now placed on white for a phone's home screen, or on a dark background when the symbol itself is light. iPhones show the see-through parts of a home-screen icon as black, so Montenegro Experience's emblem would have been a dark drawing on black there.
- The browser tab and the installed app keep the symbol as you uploaded it. A symbol with no see-through parts is used as it is.

## v0.202.0 — 2026-11-29

**Your shop's logo, symbol and icons are set in Settings**

- Settings, General has a new group, Logo and icons: upload your logo, a square symbol and a browser icon (PNG, SVG, WebP or JPEG, up to 2 MB). The X takes one off. Until now a logo could not be uploaded on a live store at all.
- Every theme shows them. The logo stands where the shop showed its name, and the symbol where a theme draws a small mark. The two travel themes typed their own monogram, and one theme's menu and footer drew a square whatever was set. With nothing uploaded a shop looks as it did.
- One browser icon per page: the one you upload, else your symbol, else the theme's. The app that makes the shop installable no longer adds the bookshop's icon to every store, and the installed app and a phone's home screen show your symbol.
- Order emails are headed with your logo, or with your shop's name. They said Morpheus.
- Montenegro Experience: the approved logo, emblem and browser icon ship with the store's theme and are taken into its settings by this update. They had been set by hand and the next update removed them from the pages. An image you later remove or replace is never put back.
- Linda can tell you which images are set (store.brand) and set one from your media library after your yes (store.set_brand_image).
- An uploaded SVG is checked: one that holds a script, a link or an embedded file is refused with the reason. Every SVG in your media is now served so that nothing in it can run, and a WebP or AVIF upload is served as the image it is.
- The X on the product placeholder and the default share image now removes them too; it used to be ignored.
- For theme authors: write icons with the brand_icons tag and read STORE_LOGO_URL and STORE_SYMBOL_URL. See MIGRATING.md.

## v0.201.0 — 2026-11-29

**An unpaid order's items can be edited**

- An order nobody has paid and nothing was sent from (cash on delivery, bank transfer, a payment link not yet used) can have its items changed. Edit items on the order's page changes quantities, takes lines off and adds goods by SKU, with an optional new shipping amount and a note for the timeline. Linda does the same with orders.edit_lines, after your yes.
- What the customer agreed stays agreed: a line keeps its price, also for more units of it, and the order keeps its discount in proportion to the goods that stay. Goods added now cost today's price, shipping stays unless you type another amount, and tax is worked out again for the new lines. Promotions and coupons are not run again.
- Stock follows the edit: the order's holds are given back and made again for its new lines. An edit that asks for more than is free is refused and changes nothing.
- Some orders keep their items, and the page says why: a paid order or one whose card is held, one with a parcel, a refund or an exchange, one partly paid with a gift card, points or store credit, one split between vendors, and one a card payment was started for. Only goods sent in a parcel can be changed or added; a download and a promotion's gift stay as they are.
- The customer can be emailed what changed and the new total, with the payment link when the order is paid by link. The orders setting 'Email the customer when their order is edited' (on by default) sets the form's tick.
- Starting an online payment now reads the order's amount again under its lock, so a payment can never be started for an amount an edit has just changed.
- Fixed: an order that was cancelled and then paid late no longer takes its units off the shelf or out of other orders' holds.
- For app authors: new events ORDER_EDIT_BLOCKERS, ORDER_REBUILD_STOCK, ORDER_TAX_QUOTE and ORDER_EDITED, and an edited order files its stock under its number plus #e and the count of its edits. See MIGRATING.md.

## v0.200.1 — 2026-11-29

**dot_books home page: a Newest added rail, and the featured rail is Notable**

- The dot_books home page has a new rail, Newest added: the twelve books added to the shop last, newest first, with a link to the whole list by date. It shows only while the shop has books.
- The rail that was New & notable is now Notable, on the home page, in the mobile menu's built-in list and in the footer.
- The bookshop menu a new store is seeded with, and the name of that rail under merchandising in the dashboard, say Notable too. A store whose menu was made earlier keeps the label it has: rename it under Content, Menus.

## v0.200.0 — 2026-11-28

**An API token cannot script past its scopes, and an update needs its backup**

- An API token is no longer offered run_python. Its script could call every read tool whatever the token's scopes, so a token allowed only system reads could read orders, customers and the shop memory through it. Linda keeps it in Developer mode.
- A staged proposal is approved by a staff member whose role allows the change, while roles are enforced. Two clicks on Approve apply once (the second used to mark an applied proposal as failed), and Reject no longer overwrites a proposal that was already applied.
- A self-update of the platform, an app or a theme stops when the backup taken first fails, and only one runs at a time. It used to note the failed backup and migrate anyway. Backups and restores connect to the database with its TLS settings.
- A product file named by URL (a PDF, a cover, an image) is fetched only from public https addresses, also after a redirect. A redirect to a private address was followed.
- OpenAI's reasoning models (the o-series, GPT-5) work as a provider. They refuse two older request settings, so every call to them failed.
- New setting, off by default: Settings → AI → Memory and knowledge search with the OpenAI key. It searches Linda's shop memory and knowledge base by meaning with the key saved there; each note and search is a small paid request outside the daily spend cap. A note saved while the provider is down is no longer stored in a form that never matches.
- Linda's product translation tool refuses a language the store does not have. A scheduled Linda turn on a store that names no address fails with the reason. An app installed as version 1.0 is no longer offered 1.0.0 as an update.
- Inside: a hook handler registered to run in the background now runs (it never did), the event outbox no longer publishes a row twice when two workers drain it together, and both provider stacks send a chat request through one helper.

## v0.199.0 — 2026-11-27

**What an agent run spends is counted in full, and a tool has one name**

- A Worker run that timed out or failed still records its tokens and its model. It was recorded with neither, so the daily spend cap counted it as free. The thread a timeout leaves behind now writes its last tokens when it ends.
- The summary call of a long run, a run the backup provider answered and the daily briefing are counted toward the spend cap. A run the backup provider answered is priced by that provider's model.
- Approval requests, usage counts and the audit trail name a tool by its registered name (catalog.update_product). They carried the spelling the model answers with (catalog__update_product), so an approved request could never be found.
- The Worker is no longer offered the seven server tools (reading files and logs on the server, disk use, the git log, server facts). They stay Linda's in Developer mode, which is for superusers.
- A spawned Worker is no longer counted against the daily run cap by its own row, and its run says when one of its steps could not be saved.
- Inside: one module saves a run for the agents API and for spawned Workers (core/agents/run_store.py), and the Janus engine file is split into the turn runner and four smaller modules, with no change in behaviour.

## v0.198.0 — 2026-11-27

**Linda finishes a turn you walked away from, and counts all of its cost**

- If you close the page while Linda is working, she still finishes. Her answer is in the chat when you come back, and what it cost is counted.
- Linda works on one message per chat at a time. A second message sent while she is still answering is asked to wait a moment.
- Spend toward your daily cap is counted from the whole conversation, so a turn that was cut off, and a long conversation whose history Janus compressed, are no longer under-counted.
- Janus is stopped at its time limit even when the web worker that started it has been restarted.
- A provider Linda cannot run on is refused with what to do about it (Settings → AI → Janus). Until now she quietly ran on another model.
- Two chats saving their first note of the day no longer lose one of them, and the Janus connection test obeys the AI pause and the spend cap.

## v0.197.0 — 2026-11-27

**Core audit: 38 fixes to approvals, sign-in, caching, the error log, backups and the nightly analyzer**

- Approvals: a change Linda proposes is approved only by your next message. A yes given to something else no longer approves a change you declined, and "yes, but not that one" asks again.
- API tokens can no longer start the Worker, which holds every permission, and an outside agent's turn no longer reads or writes what Linda has learned about the store.
- Caching: on a store that saved Settings → Caching, the cart, checkout and account pages, and any page served to a visitor with a session or consent cookie, are no longer marked public. A sold file is never cached.
- Sign-in: the link followed after an emailed code cannot lead to another site, a malformed forwarded address no longer breaks the sign-in, and a failed sign-in email is logged. While the cache is down, emailed codes are refused instead of unthrottled.
- Addresses the store calls (webhooks, feeds, importers): the safety check can no longer be passed with a backslash in the address.
- Error log: errors are grouped by where they happened (groups re-form once after this release), each is stored once, more kinds of secret are removed, and the public browser-error endpoint is capped.
- Content fill: an AI outage or setup message is never saved as a product's text, and text the model writes there is marked as AI-written.
- Backups and releases: a backup cannot be written into the public media folder or without its database, and the release check catches two more migrations that would break a rollback.
- Nightly improvement run: standing recommendations no longer crowd out new ones, a rejected one stays rejected, it stops calling a provider that is failing and keeps to its token budget.
- Loyalty points are no longer earned while the app is switched off, and an AI provider outage now fails fast after the first retry window.
- Housekeeping: one JSON reader for model replies, one rule for both cache layers, unused code removed. docs/MIGRATING.md lists what an outside app might notice; docs/plans/core-refactor-debug-2026-11.md lists what is still open.

## v0.196.0 — 2026-11-27

**The CRM inbox lists conversations, under a tab per mailbox**

- The inbox shows one row per conversation: its newest message, how many it holds and a line of the newest text, bold while any received message is unread.
- The mailbox tabs sit at the top of the list itself, with the search and the direction filter on one line under them.
- Opening a conversation reads all of it, and the read is pushed to the mail server like any other.

## v0.195.0 — 2026-11-27

**The CRM inbox syncs with each mailbox both ways**

- Read in the CRM is read on the mail server and the other way round; mail deleted, archived or moved on the server leaves the inbox and its unread counts (its thread and the contact's history keep it).
- A reply sent from the CRM is filed in the mailbox's Sent folder (Gmail files it itself), and replies sent from another mail app are picked up from the Sent folder into their threads. A first sync reaches a month back.
- Mail imported before this release is matched to the server by its Message-ID on the first sync, not imported again; a renumbered folder is matched the same way. Nothing is ever deleted on the server: the CRM only marks mail read and adds its own replies.
- Mail accounts gains a Sent folder field, found automatically when blank.

## v0.194.0 — 2026-11-27

**Each mailbox has its own tab in the CRM inbox**

- The CRM inbox shows "All" and then one tab per connected mailbox, each with its unread count, in place of the Account dropdown. A tab keeps the search and direction, shows the mailbox's address in the heading, and Compose from it sends from that mailbox. An unknown mailbox in the link shows every mailbox instead of an error.

## v0.193.0 — 2026-11-27

**Translations an AI drafted can go unmarked**

- AI → Brand voice & AI content has "Mark translations an AI drafted" (on by default, as before). The EU's guidelines on Article 50 of the AI Act (C/2026/6005) count translation as standard editing, so the law does not ask for the mark; switched off, a translated page carries no AI mark, while a product's own AI-written text keeps its mark.

## v0.192.0 — 2026-11-26

**Translate the store from an outside tool over MCP**

- An API token with the translation scopes now reaches the translation tools on /mcp/admin/v1/, so a tool such as ChatGPT can translate the store directly. Before, only a Janus turn could reach them there.
- New i18n.source_text gives an object's text to translate, field by field, with each field's format (plain text, HTML, one item per line, or question-and-answer blocks), the stored translation and what is missing.
- New i18n.set_translations writes several fields of one object in one approved call and says what is still missing and whether the page now appears in that language.
- i18n.translation_status names each object by kind, content type and address, and every translation tool takes either.
- A translation the page would never show (a field it does not display, or a page's own language) is refused with the reason, over MCP and GraphQL, instead of being stored silently.

## v0.191.0 — 2026-11-25

**Travel pages read in their own language**

- An experience's details (duration, meeting point, cancellation terms, highlights, what is and is not included, what to bring, the itinerary and guest questions) can be translated on Translations, under Experience details. Its page appears in another language once these and its name and descriptions are translated there; until then that address names the main-language page to search engines.
- Category names and descriptions can be translated: listing chips, the experiences filter, region pages and category pages show them in the shopper's language. A category's icon no longer depends on its English name.
- A page says which language it is written in ("Written in" on the page editor, and Linda's page tools). A Serbian article lives at its /sr/ address, appears in the Serbian journal and sitemaps (the news sitemap names its language), and stays out of the English journal. Each journal lists only the articles written in its language or translated into it.
- Dates on experience pages and journal articles read in the page's language (Serbian in the Latin script), and the reading time is translated.
- The travel themes' gift-card banner shows only while a gift-card product is for sale, links to it and prints its real price range; it used to link an empty shop and promise €25 to €500.

## v0.190.2 — 2026-11-24

**Montenegro's Serbian pages read in Serbian, and private pages stay private in every language**

- Every /sr/ page showed English from other apps' blocks (cookie banner, support chat, legal footer, language switcher, story card); they are translated now, in Serbian and Croatian.
- Django's own Serbian (form errors, time spans, language names) reads in Latin script, not Cyrillic.
- The marketplace page carried the bookshop's English copy; it is travel copy in both travel themes now.
- /sr/cart/ and /sr/checkout/ are noindex and blocked in robots.txt, like /cart/ and /checkout/.
- A language-prefixed address of a page outside the language tree (/sr/auth/login/) redirects to its one address instead of a 404, and a redirect target keeps the visitor's language only when the page exists in it.
- The 404 log no longer lists addresses that only lack a closing slash.

## v0.190.1 — 2026-11-24

**Delivery estimate at checkout**

- Under each shipping choice at checkout, a range of business days: the handling time plus the rate's fastest and slowest delivery days, the same numbers the structured data publishes. A shipping setting, off by default (Shipping page, or Linda through settings.set).
- The order keeps the estimate the shopper chose: the thank-you page, the account's order page and the order email show it, whatever the rate says later.
- All six themes, both checkout forms; Serbian and Croatian wording.

## v0.190.0 — 2026-11-23

**Email campaigns**

- Write a newsletter campaign on the dashboard: subject, preheader, a rich-text message and an audience; save a draft, send yourself a test, schedule it on your store's clock, or send it now.
- An audience is every confirmed subscriber or only those in one customer group (champions, loyal, potential, new, at risk, lost); a group only narrows the list, so nobody who did not subscribe is mailed.
- Campaigns go out in the store's email look, cleaned of anything unsafe, with links that work in an inbox and each subscriber's own unsubscribe link.
- Scheduled campaigns now go out at their time; one that could not go out within a day goes back to draft and the list says it missed its time. Cancelling or moving a schedule holds even when the send was already queued.
- Sending a campaign now needs permission to change marketing, not only to see it.
- Linda can list campaigns and, with your yes, draft, schedule, send or cancel one.
- Workflows can email the customer: as a service email about their order, or as marketing, which goes only to a confirmed subscriber and carries an unsubscribe link. Workflow runs for events with an order or customer are recorded again.

## v0.189.0 — 2026-11-23

**Emails after an order, when you switch them on**

- After an order arrives, the store can email the customer three times: a check that it arrived, a request to review each product and a short NPS survey. Each email starts off; switch it on and set its timing under Post-purchase. Until now these emails were scheduled for every order but never sent.
- The review request and the survey are marketing: they go only to a customer who accepted marketing at checkout when your store asks for consent, and carry a one-click unsubscribe. The arrival check is about the order and goes to everyone.
- An email more than three days past its time is skipped, not sent late, so switching one on never mails customers from old orders. A cancelled or refunded order, or an exchange sent for a return, gets nothing.
- The emails are editable under Emails like every other, signed with your store's name and sent to the order's address. Their links are tagged, so the Attribution report counts the visits and orders they bring (source post_purchase); opens are not counted.
- The arrival check goes once the order is marked delivered; the review request and the survey count from delivery, or from shipping when no delivery is recorded.
- The separate tracking email is gone: the store's own shipping email already carries tracking for every parcel.

## v0.188.1 — 2026-11-23

**No fallen snow under Dawnchild's header**

- Dawnchild's Christmas look no longer draws the strip of fallen snow and icicles along the bottom of the header (owner's ask). The holly on the wordmark, the banner's snow and the footer scene stay.

## v0.188.0 — 2026-11-22

**Customers can return and exchange on their own**

- A customer asks for a return from their order page, or as a guest with the order number and their email, and chooses a refund, store credit or another edition of the same book or product (equal or lower price). Each parcel's return window counts from its delivery; a download or a service cannot come back.
- Exchanges and store credit are switched on in the returns settings, with an exchange fee that is free, the return fee or a fixed amount, and return instructions for the approval email.
- The customer gets an email when the request arrives, is approved (with your instructions), is turned down (with your note) and is closed.
- On the return's page staff see what the customer asked for and close it with one button, the outcome preselected and the fee editable. An exchange becomes its own order linked to the return, sent once the old one arrives; a cheaper edition's difference and any edition that sold out are refunded.
- An exchange that costs something stays unpaid until the customer pays by the link they are emailed; unpaid by its deadline, the return is refunded instead.
- Webhooks now receive the return-closed event: one of its fields could not be sent before.

## v0.187.0 — 2026-11-22

**Apps can teach Linda their own routines**

- An app can ship Janus skills in a janus_skills folder. Each turn copies the skills of core and of every active app into the conversation's home, so a switched-off app's skills are gone from the next turn.
- Janus no longer reads skills straight from the code folder: an edit the agent makes to a skill lasts one turn in one conversation.
- A check fails when an app's skill names a tool Linda does not have, or another app's tool.

## v0.186.1 — 2026-11-22

**Basket and checkout pages are counted again**

- The analytics pageview script now carries the payment pages' nonce. Their security policy had refused it, so no basket or checkout pageview was counted.

## v0.186.0 — 2026-11-22

**A Christmas look for Dawnchild**

- Dawnchild has a Christmas look under Settings, Storefront, Theme: off, between two days every year (1 December to 6 January unless you change them), or on to preview it. Linda can switch it once you say yes.
- Snow, lights and frost on the home banner, holly in the header, pines and a cottage above the footer line; one button pauses all of it, and visitors who ask their device for less motion see it still.
- The footer's letter field and its button are readable again on Dawnchild's olive footer.

## v0.185.0 — 2026-11-21

**Theme settings on the dashboard**

- Settings, Storefront has a Theme card: the active theme's own settings (a notice, the home banner and the like), saved like any other settings card.
- Linda can read them (theme.describe) and change one once you say yes (theme.set).
- The dot books, Supernatural, Montenegro and Croatia themes no longer list a brand name, tagline, accent colours and newsletter pitch that nothing on the shop read; their Theme card says the theme has no settings. A theme's settings must now be read by that theme, or the build fails.
- A saved theme setting reaches every server within 10 seconds; before, a change made outside a restart reached only one.
- Dawnchild: the product page shows the cover whole, without the frame round it, and as large as the screen allows; the edition cards take the full width.

## v0.184.3 — 2026-11-21

**The free print switch is on a settings card called Catalog**

- Catalog's settings card was called "Images", so the switch that gives away printed copies priced 0 (v0.184.0) sat where no merchant looked for it. The card now carries the app's name: Settings → Storefront → Catalog, or /dashboard/settings/catalog/ directly.
- Its description now names the free-print switch first, then the brand and the image settings.

## v0.184.2 — 2026-11-21

**Dawnchild: no $0.00 or dead buttons on books nothing prices, and a framed hero picture**

- A book nothing prices yet shows no price and no basket button that the basket would refuse. Catalog's new is_for_sale (GraphQL isForSale on products and variants) is the basket's own test: a copy given away, or one priced above 0.
- Dawnchild's home shelf printed $0.00 with "Add to basket" for The Dawnchild and Good Food: a GraphQL price is a dict, truthy at 0. Cards now show a price only above 0 (the storefront's new |priced filter), lead to the book's page when a free edition is the only thing to have, and keep "The book" alone when nothing is for sale.
- A book page selects first an edition that can be bought (defaultVariantId), says Free when that edition is free, and an edition nothing prices reads "Not available yet" with its button switched off.
- The Dawnchild home banner's picture sits inside the banner with the banner's colour round it and a soft shadow under it, still shown whole, on a phone too.

## v0.184.1 — 2026-11-21

**Dawnchild's free books say Free**

- A simple or digital product priced 0 whose every edition is given away is free (Product.is_free, catalog). v0.184.0 counted variable products only, and every Dawnchild book is a digital or simple product, so the live store still showed $0.00 and no card said Free.
- A product of another type keeps its own price when it has one: a $20 book with a free sample edition stays $20 on its card, in the shopping feeds and in the basket.
- The category, collection, author and staff-picks pages load their cards' editions with the list, so the check costs no query per card.

## v0.184.0 — 2026-11-21

**A store can give printed copies away**

- Catalog: a new setting, "Give away printed copies priced 0" (off by default). When it is on, a printed edition with no price of its own, of a product priced 0, is given away like a free download: it says Free, the basket takes it at 0, and shipping is still charged at your rates. A printed edition of a product that has a price keeps that price either way.
- A free book added to the basket without a format takes its only copy, or asks to choose one; a free PDF added from a card is now delivered like one chosen on its page.
- Dawnchild: a free book's card says Free and "Get it free", leading to its page to pick a copy; a book card's formats say "Free print" for a printed copy given away.

## v0.183.3 — 2026-11-21

**Dawnchild: free books say Free, the header's three icons line up**

- Dawnchild: a book whose every edition is a free download says Free on its page, on the home shelves, on the shelf and on "Recently viewed", instead of $0.00 or nothing; GraphQL products gain `isFree`.
- Dawnchild: search is a line icon like the account and the basket; the three sit in one evenly spaced row whose basket meets the page edge, and the account menu and the main menu's panels hang from the header's lower edge.
- Dawnchild: the "Recently viewed" row no longer makes the page scroll sideways on a wide screen.
- Every theme: a product card's first sentence no longer stops at an initial, so "P. C. B. Newington's 1947 cookbook…" is no longer cut to "P.".

## v0.183.2 — 2026-11-21

**Dawnchild: header icons and a "Recently viewed" shelf**

- On the Dawnchild theme, Account and Basket in the header are line icons. Each keeps its name for screen readers and a 44px target, and Search stays a word.
- The basket's count shows from the first page load whenever the basket holds something. Before, it appeared only after adding a book on the same page.
- The home page's "Recently viewed" row is drawn like the home shelves: a toned band with arrows, then books that slide sideways (three to a view, two on a tablet, one on a phone). Each book shows its cover, title, author, the first sentence of its description, its price and its buttons. Only the Dawnchild theme changes.

## v0.183.1 — 2026-11-21

**Dawnchild's home banner is the design's own, with the store's illustration**

- The home banner is the design's fixed opening of *The Dawnchild* (chapter one, Beryl Irving's plaque), whatever the store features; the featured books stay on their shelves below.
- Two Dawnchild theme settings, hero_image_url and hero_image_alt, name an image from the media library for it. It is shown whole on the left, beside the words (above them on a phone). Without one the banner is its words alone.
- A third, hero_link_url, names the page on this store that "Read the first chapter" leads to; empty, or anything but a path on the store, leads to the shelf. Only the Dawnchild theme changes.
- The home banner now meets the header: a 40px band (2px more on phones, where the page was padded by a fixed 101px under a 99px header) sat between them.

## v0.183.0 — 2026-11-20

**A storefront theme for Dawnchild Books**

- New theme, Dawnchild (dawnchild), after the owner's six page designs for Dawnchild Books: Libre Caslon type, parchment and deep maroon, the shelves set out as cards with the book's cover, author, hook, price and an Add to basket button. Home, Books, Authors, Notes, About and Trade each follow their design.
- Everything a shopper reads about a book comes from the store: books, prices and covers from the catalogue, authors from the book app, notes from the journal, and the About and Trade pages from the CMS. The header and footer read the store's menus; until the store builds them, they show the design's links.
- A store switches to it with MORPHEUS_ACTIVE_THEME=dawnchild or the theme picker; no other store changes.

## v0.182.0 — 2026-11-20

**Every staff action names Linda's tool, and CI checks it**

- A new CI check, scripts/check_agent_coverage.py, finds every staff page that changes something (237 in 58 apps) and asks for the agent tool that does the same, or a written reason an agent must not have one. Each module says so in an AGENT_TOOLS map next to its views. The 231 pages without one today are listed in a baseline that can only shrink: a new page without a tool fails CI.
- Settings pages and the order refund and fulfil forms name their tools; the staff member's own account, the second-factor setup and the API tokens page say why an agent never gets them.
- Linda's orders.mark_fulfilled and orders.mark_shipped, and GraphQL markOrderFulfilled and markOrderShipped, now record a parcel with every unit still to send, as the fulfil form does. They used to change the status alone, so the order's lines said nothing had left. An order with only downloads is refused, since a download reaches the buyer by itself.

## v0.181.0 — 2026-11-20

**Customers can withdraw from an order online**

- The Returns portal adds the "Withdraw from contract here" function EU law has asked for since 19 June 2026: a two-step page at /withdraw/ (the customer's name, the order number and their email, then "Confirm withdrawal"), linked from the order email, the customer's order page and the footer. It is off until you switch it on in the Returns portal settings; the period is 14 days, or longer if you choose.
- The customer gets an email with the date and time their withdrawal was received, and the order's timeline records it. A withdrawal shows as acknowledged only once that email has gone out. An order none of which has left is cancelled and paid back in full, whatever the cancel settings say; otherwise a return opens for the goods, once.
- Lines with no right are listed with the reason: a service, or a download whose buyer waived the right at checkout. Goods count from delivery (or from dispatch plus 30 days when no delivery date is known), downloads from the order.
- A guest's details are looked up only once they confirm, by order number and email together, and the last page reads the same whether or not they named an order. Both steps are rate-limited, and the form asks the bot check when the Cloudflare app protects it.
- Linda can list withdrawals (returns.list_withdrawals) and record one a customer sent by email, letter or phone (returns.process_withdrawal, with your yes and under the per-refund cap).
- The setup checklist and the nightly health check say so while a store in the EU or the EEA has the function off, and the health check also says when the store has no sending email, since the acknowledgement would then reach nobody. The page's labels are in Croatian and Serbian.

## v0.180.0 — 2026-11-20

**An order is cancelled through one rule, and only before it ships**

- Every door cancels the same way: the customer's account, the order page, the bulk action, Linda (orders.cancel, and orders.update_status to cancelled) and GraphQL cancelOrder. Until now the dashboard, Linda and the API could cancel an order that had shipped or been delivered.
- New setting, Cancelling a paid order from the dashboard (orders staff_cancel_refund): 'keep' (the default, as before) leaves the payment to refund from Issue refund; 'refund' pays back what is left of it.
- New setting, Customers cancelling a paid order (orders customer_cancel_paid): 'refund' (the default, as before) cancels and pays back in full; 'contact' lets customers cancel only orders that are not paid.
- An order cannot be cancelled once a parcel of it has been sent: refund what did not ship from Issue refund, or take it back as a return.
- A held card payment is released rather than refunded, and a refund still waiting is never paid twice. A refund that fails leaves the order cancelled, and the page says so.
- A customer's own cancel is always paid back through the payment method, whatever the cash-on-delivery and bank-transfer refund setting says.
- Linda cannot cancel an order whose refund would go over the agents' per-refund cap (Settings → Agent guardrails).
- The order page and the orders list offer Cancel only while the order can be cancelled, and the confirmation says what happens to the money; the bulk cancel names the orders paid back, those whose refund waits or failed, and those it skipped.
- Cancelling a paid order puts its units back on stock. It used to take them off the reserved count a second time, which released other orders' holds.
- Recording a refund made outside the store keeps a cancelled order cancelled.

## v0.179.0 — 2026-11-18

**Apps say which Morpheus they run on, and upgrade themselves once**

- An app that needs another app that is off or missing, or a Morpheus release it does not support, is no longer started. The Apps page marks it Not running and says why, switching it on is refused with the same sentence, and Linda reads the reason in plugins.list. Apps the store cannot run without always start. None of our stores has such an app today, so nothing changes on them.
- For app authors: a manifest may name the oldest and newest Morpheus it runs on (min_morpheus, max_morpheus), and on_upgrade(previous) runs once per store after a deploy's migrations when the app's version moves up; a step that fails is rolled back and tried again on the next deploy. morpheus.__version__ reports the running release (it said 0.1.0).
- manage.py morph_create_plugin also writes the app's help guide, a file for its Linda tools and its migrations folder, so a new app passes the checks every app in the tree passes.
- The API stability check in CI also guards the SDK doors, every event name, every Linda tool name, the fields of every app contribution and the app base class: removing one fails the build.

## v0.178.0 — 2026-11-18

**Environmental claims, the legal guarantee notice and the accessibility statement**

- The SEO site scan reads every page, and each translated copy a page names, for the environmental claims EU consumer law has banned since 27 September 2026: generic ones such as "eco-friendly" or "ekološki prihvatljiv", and climate claims based on offsetting such as "climate neutral", in English, Croatian and Serbian (both scripts). It names the page and the words around the phrase and changes nothing. Settings: Look for environmental claims (on) and More claims to look for; Linda reads the findings with seo.audit_results.
- Eco impact: the footprint badge reads as an estimate and links to how it is made; the checkout add-on is a tree-planting pledge that does not cancel out the order's footprint, and its order line says so; the public page no longer counts "kg CO2 offset" (what the trees may absorb stays on the dashboard, as an estimate).
- Product safety: a new setting, Show the EU legal guarantee notice (off), puts the official notice from Implementing Regulation (EU) 2025/1960 on the page of every product sold as goods, whole and in colour, with its text for screen readers. English only for now. Linda sees it in products.safety_info and switches it with settings.set.
- GDPR: the seeded Accessibility Statement covers what the European Accessibility Act asks (the service, how it works, how it meets EN 301 549 / WCAG 2.2 AA, how it is checked, known limitations, contact by email and phone, the date). A store whose page still holds the older seeded text gets the new statement once, on deploy; a page the merchant changed is never touched.

## v0.177.0 — 2026-11-18

**AI marks on translations and images**

- A translation an AI drafted keeps its mark after the merchant saves it: every page that shows it (a product, an experience, a place, a hotel, an event, a CMS page) carries data-ai-generated and a CreativeWork with digitalSourceType, until a person changes its text (EU AI Act Art. 50).
- Linda and Workers always mark the translations they write (i18n.set_translation, i18n.translate_product); an API token's call says what it says.
- The translation editor shows "Translated with AI" beside such a field; the merchant can say it in words too (Serbian and Croatian sentences).
- An uploaded image whose XMP declares IPTC trainedAlgorithmicMedia or compositeWithTrainedAlgorithmicMedia keeps that statement, and nothing else of its metadata, in every WebP and AVIF copy /img/ makes, under its own cache name and address; the Product graph names it as an ImageObject with digitalSourceType.

## v0.176.0 — 2026-11-18

**Linda can look up store tools when she needs them**

- Settings → AI → Janus has a new choice, How Linda gets her store tools: all at once, as before, or when needed. When needed, each step carries three lookup tools instead of the description of every store tool (about 18 KB instead of 140 KB), and Linda finds and reads the one she needs. Every store tool still goes through the same permissions, and a change still waits for your yes.
- Every turn now tells Janus which way to work. It used to decide by fetching OpenRouter's model list, waiting up to 10 seconds, so the tools a turn got depended on whether openrouter.ai answered. Janus also no longer checks PyPI for an update a store cannot install.
- While Linda works, each lookup shows as a finished step (Looked for the right tool).

## v0.175.1 — 2026-11-17

**Janus moves only with a Morpheus release**

- The store-side Janus updater is gone. It installed newer Janus commits from GitHub while a store ran, but only on a server built to follow a branch, and every release image pins a commit, so it never ran on a store. Janus now moves only by the pull request that bumps its pin, after the contract and the conformance suite pass on the new commit.
- Settings → AI → Janus keeps the build, its compatibility report and whether GitHub has a newer commit, and no longer offers Check now or the Keep Janus up to date box, which did nothing on a pinned build. A stored choice for that box is ignored.
- The LINDA_JANUS_AUTO_UPDATE setting is removed. Nothing a turn, the dashboard or a setting can write chooses which Janus program a turn runs.

## v0.175.0 — 2026-11-17

**Linda runs on a newer Janus**

- Janus moves from eafb7aba to cc4620c0 (78 commits, still 0.18.0). The bump workflow opened it after the contract and the conformance suite passed on the new commit; the commit Janus ran before stays the build's fallback.
- Linda's step hooks now say on_failure: warn, so a hook that fails is logged and the step goes ahead. Janus can make a pre-tool hook refuse the call when it fails, and the contract now fails a Janus whose hooks would.
- Nothing else in the 78 commits changes a turn: approvals only guard terminal commands, which Linda has none of; the new memory, skill-history and delegation features are off by default; the two new state.db tables belong to Janus's gateway.
- Janus's MCP client moves from mcp 1.26.0 to 1.28.1.

## v0.174.0 — 2026-11-17

**Janus moves by pull request, tested first**

- A weekly workflow, janus-bump, takes the newest Janus commit, installs it as the image does and runs the contract, the conformance suite and pip-audit on it in the same run.
- When both pass, it opens one draft pull request that moves the Dockerfile's pin and keeps the old one as the build's fallback; its description shows what the contract says before and after, the test result, the audit and the commits. Nothing merges by itself.
- The repository always comes from the Dockerfile. A run by hand may name an older commit of that repository's main, to find which commit breaks a move.
- The new Janus runs in a job with no write access and no cache; a separate job, which never runs it, judges its results and writes the description. A later run replaces the pull request only while the workflow alone has pushed to its branch.
- CI and the weekly audit read the pin through scripts/bump_janus.py, so the repository and the companion pins live in one place.
- release --check now counts the Dockerfile, so a pin change cannot merge without a version.

## v0.173.0 — 2026-11-16

**Settings an agent changes are checked against the app's schema**

- One module reads every app's settings schema: the dashboard's form and save, Plugin.set_config, Linda's settings tools and the MCP argument check use it.
- settings.set reads a value as its setting's type and refuses one that does not fit (type, allowed values, range, length, list items); set_config logs such a value and still stores it.
- Linda can't change secrets, where her model runs (model, provider, base URL, key, fallbacks), AI provider and push addresses, single sign-on, role enforcement, the agent guardrails, the backup folder or Janus's standing instructions.
- New read tool settings.describe: each setting's type, allowed values, default, current value (secrets redacted) and whether an agent may change it.
- Fixed: the settings panel saved a list as text, so cart recovery and subscription dunning ignored their delays and the consent setting after them.

## v0.172.0 — 2026-11-16

**Switching an app on or off reaches every worker at once**

- An app switched on or off on the Apps page, by Linda (plugins.toggle, plugins.enable, plugins.disable) or with manage.py morpheus enable|disable now applies across the store: every web and background worker follows before its next request or task. Until now only the web worker that took the click changed, the others kept the old set until a restart, and Linda's tools changed no worker at all.
- One writer for every surface, plugins.services.set_enabled: it refuses an app another app that is on needs (and names it), an app whose requirements are off, an app that conflicts with one that is on, and a protected or platform app, and records each switch in the audit log. An app that fails to start stays off and nothing is stored, and a switch the database did not save is refused and changes nothing (the old pages reported it as done).
- Each worker re-reads the stored switches when a cache token moves, and at least every minute in case a bump was lost. It never writes a switch, never runs an app's tear-down a second time and never switches off an app the store needs. Within one worker, one switch runs at a time, so an app's start-up never runs twice.
- The Apps page no longer shows a Restart needed pill; it says that an app's scheduled jobs and its API fields change at the next restart, and marks an app that did not start in the worker that served the page.
- Fixed: an event handler registered while a request was firing that event could leave the request with no handlers at all, for a moment.
- Fixed: saving bookvault's settings switched the app back on.

## v0.171.2 — 2026-11-16

**Linda's answers are checked against the real Janus before each release**

- When the model returns nothing, Linda's turn now counts as failed and says so, instead of showing a Janus notice ("No reply: …") as her answer.
- A Linda turn that hits the time limit now counts its tokens toward the daily spend cap, and a reply lost to Janus's own output handling is found again in its records. Both lookups had never matched the sessions Janus records.
- Every change to Morpheus now runs the Janus build the stores use, end to end, against a stand-in model and the store's own agent connection: the tools Linda is offered, a store tool call, a change held until the merchant says yes, a conversation that continues, Janus's notes kept between turns, and a failed model call. The compatibility check's display-only items are required now.

## v0.171.1 — 2026-11-15

**Each Linda turn records the Janus that answered it**

- Every Linda turn now records which Janus build answered it (version and commit) and what Janus counted for it: reasoning tokens, model calls and cost. They are on the run in Observability, so a change in her answers can be tied to a Janus update.
- Settings → AI → Janus tells the truth about updates: each store runs the Janus build pinned in its Morpheus release, and a newer Janus arrives with a Morpheus update once it passes the compatibility check. Check now and the GitHub switch appear only on a server built to follow a branch, and the page says when a build fell back because the pinned one failed its check.
- The compatibility check also notices a tool missing from a toolset, a Janus command that fails, and the MCP prompt and resource switches; these show as display-only for now. An image whose pinned Janus fails the check and has no other build to fall back to no longer builds.
- Janus inherits no JANUS_ setting from the server's environment: each one it gets is the value Morpheus sets for that turn.
- An external agent's turn no longer carries the shop memory, and no API token can read it on any MCP server: it is the merchant's, for Linda in their own chats.
- The Customers write scope can be granted to an API token on the tokens page (it was missing, so only a token with full access could use the customer-note tool).
- /agents.md says what each MCP server needs: any client may list its tools, and calling one needs a token the merchant issued.

## v0.171.0 — 2026-11-15

**Customers pay a placed order from a link**

- A draft order's page has a Send payment link button: it turns the draft into an order and emails the customer a link to a page where they choose a way to pay and pay. Linda can send it too (draft_orders.send_payment_link), with your yes.
- The pay page offers the checkout's own ways to pay. Opening it starts nothing, so a mail scanner that opens the link takes no payment; a paid, held or closed order says so and offers no form.
- An order waiting for its payment link stays open for 72 hours (Orders settings: Hours an order waits for its payment link; 0 keeps it open) instead of being cancelled after an hour unpaid. A converted draft used to be cancelled that way, and its stock released.
- Payments can email a customer whose card was declined a link to try again (Payments settings: Email a payment link after a declined card; off by default).
- Linda's add-note tool and the workflow action Add order note save the staff note; both failed on every call before.
- A second card attempt at the same order no longer adds a second pending payment row.

## v0.170.2 — 2026-11-14

**Supernatural and Irving book rails get bare arrows beside the covers**

- Supernatural and Irving: the arrows on the home page's book rails lose their dark circle and sit on either side of the rail, centred on the covers, as on Dot Books since v0.170.1. Touch screens and narrow windows still swipe.
- An arrow turns a page of whole books, and the previous arrow stays hidden at the start of a rail.
- All three themes count the books in view correctly: the last one has no gap after it, so a rail showing exactly four books (Supernatural at 1100 px) turned only three per click.

## v0.170.1 — 2026-11-14

**Book rail arrows sit beside the covers and page by whole books**

- The home page's book rails on Dot Books show a bare arrow on each side of the rail, outside the covers, where a dark circle sat over the first and last cover.
- An arrow turns a page of whole books, as many as the rail shows, so a page never starts on a cut-off cover; each arrow hides at its end.
- The previous arrow no longer shows when the rail is at its start: the first book used to settle a few pixels in, which counted as scrolled.

## v0.170.0 — 2026-11-14

**The product list shows categories, collections, type and date added**

- The dashboard's product list shows each product's categories (the primary first, then the ones it is cross-listed in), its collections, its type and the date it was added, and sorts by date added.
- A Columns menu above the list hides any column but the product, its status and its price; the browser remembers the choice.
- On a book store the list also shows each book's author and genres, which leave with the book app when it is switched off.
- The list reads a page's categories and collections in the same number of queries however many products it shows, and an app's column is drawn without running the page's context processors once per row.

## v0.169.0 — 2026-11-14

**Book covers take PNG and JPG, dropped on the dashboard uploader**

- The Book details card's cover is now the dashboard's drag-and-drop uploader, like product photos, and takes a PDF, PNG or JPG of up to 50 MB.
- The 3D preview, on the product page and in the dashboard, draws an image cover as it is and a PDF from its first page.
- A cover can be the whole wrap a printer takes (back, spine and front): the 3D preview puts each part on its own face and makes the book as thick as the spine, exactly when the book's width, height and spine are filled in.
- Each file is checked before it is stored: its name, size and first bytes must agree and an image must open within 40 megapixels; a refused file keeps the old cover and the dashboard says why.
- GraphQL's book type gains coverType (pdf or image) beside coverPdfUrl.

## v0.168.0 — 2026-11-14

**Checkout asks what the store needs: a note, a gift message, the terms**

- Checkout can ask for an order note, a gift message and the store's terms, each switched on in Settings → Checkout, cart & invoices. The terms are a tick the shopper must give, linked to the page you name; the order keeps the link and the time they were accepted. The note shows on the order and to Linda, and the packing slip prints the note and the gift message.
- The newsletter can ask at checkout too: an unticked box, off by default. A shopper who ticks it gets the same confirmation email as any other signup once the order goes through; a signed-in subscriber is not asked again.
- A store can require sign-in before checkout (Allow guest checkout, on by default). With it off, a shopper who is not signed in signs in first and keeps their cart, and an order sent through the API without a signed-in shopper is refused. The storefront switch of the same name did nothing and went in v0.166.0; this one works.
- The cart's Apple Pay and Google Pay buttons step aside while checkout asks for the terms or guests cannot order, since a wallet can neither tick a box nor sign anyone in.
- For app authors: a new checkout question is a field the app adds to CHECKOUT_FIELDS; every theme's checkout forms show it through {% checkout_fields %}, and completeOrder takes the answers as checkoutFields and keeps them in the order's metadata. An agent's ACP order skips the fields and the guest rule.

## v0.167.4 — 2026-11-14

**A book card's description says what the picture shows**

- A book's social card is shared with a description of the card itself (the title and author, with the cover beside the title and author) instead of "Cover of …", which described the cover photo the card replaced. Screen readers on the social sites read it.

## v0.167.3 — 2026-11-14

**The thank-you page no longer hands out the download**

- A digital purchase is taken from the emailed link or the account's Library, never from the thank-you page (owner, 2026-11-14). The page showed a Download button, and an audiobook's player, beside each digital line under every theme; it now says where the file is: in the email for a guest, in the Library and the email for a buyer with an account, or that the link follows once the payment goes through. The account's order page and the Library keep their downloads.

## v0.167.2 — 2026-11-14

**The Tracking page says which half of tracking runs**

- The Tracking page said "Tracking is not configured yet" unless both the GA4 measurement ID and the API secret were set, while the Google tag runs in the browser on the measurement ID alone or on a GTM container: a store whose tag was live was told nothing was set up. It now warns only when neither half runs, and otherwise says which half is missing: events from the server need the API secret, page views need a tag in the browser.

## v0.167.1 — 2026-11-14

**Emails show the store's name as the sender**

- Every email the store sends from its own address now carries the store's name beside it (Settings → General), so an inbox shows who wrote instead of "hello". A store that never set its name shows the site's address; a name written into the sender field on Settings → Notifications ("Name <address>") is kept, and any other sender stays as written.

## v0.167.0 — 2026-11-14

**Book social cards**

- A book can share a social card instead of its plain cover: a 1200×630 picture with the whole cover on the left and the title, author and the start of the book's own description on the right, under a line you choose and over the store's name. It is off until a store switches it on in the book app's settings (Settings → Storefront → Books), where the line above the title, the name at the bottom and the two colours are set too.
- A book's card is drawn by the worker the first time its page is opened after a change (or when the book is saved), kept in the store's file storage, and never drawn twice for the same title, author, description, cover and settings. Until it exists, the page shares the cover as before.
- A share image picked for the page in the SEO card, or uploaded on the product, wins over the card; switching the cards off shares the cover again at once. The card names its size (1200×630) and says whose cover it is for screen readers.
- The card is drawn on the server from the book as it is stored: no AI, no outside service, and the book's text, cover and SEO are left as they are. A cover that cannot be read is skipped, and a page never breaks over a card.
- Linda can draw one book's card on your yes (books.render_social_card), and manage.py book_social_cards draws one book, writes a local preview, or fills in the missing cards in small batches.

## v0.166.1 — 2026-11-14

**Structured data opens from the SEO card**

- Structured data is now a button in the SEO card of products, categories, collections and pages. It opens a dialog with the FAQ, recipe, video and course editor (and, on a product, the extra JSON-LD box); everything saves with the page's Save, and the separate Structured data card on the product page is gone.
- The Structured data page and the dialog share one editor and one save rule, and both keep the saved blocks Google no longer shows until you delete them on that page.
- The extra JSON-LD is written only when the form sends it, so saving a product while the SEO app is off keeps it.
- The button no longer promises How-to or Event blocks, which Google stopped showing.
- While roles are enforced, changing structured data in the dialog needs the permission to edit SEO, as it does on the Structured data page; staff without it see how many blocks the page has, and their saves leave the blocks alone. Discard in the save bar now puts the dialog's blocks back too, so the next Save no longer stores the discarded ones.

## v0.166.0 — 2026-11-13

**Every control in one place, and stock gets its own page**

- Products → Inventory has a Stock page: every counted product in every switched-on warehouse, filters for low and out of stock, search by name or SKU, and a box to type the units on hand (each change is kept in the stock history). Staff who may only look at stock see the numbers without boxes. The Stockout forecast sits beside it as Forecast.
- The running-low list moved from the Warehouses page to Stock; the dashboard home's Stock alerts (See all) and Pulse open it, and all three use one rule: free units at or below the low-stock threshold.
- One attribution page, under Analytics: spend and the revenue each platform reports, per channel, come from the Channels app for every ad channel (Google, Meta, TikTok, Pinterest, Microsoft, Amazon, Reddit, Snapchat), shown in the store currency as each ad account reports it (nothing is converted); revenue is split by the model you pick; ROAS per channel and the blended MER (all store revenue over all ad spend). It covers the last 30 days and needs `analytics.read`. The Channels app's own ROAS page (which offered 7 to 90 days and asked for `marketing.write`) is gone, and its overview's Blended ROAS, which divides the revenue platforms report, is now Platform ROAS. Meta's conversions show for the first time. Spend already recorded keeps showing for up to 30 days after a channel stops reporting. Visits tagged `googleads`, `google_ads`, `gads`, `bing` or `snap` now count toward Google, Microsoft or Snapchat, so those channels' numbers shift at the next nightly run.
- Maintenance mode gets its own card under Settings → Storefront (it had none), and closing or reopening the shop reaches every worker within 10 seconds. Settings → Developer → Caching loses eight controls that did nothing, and five unused storefront settings are gone. A maintenance message is shown as text, never as markup.
- The payments settings card saves again: since v0.42.0 its Save said Saved and kept nothing. What it holds (keys, when cards are charged, saved cards, express checkout) reaches every web and Celery worker within 10 seconds.
- Cmd+K lands on the field it names on every settings card, not only on the page (the AI settings page still opens at the top).
- Tracking: the Google Ads conversion ID and purchase label are on the Tracking settings page (Connection tab); their separate settings card is gone.
- Marketing's read-only copy of the newsletter campaigns list is gone, with the newsletter page's Edit campaigns button that led to it.

## v0.165.0 — 2026-11-13

**Markets get real prices and exchange rates**

- Markets get a currency from a list, a rounding rule (exact, whole or .99) and real prices: a price you fix for a market, else one typed on the product, else the store price adjusted and converted at the day's rate. A market cannot be switched on without a rate for its currency.
- While a market uses another currency, the European Central Bank's daily rates are fetched every day at 15:30 UTC (or only the rates you type: a choice at the top of the Markets page). A rate you type is never overwritten; clearing it falls back to the daily rate, or is refused while a market needs it. A health check names a rate that is missing or more than three days old.
- The markets page shows each rate with its source and age, sets or clears your own rate, fetches rates on demand and previews ten prices. Linda reads and changes markets, rates and fixed prices with your yes (scopes markets.read and markets.write).
- Shoppers still see the store currency: showing and charging market prices comes in a later release.
- hreflang is per language only: a market no longer publishes a ?market= alternate.
- An optional bar offers a visitor the page in the language their browser prefers (a switch on the Translations page, off by default). It is decided in the browser, so a cached page stays the same for everyone; crawlers never get it, and its stylesheet loads only when it shows.
- OpenTelemetry packages 1.45.2 (CVE-2026-126360 in opentelemetry-api 1.45.1).

## v0.164.0 — 2026-11-12

**Linda and the audit**

- The nightly site scan checks what the markup claims: a price the page does not show or the store no longer charges, availability inventory contradicts, an image that does not load, a declared share-image size the file does not have.
- Internal links and sitemap URLs that redirect are reported, a chain of two or more hops as critical; a redirect that ends at sign-in is not a finding.
- Pages nothing links to are reported once a whole-sitemap crawl has run, with listings followed through to their later pages.
- Linda reads the scan, the index rules and the title patterns, and with the merchant's yes changes rules and patterns and starts a scan; a pattern naming a token the store cannot fill is refused with the list it can.
- The 24 legacy SEO head tags, which rendered nothing under the head contract, are deleted, and the head guard renders every page under every theme; Speakable leaves the graph.
- A feedback ticket a staff member may not open answers 403, and a guard fails any permission check whose answer is ignored.

## v0.163.0 — 2026-11-12

**Richer merchant listings**

- Store-level shipping on the Organization (hasShippingService) from the shipping app's flat and free-over rates, plus a handling time and cut-off on the Shipping page, unset by default and claimed nowhere while unset.
- Return terms as settings (fees, method, refund type), each left out of the markup until set, on the Organization and on every offer.
- Product variants vary by colour, material and pattern as well as size, from catalog's variant attributes.
- One brand source for the product page and every channel feed: the PRODUCT_BRAND filter (book publisher), then catalog's default brand, moved from the channel settings; Meta's made-up 'Generic' brand is gone.
- The schema editor's blocks now reach the page graph, never duplicating a type the store writes itself; types Google no longer shows are listed for deletion, and Linda can read, set and delete blocks with the merchant's yes.
- Articles state their plain text and their markdown image, ItemList URLs are absolute, sitemaps list every app's images and real lastmod dates, and events that have ended leave the sitemap and lose their Event node.

## v0.162.0 — 2026-11-12

**Travel conversions**

- Enquiries and bookings are events (ENQUIRY_CREATED, BOOKING_CREATED, BOOKING_CONFIRMED), fired once after they commit, with one shape analytics and tracking read without touching the travel app's models.
- Experience pages count as product views, and a booking search counts with any input, with its region, date, category and guests filters; empty queries stay out of the search reports.
- Analytics records leads and bookings (never as revenue), offers a bookings funnel (searched, viewed, enquired or booked) as the default on a store that sells no goods, and lists searches that found nothing by filter.
- GA4 gets generate_lead for an enquiry and purchase for a confirmed booking, from one sender each: the visitor's browser tag on the next page (kept out of every cache), else Measurement Protocol with consent; a later confirmation uses the ids and consent stamped on the booking.
- A Conversions page under Orders: 7, 30 and 90 days against the period before, lead time, top experiences and hotels, by region; Linda reads it with bookings.conversions and picks a funnel preset with analytics.funnel.

## v0.161.0 — 2026-11-12

**Breadcrumbs and travel landing pages**

- A product page's visible trail and its BreadcrumbList are one list: the category crumb links the category's own page (on dotbooks a book's genre), never a filter address, and the product is the last crumb.
- Every theme draws the trail from that list. Supernatural, Irving and the travel listings show one for the first time, and the catalogue crumb has one name everywhere.
- Montenegro and Croatia get region × activity pages (for example /regions/kotor/boat-tours/) with intro text, and a region's page now lists its hotels, places and upcoming events and links its activities.
- /bookings/ filtered only by region and activity names that landing page as its canonical, and the sitemap lists every landing page that has experiences.

## v0.160.0 — 2026-11-12

**Honest translations**

- A page names only the languages its content is in: an untranslated /sr/ or /hr/ page points its canonical at the English page and claims no other language, and hreflang, og:locale and inLanguage follow the language the text is really in.
- Products, experiences, hotels, places, events and CMS pages show their reviewed translation on /sr/ and /hr/.
- Settings → General → Translations shows how much is translated per language and opens an editor beside the source text. AI drafts translations the merchant reviews before shoppers see them, and Linda can check, draft and approve translations.
- Responses say which language they are in (Content-Language), and Serbian dates and month names are written in Latin script.
- The site audit lists pages not yet translated as information, not as missing hreflang.

## v0.159.1 — 2026-11-12

**Images and speed**

- Photos from the responsive image tag carry their own width and height, so pages keep their layout while images load; every theme keeps its own sizing.
- Montenegro and Croatia serve listing photos in sized AVIF and WebP versions, lazy below the fold, and load the map only when a visitor scrolls near it.
- Share images state their real size, and a page without one uses its first product's photo after the store's own defaults.
- dotbooks' and Supernatural's home pages no longer jump while loading: their styles moved into the page head.
- The Core Web Vitals card on the SEO page reads real shoppers' browsers on all five stores: crawlers and test tools are left out, readings older than 28 days are deleted, and the card shows Google's 75th percentile (a CLS of 0 now shows as 0.000).

## v0.159.0 — 2026-11-12

**Search Console in the dashboard**

- SEO → Search performance shows Google's clicks, impressions, click-through rate and average position for 7 days to 6 months, each beside the period before, by search or by page
- A page also shows the visits, orders and sales that started on it from Google's results
- How Google sees a page: inspect one of the store's pages for its index verdict, coverage, last crawl and Google's canonical
- Tracked keywords show Google's position, clicks and impressions, refreshed each night; the position column used to stay empty
- Connect once: a Google service account added to the store's Search Console property, its key pasted on Settings → SEO; the page lists the steps
- Linda reads the same numbers and inspects pages with seo.search_performance and seo.inspect_url
- Linda's settings list no longer shows a field the dashboard keeps write-only, nor the API tokens stored inside a setting; it showed both in full

## v0.158.0 — 2026-11-12

**Where visits come from**

- Analytics → Sources lists visits, visitors, conversion and sales after refunds by channel (search, ads, social, email, AI assistants, other sites, direct), source, campaign, landing page, country or device, beside the period before; a card on the Analytics page and Linda's analytics.traffic_sources show the same
- Each visit is filed under its own first page: the tags in its link, else the site that sent it. A visitor who first came from Facebook and later from Google used to count as Facebook for two years, and a visit from a search engine or a blog without tags had no source at all
- Analytics → Search terms lists what shoppers searched for, what found nothing and what they searched before ordering; Linda's analytics.search_trends reads the same three lists
- The dashboard home's AI visits count visits from AI assistants, each once
- The storefront's tracking script can no longer write the values the server sets, so a forged request cannot add visitors, plant a source or record a purchase

## v0.157.0 — 2026-11-12

**One sales figure**

- Every sales figure reads one rule (orders.reports): the home tiles, the Sales page, the Traffic page and its forecast, cohorts, the Pulse, Contacts and Linda's two summaries
- An order counts once it is placed and not cancelled, after the refunds processed on it; an unpaid order left at the payment step and a released card hold do not count, cash on delivery, bank transfer, held cards and older paid orders still marked pending do
- A contact's purchase count and lifetime value follow the same rule, refreshed after each order, cancellation and refund and for everyone nightly; they used to add each paid total and never take a refund off
- Cohorts and the Pulse counted statuses no order has, so a shipped order brought in nothing there; Linda's revenue summary left out cash on delivery and held cards
- The Sales page, Contacts, the cohort table and the 7-day forecast show the store's currency instead of "$", and an order in a second currency is never added in

## v0.156.0 — 2026-11-12

**Numbers you can trust**

- Pageviews are counted by the visitor's browser, so pages served from a store's edge cache count too; a redirect, a missing page or a crawler never does
- A visit ends after 30 minutes without a page, and only visitors are counted: a "session" used to be a two-year cookie, and every event of a visitor without cookies counted as one more
- Conversion rate is purchases by counted visitors over their visits and can no longer pass 100%; the dashboard tiles follow the range you pick, with today against yesterday by default
- Days follow the store's time zone and today's numbers are rolled every hour; a product that drops out of the day's top 25 no longer keeps its earlier count
- An order belongs to the visit that placed it, and so does its payment when a webhook confirms it later; add-to-cart is counted by the store itself, crawlers excepted
- Accepting cookies keeps the page the visitor landed on and the site that sent them, for the store's numbers and for GA4; links tagged by ChatGPT count as AI referrals
- New settings: count visitors who decline cookies with a daily key never stored with a customer (off), and how long to keep a visitor who has not come back (13 months)
- A search is counted once, on its first page of results, together with how many results it found

## v0.155.1 — 2026-11-12

**No false claims in search results and AI files**

- Search results: a return policy and shipping details are published only for products that ship, and the store's own policy only while it sells goods. The travel stores no longer tell Google a kayak trip comes with a 30-day return window, and a download carries none
- Experiences: search engines are told one is available only while it has an open date and the store takes bookings; while it only takes enquiries, its price goes out with no availability, and a listing with no price is offered at no price at all. Room rates keep their own currency and hotels their own price range
- Prices no longer carry an end date one year out that nobody chose, and a product sold in several editions is described once, through its editions
- The return window on dot books' and Supernatural's product pages is the one set on Returns portal, and disappears at zero; Irving's journal pages no longer call the shop "Supernatural Shop"
- AI crawler files: llms.txt is titled with the store's name, lists only categories with products on sale and links the product list only when there is one; each product's text version quotes approved reviews (it failed on every product with a review) and says out of stock when it is
- The {site_name} pattern word fills in with the store's name (it was always empty); search engines are pinged only about products on sale, never drafts or bookable services; the speed card reports page load in seconds, as Google does; GA4 search events carry the words the shopper typed

## v0.155.0 — 2026-11-12

**Cards charged when you choose, saved cards at checkout, refunds without a gateway**

- Payments: Payment gateways now sets when a card is charged: at checkout (as before), when the first parcel is sent, when the last one is, or only when you press Charge now on the order's Payment panel. A held card confirms the order but does not pay it; after the days you set (six at most, since Stripe drops a hold at seven) it is charged, or given back if you prefer, and cancelling the order gives it back. Holding cards needs your Stripe webhook to also send payment_intent.amount_capturable_updated and payment_intent.canceled; the nightly check says when they are missing
- Saved cards: signed-in shoppers can see the cards saved on their account at checkout, and be offered to save the new one; each is a switch on Payment gateways, off by default
- A declined card is noted once on the order's timeline, with the reason
- Refunds: an order paid by cash on delivery or bank transfer can be refunded into the customer's store credit or recorded as already paid back. Either returns the gift cards and points spent on it and emails the customer how the money came back. Checkout, cart & invoices sets the default for such orders; the refund form and Linda can choose otherwise
- Parcels: Checkout, cart & invoices can send one on-its-way email listing every parcel once the last is sent, instead of one per parcel, and choose whether the last parcel ships the order or leaves it fulfilled
- Shipping labels are bought at the cheapest rate (as before), the fastest, or the carrier and service you name on the Shipping page
- Linda: payments.capture charges a held card, asking first; orders.refund takes how the money goes back
- For app authors: PAYMENT_CAPTURE_MODE and SHIPPING_LABEL_RATE filters let an app decide when a card is charged and which label rate is bought; PAYMENT_FAILED now fires

## v0.154.0 — 2026-11-12

**Orders ship in parcels, shipping rates in the store's currency, carrier labels**

- Orders: the fulfil form asks how many of each item go in this parcel, so an order can leave in several boxes, each with its own tracking number, link and carrier. A parcel that leaves items behind marks the order partially fulfilled; the last one ships it. Downloads never go in a parcel, and an order whose parcels hold everything that ships is complete
- Each parcel emails the customer what is in it and its tracking (a new Shipment sent email, editable under Emails), and an order shipped in one parcel gets the usual on-its-way email instead, which now quotes that parcel's tracking and lists only what is in the box; no box is announced twice. A label's weight uses the variant's own weight when it has one, and so does the weight-tier rate at checkout. Marking a parcel delivered re-times the order's follow-up steps from delivery; those emails are still not sent, which a later release fixes
- Shipping: a rate can be a flat price, a price that turns free over an amount, up to ten tiers by weight or by order total, or pickup, where the customer collects the order (free or a fee). Every amount is in the store's currency; new rates used to be priced in US dollars. The rates table says what each rate charges
- Carrier labels: with Shippo or EasyPost set up, an order's Shipping labels panel buys the cheapest label for a recorded parcel, which fills its missing tracking and emails it to the customer, or ships everything left with one label in one step. The order is checked before anything is bought, a second click waits for the first, and a label that was paid for is always kept on the order, even when the parcel could not be recorded. When the carrier's answer does not say whether it charged, the panel says so and asks you to check your carrier account before buying again
- Carrier keys on the Shipping page are no longer shown back once saved: leave the box empty to keep a key, or tick Remove the saved key
- Linda: orders.fulfill_lines ships some or all of an order's items, shipping.set_rate creates or changes a rate, shipping.buy_label buys a label; each asks first. shipping.add_flat_rate prices in the store's currency unless told otherwise, and orders.get lists each parcel with its id (it failed on any order that had one)
- Supplier apps (DSers, Zendrop, CJ, AliExpress) record their shipments through the same parcel path; DSers and Zendrop skip a refunded order instead of stopping the tracking import

## v0.153.0 — 2026-11-11

**Every Morpheus install hears about new versions from morpheus.direct**

- Every store now asks morpheus.direct once a day whether a new version is out. It sends only "morpheus-updater/<version>" as its User-Agent (no store name, domain or id) and believes the answer only when it is signed with the Morpheus release key that ships in the code. MORPHEUS_UPDATE_MANIFEST_URL=off switches the check off completely; a fork points it at its own channel and keys (docs/UPDATING.md).
- Version & updates and Linda say which version is out and how to take it: a store run from a copy of the code gets Check and Update now, which moves the code to exactly the commit the release names and never past it; a store run from a built image is shown the image for that release, pinned to the commit and its digest, and the commands to run it, with a link to the upgrade steps when the release needs them.
- A page load and Linda read the last answer instead of asking again, and that answer follows the version the store runs, so a store that has just updated says it is up to date. Update now refuses a store that cannot update its own code, and a failed signature is reported as one, not as an unreachable channel.

## v0.152.1 — 2026-11-11

**No cash on delivery for downloads; a real low-stock link**

- Cash on delivery is offered only when everything in the cart ships, since the courier collects the money: a cart with a download leaves it out of the picker, an order that posts it anyway is charged by another method, and a store whose only method is cash on delivery says why such a cart cannot be paid.
- Pulse's low-stock card opened /dashboard/inventory/?filter=low_stock, a page that never existed. It now opens a new Running low list on the Warehouses page, and the card, the dashboard home and that list read one list: switched-on warehouses, products that count stock, the store's low-stock threshold.
- Settings → AI: a Qwen Cloud Token Plan key (sk-sp-) got "HTTP 401: Incorrect API key". The test now says why: Qwen allows Token Plan only in interactive coding and agent tools, not in a shop's backend, so use a pay-as-you-go key.

## v0.152.0 — 2026-11-10

**Stock you can enter: a Stock card, a Warehouses page, transfers and backorders**

- Products: a Stock card on every product page sets units on hand per variant and warehouse, with a Backorders box to keep selling a variant at 0. A product sold in one form gets a default variant the first time stock is entered (no theme offers it as a choice), and a store with no warehouse gets "Main warehouse". While staff roles are enforced, the card changes stock only for a role allowed to change stock, not for every role that may edit products
- Settings → Shipping & delivery → Warehouses: add, rename and make a warehouse the default, switch one off (its stock stops selling, units already held stay held), delete one only while it holds no stock records, move free units between warehouses, and see the latest stock changes and who made them
- Backorders work: a variant set to keep selling takes what is free at checkout and the order's timeline names the units ordered beyond stock; the reservation used to refuse it
- Checkout and the cart hold count the same stock: a product with Track inventory off is never refused, a variant with no stock row is not counted (the cart refused it with "Only 0 left"), and a switched-off warehouse is not stock anywhere
- One way to change stock: the card, the page, Linda, GraphQL setStock and adjustStock, and the CSV import all write through the inventory service, so every change is in the history. Low-stock and out-of-stock notifications are sent for the first time: the code meant to send them was never loaded
- Linda: inventory.stock_levels, inventory.warehouses, inventory.transfer_stock and inventory.create_warehouse; inventory.set_stock moved from agent_core into the inventory app with the same arguments. Every write asks first
- CSV import: optional stock and warehouse_code columns; the export leaves stock out
- API: setStock and adjustStock by productSlug refuse a product with several variants (they wrote its first variant), and no warehouse means the default one (see docs/MIGRATING.md)

## v0.151.0 — 2026-11-10

**Dashboard search finds every part of the store**

- Cmd+K finds every app by its name and opens its settings, else its first page, or its card in Apps while it is switched off.
- Every field of every app's settings can be searched and opens that field: "ElevenLabs", "Qwen voice" or "Turnstile" go straight to it.
- Guides and emails can be searched: a word from an app's guide finds the guide, and an email opens its editor.
- Every app lists its own records: products by name or a variant's SKU or barcode, orders by number, email, tracking number or the name on the order, returns, customers, pages and menus, coupons, promotions, gift cards, draft orders, affiliates, vendors, leads, emails and chats, sign-up popups, price lists, shipping zones and rates, tax regions and rates, redirects, media, markets, product blocks, workflows, webhooks, live events, books by author or series, audiobooks by narrator, Cloudflare zones, feedback, roles, plans, and the experiences and stays on Montenegro and Croatia.
- Case, a missing accent (č, ć, š, đ) and one typo no longer matter in the names of pages, apps and settings; records match the words as you type them, and "#1042" finds order 1042.
- A switched-off app's records leave the search with it. While staff roles are enforced, a record whose page your role cannot open is left out.
- For app authors: the DASHBOARD_SEARCH filter and plugins/dashboard_search.py (docs/PLUGIN_DEVELOPMENT.md).

## v0.150.0 — 2026-11-10

**Promotions and coupons that do what they say**

- A coupon limited to products, categories or collections now discounts only those items; until now it took its discount off the whole cart. A category covers the categories below it, and a coupon can skip items already on sale. Check any limited coupon you run: it now discounts less than it did.
- The code box refuses a code that has expired, or that applies to nothing in the cart, and tells the shopper which.
- Buy X get Y coupons work: every X items let the cheapest Y items take the coupon's percent off (100 means free). They used to take off nothing.
- Signed-in shoppers get automatic promotions again: a customer-group check failed and skipped every promotion for anyone signed in. A first-order promotion now goes only to a signed-in customer with no order yet, and a promotion can depend on categories.
- A free-gift promotion adds the product to the order at no charge, while it is on sale and the item to give is in stock. For a product with several variants, the promotion names the one to give by its SKU. The cart page does not list the gift yet; the order does.
- A promotion can be set not to combine: it then applies only on its own, never beside another promotion or a code.
- Promotions can be created and edited under Marketing, Promotions, and switched off and on from the list.
- Linda can list, create and change promotions and coupons, each change after your yes.
- Free-shipping coupons now count against their usage limits.

## v0.149.1 — 2026-11-10

**A README for founders, and Croatia in every deploy check**

- The README is rewritten for founders: what Morpheus does for a store, the five live stores, an install that was run end to end on a clean copy, what it costs, how it compares with Shopify, WooCommerce, Medusa and Saleor, and what is not finished yet.
- croatia-experience.me is in the post-deploy smoke and in the accessibility audit; axe found nothing on its six audited pages.
- The quick start no longer tells you to run docker-compose.yml on a laptop: it is the Coolify manifest, publishes no port and needs passwords Coolify generates. The laptop path needs Redis and a two-line .env, and loads a sample store with morph_seed_demo.
- Store bootstrap's Try again link pointed at /dashboard/start/, a 404 since the page moved under /dashboard/apps/store_bootstrap/start/.

## v0.149.0 — 2026-11-09

**Tax is charged correctly: reduced rates, discounts, shipping and prices that include tax**

- A product can now pay a reduced rate: create a tax category (Books, Food), give it a rate per region, and pick it on the product form. A category with no rate in a region pays that region's standard rates. Until now no category rate could ever apply.
- Tax is charged on what the shopper pays: each line less its share of the coupons and member discounts. Carts with a discount paid too much tax before. Gift cards, points and store credit still never lower it.
- Products and variants marked not taxable pay no tax; before, they were taxed anyway.
- Every standard rate of a region applies, in priority order, and a compound rate is charged on the price plus the taxes before it. Before, only the first rate was charged. Check each store's tax regions: a region with two standard rates now charges both.
- New switch on the Tax page: charge tax on shipping. It starts off. The old checkbox on the Shipping page did nothing and is gone.
- New switch: prices include tax. The shopper pays the price as shown. The invoice, order page and order email say how much of it is tax, and the orders export and the purchase sent to analytics report that tax.
- Linda can create tax categories, put products in them and change these settings, each after your yes.

## v0.148.2 — 2026-11-09

**seed_croatia keeps every photo when a part fails**

- A public-domain photo has no licence page, and the seed stopped on the first one; it now credits the photo without a licence link.
- A replaced cover's file is deleted only once its part has committed, so a part that fails keeps every page's photo (the first live run left 13 places showing missing images).
- Commons downloads go out 2 s apart, wait out a 429 and say which store is asking, so a full run fetches every photo in about ten minutes.

## v0.148.1 — 2026-11-09

**Cancelled orders no longer say a download waits for payment**

- An order page showed "Waiting for payment" beside a digital item of a cancelled order. A cancelled or refunded order now shows no download state, as the Library already left those orders out.

## v0.148.0 — 2026-11-09

**Digital purchases arrive at once; audiobooks narrated by ElevenLabs, Studio or Qwen**

- A digital item downloads the moment the order is paid by card, or as soon as an order paid on delivery or by bank transfer is placed. It never waits for a shipment, and an order of downloads only offers no fulfilment on the dashboard.
- Every order page shows a Download button (and a player for audiobooks) next to its digital items, in all five themes; the account's Library lists every digital purchase with its state.
- The order history in the customer account showed no orders for anyone: it sorted on a date field orders do not have. It lists them again, with their dates.
- Audiobooks: choose ElevenLabs, ElevenLabs Studio (a project you can publish to ElevenReader) or Qwen TTS per book, make a short sample before the whole book, and follow the progress and any error on the product card. A long book is narrated in pieces that resume after a failure.
- Only the book's PDF is narrated, never the product description, and the full recording is private: buyers get it from their Library.
- Linda can check a book's narration (audiobooks.status) and start one with your yes (audiobooks.generate).

## v0.147.0 — 2026-11-08

**Croatia: hotel stars from the official register, and real photos with their credits**

- Hotel stars come from the Ministry of Tourism's register of categorised hotels. A special-standard or heritage hotel the register gives no stars (Lone, the Westin, both Sheratons) shows none, and six hotels carry their registered names.
- Each place and experience on croatia-experience.me shows a free Wikimedia Commons photo, and its page names the photographer and the licence. A photo the merchant uploads replaces it, and its credit goes with it.
- seed_croatia replaces only a bundled stand-in cover, recognised by its bytes, so an uploaded photo is never overwritten.

## v0.146.0 — 2026-11-08

**Search and AI answers: a cleaner sitemap and fuller product markup on every store**

- The sitemap lists what the store wants found: no Markdown copies beside the product pages, dates to the second, a date on every genre and topic page, and no topic with a single book (1,186 of dotbooks' 1,526 topics). Such a topic page now asks search engines not to index it, and its links still count.
- The sitemap index says when the main sitemap last changed instead of the time of each request, so search engines can trust it.
- Each edition of a book is described as its own item, as Google's shopping results read it: named after the book ("The Valley of Fear – Print"), with a photo and its barcode. Editions no longer claim to differ by book format, a value Google does not read.
- The store itself is described with the name, logo and contact e-mail from the general settings when the SEO settings leave them empty, the domain as its other name, and its return policy, so every page says what returns cost.
- A category or genre list counts every item it holds, and page 2 goes on numbering from page 1.
- Bing hears at once when a product, category or collection is deleted, and a CMS page is reported at its real address (it was reported under /journal/, where it does not exist).
- robots.txt names the answer bots it was missing: DuckDuckGo's DuckAssistBot, Meta's search indexer and fetcher, Amazon's Rufus and Alexa bots and Mistral's Le Chat fetcher.

## v0.145.0 — 2026-11-08

**Turnstile on every public form**

- The Cloudflare app's Turnstile now protects the contact page, forms built in Content, Do not sell, every newsletter sign-up (footer, page sections, pop-up), sign-in, sign-up, password reset and the emailed sign-in code, as well as the affiliate application.
- Each kind of form has its own switch on Settings → Turnstile; nothing is protected until Turnstile is on and both keys are set, and the checkout never asks for it.
- The widget stays invisible unless Cloudflare needs a click. A refused form keeps the visitor on the page with the reason.
- Every answer is checked the way Cloudflare's Turnstile Spin sets a backend up: it must be for the same form (`action`) and solved on the store's own address (`hostname`, never `localhost` or `127.0.0.1` in production), the token at most 2,048 characters. A siteverify that does not answer is tried once more with the same `idempotency_key`, then the form is refused. Until now any successful token passed, whichever site or form it was solved on.
- The nightly health check reports a secret key Cloudflare refuses (every protected form would refuse visitors) and a Cloudflare test key (it lets everyone through).

## v0.144.0 — 2026-11-08

**Croatia Experience: real places, experiences, hotels and events**

- A new command fills a Croatian store with 110 real places, 120 experiences, 152 hotels and 34 events across every region of Croatia. It refuses to run on any other store.
- Experiences are real activities at real places, priced at 2026 market rates and hosted by the store itself as Croatia Experience until local hosts join. Nothing carries reviews, a rating, a "was" price or a bestseller badge.
- Hotels are listed by real name, town, region and official stars, without rooms or rates. Their card says "Contact for price" instead of "from €0.00", and their page asks for the guest's dates and sends an enquiry.
- The hotel page now shows a confirmation after an enquiry or booking, on both travel stores; before, the guest saw nothing.
- A second run adds nothing and never overwrites an edit made in the dashboard. Every place was checked against Wikipedia's coordinates, and covers are still generic photos until real ones arrive.

## v0.141.2 — 2026-11-08

**Croatia: a lighthouse behind the search**

- The Croatia Experience home page shows a lighthouse on the Adriatic with mountains behind it, behind the search (photo by Daria Andraczko, Unsplash), in three sizes as WebP and JPEG.
- On a wide screen the photo's offset follows the screen width, so the lighthouse stays in view under the search from 1280 to 1920 px instead of hiding behind it or being cut off at the bottom.

## v0.141.1 — 2026-11-08

**dotbooks: the cover is big again on the product page**

- The product page's two columns were plain fr tracks, which never shrink below their content. The Recommended book rail in the details column is about 1160px of cards, so on a 1440px screen the details took 1152px and the cover shrank to a 96px thumbnail. The columns can shrink now: at 1440x900 the cover is 412x618, and it still fits on one screen with its thumbnails.
- On a phone the single column grew to the rail's width as well, the page was about 1000px wide, and the browser zoomed the whole product page out to fit. The rail now scrolls inside the page's own width.

## v0.141.0 — 2026-11-07

**Free downloads: a PDF priced 0 is free, and an order with nothing to pay is paid at once**

- A variant that ships nothing and is priced 0 (a PDF) is free: it goes through the cart at no cost in every currency, and its edition says Free on the product page. A variant that ships is never free; 0 there still means the product's price.
- An order with nothing to pay (a free download, or a cart a gift card covers in full) is confirmed and marked paid as it is placed: no payment step, straight to the confirmation page, download link at once. Stripe refuses an amount of 0, so such an order could not be placed before.
- A book with a free PDF is shown at its print price (no From); dotbooks' card says Print · Free PDF, and its product page opens on the printed edition.
- Shopping channel feeds leave a free download out (they refuse a price of 0); the paid editions keep their items.
- Product structured data offers each edition at the price it is sold at: printed editions priced 0 were published at 0.00 while checkout charged the book's price.

## v0.140.0 — 2026-11-07

**Leads you can find: a Leads tab in the CRM, and the ones without an account under Contacts**

- The CRM overview counted open leads while no page in the menu listed them (dotbooks: 341). CRM now has a Leads tab with search, a status filter and pages, and the Open leads number opens it at the open ones. The old list showed only the newest 200.
- Contacts → Leads lists the leads that have no account (newsletter signups, contact forms, chats), asked for through the new CONTACTS_LEADS hook, which the CRM answers. A converted lead, or an address that already has an account, shows as that account. Staff who may not read the CRM, and a store with the CRM switched off, get the tab as before.
- Leads stay leads: they are not turned into accounts, because an account made for a newsletter address would block that person's own sign-up.

## v0.139.0 — 2026-11-07

**A theme for croatia-experience.me, and the travel app follows the store's country**

- New croatia theme, copied from montenegro: Croatia Experience name and logo, an Adriatic blue palette, Croatian copy and an EN/HR language switch. The hero and share images are drawn placeholders until the store has photos.
- The travel app reads its country from the theme (booking_marketplace/country.py): regions, the address country in structured data (HR, not ME), search stop-words and page titles. A theme that names no country keeps Montenegro.
- Croatian at /hr/: locale/hr with 1,612 entries, Croatian dates and numbers.
- An investor page for Croatia with public figures from the Croatian National Tourist Board, the Croatian Bureau of Statistics and the central bank.
- Region fields take their choices from the store's country (migration 0016 changes choices only, no SQL).
- Montenegro's event pages now have a Serbian description.

## v0.138.0 — 2026-11-06

**Montenegro: a page for investors**

- Montenegro Experience has an investor page at /investors/ (and /sr/investors/ in Serbian), in the site's own design: the market, the opportunity, what the platform does, the business model, scenarios with a calculator, room to grow in the region, and how investment would be used.
- It shows only public figures, each with its source, and what the site lists today (experiences, stays, hosts, regions), counted live. It never shows bookings, enquiries, revenue or which booking steps are on.
- The page is shared by link: it is not in the menu or the sitemap, and search engines are asked not to index it. Other stores answer 404 there.

## v0.137.0 — 2026-11-06

**The cart and checkout run only the scripts the store put there**

- Security: the cart, every checkout step, saved cards and the membership card form now enforce a content security policy. A script runs there only when its tag carries that page's one-time code (a nonce), so a script slipped into a product description, a review or the database runs nothing where shoppers type a card or an address. Inline handlers and code evaluation are blocked too. The rest of the shop keeps the report-only policy.
- docs/CHECKOUT_SCRIPTS.md lists every script on those pages, who owns it and why (PCI DSS 4.0.1 requirement 6.4.3). A test renders each of those pages under every theme and fails when a script lacks the nonce or loads from an origin the list does not name.
- Montenegro: the header's account and mobile menus and the language switcher work without inline handlers, which the policy blocks. Removing a saved card asks for confirmation the same way on every theme.
- The themes load their animation and page-speed libraries at exact versions (motion 10.18.0, web-vitals 4.2.4).
- For app authors: a script a storefront block or template tag writes carries nonce="{{ csp_nonce }}" (docs/MIGRATING.md, v0.137.0).

## v0.136.0 — 2026-11-06

**The dashboard's styles ship with Morpheus, and its security policy allows no eval**

- The dashboard and the media picker load their Tailwind styles from the store itself, built ahead of time, instead of a script that compiled them in the browser. Pages look the same; a comparison of 361 dashboard pages before and after found no difference.
- Security: the dashboard's content security policy no longer allows scripts to evaluate code ('unsafe-eval') or load from the Tailwind CDN. Staff see product text, vendor copy and other untrusted content there, so this closes the way a stored script would run.
- For app authors: a Tailwind class in an app outside this repository renders only if the dashboard's stylesheet already has it (docs/MIGRATING.md, v0.136.0).

## v0.135.1 — 2026-11-05

**Accessibility fixes on every store, and the live audit checks all four**

- Montenegro: the experience page's date, time and guests fields, the review rating, the hotel filters and the host form's add-ons now have names a screen reader reads out; the footer's titles no longer skip a heading level; the gift banner's label is readable on its dark background; the header, menu and breadcrumbs are named.
- Supernatural: the home hero's panels use markup screen readers accept, and a product card no longer reads its name twice (the cover is decorative beside the title). The shop's search box is named.
- Irving Survival: the status bar at the top is a named region, and product cards read their name once.
- Every theme: the promo code field on the one-page checkout, and the address type and return reason in a shopper's account, are labelled. CMS forms tie each label to its field.
- The automatic accessibility check after each deploy now covers all four stores, not only dotbooks, and checks before a deploy keep every theme's lists, menus and headings in order.
- Security: oauthlib, used by social sign-in, is updated to 4.0.1 for a newly published advisory (CVE-2026-49272).

## v0.135.0 — 2026-11-05

**Express checkout on the cart page and a shorter checkout form**

- While Stripe is set up, the cart page shows Apple Pay, Google Pay and Link buttons, so a shopper can pay from their wallet without filling in the checkout form. Settings → Payment gateways switches them off, or ask Linda.
- The wallet shows the total for the address it shares, with your shipping rates and tax, and the order is placed only for exactly that total. A declined wallet payment finishes on the checkout's payment page.
- A cart holding a download stays with the checkout form while the digital-content acknowledgement is on, because only the form can ask for it. Apple Pay also needs your domain registered with Stripe.
- Both checkout forms, in every theme, now ask for eight things up front: email, name, street, city, region, postal code and country. The apartment line and phone number open with a click, and stay open when they hold something.
- Country is a list, starting from your store's country, in the shopper's language (Serbian in Latin script).
- Fixed: the one-page checkout forgot a signed-in shopper's saved address and the store's country on the first visit.

## v0.134.0 — 2026-11-04

**Product safety details on every product page (EU GPSR)**

- A new Product safety app: a product's manufacturer (name, postal address, email or website), its responsible person in the EU, its warnings and a link to instructions or a safety sheet, entered in a Product safety card in the product editor.
- Settings → General → Product safety holds the store's own details as manufacturer and responsible person. A product sold as goods that names none of its own shows them; a service or a download never does, and a party always comes whole from one place.
- The product page shows a "Product safety information" section under the description when there is something to show (Serbian translated), and its structured data names the manufacturer.
- Linda reads a product's safety details with products.safety_info and fills them in with products.set_safety_info, after your yes.
- Product codes (GTIN, MPN, ISBN) stay in the product's identifier fields. Shopping feeds do not carry these details yet.

## v0.133.0 — 2026-11-03

**Product text written with AI is marked on the product page**

- When Linda or an AI worker writes a product's description, short description, meta title or meta description, when Draft with AI or Rewrite on the product page is saved, or when a bulk AI rewrite changes it, that text is marked as written with AI. Text another system sends with an access token is not marked: nothing says a model wrote it.
- A marked description says so in a form machines read: an element under the description, and in the page's structured data the text as a CreativeWork with schema.org's digitalSourceType for content a trained model generated. A sentence shoppers read is optional: Settings → AI → "Say so on the product page", off by default.
- The product page in the dashboard has a "Written with AI" card showing which texts are marked and who wrote them; untick a box once a person has written that text. Linda can read the marks (products.ai_written) but cannot remove them.
- The AI Act evidence report and its CSV list the text marked in the period. Translations and images are not marked yet.

## v0.132.1 — 2026-11-02

**The three apps folded into payments and post-purchase leave no records**

- The switches and stored settings of the removed cash-on-delivery, fraud-check and confirmation-page suggestion apps are deleted. v0.132.0 had already copied their settings to payments and post-purchase, where they keep working unchanged.
- A store can still go back to v0.132.0; going further back needs the pre-deploy backup.

## v0.132.0 — 2026-11-02

**Cash on delivery, the test payment and the fraud check are part of payments**

- Payments now owns cash on delivery and the staff-only test payment, which were a separate app. Their settings are on Settings → Payments → Payment gateways; dotbooks' cash-on-delivery instructions were carried over as written.
- Every new order's fraud score (repeat orders from one IP address or email, mismatched countries, refund history, an unusually large first order) is now shown in a Fraud check card on the order's page, and Linda can read it. It was written to every order and shown nowhere. It still holds or cancels nothing.
- The suggested product on the order confirmation page is part of post-purchase, with its settings on Settings → Marketing → Post-purchase.
- Two fraud settings that did nothing (an auto-reject score and a card-number list no payment ever filled) are gone.

## v0.131.0 — 2026-11-02

**Search suggestions show what was typed, with categories, genres and authors**

- The search dropdown on dotbooks, Supernatural and Irving suggests products whose names start with the words typed, then products whose text, author or SKU does. It used the full results page's semantic ranker, which finds a neighbour for any query: "dune" and "orwell" suggested the same six unrelated books, and "wat" on Irving missed every water filter. Answers took 350–660 ms live and take 4–41 ms against the same databases.
- Above the products the dropdown lists the categories and collections whose names match, each with its product count; one with nothing in it is never suggested. Apps add their own landing pages through the new SEARCH_SUGGESTIONS filter: book_product adds genres and authors on dotbooks.
- Arrow keys move through every row, and each group is labelled for screen readers. Enter still opens the full results page, which keeps the semantic ranking.

## v0.130.2 — 2026-11-02

**Montenegro blog posts read like articles**

- A blog post on montenegro-experience.me is wider (736px of text, was 568px) and set in the body sans at 18px with 1.8 line height; it was the display serif at 17.6px.
- Headings have a scale and room: h2 about 33px with 52px above, h3 about 23px with 36px above. Paragraphs, lists (with bullets again), figures, captions, quotes and tables get their own spacing; Tailwind's reset had taken every margin off the post's markup.
- The post's date line and the Blog link above the title read in the theme's muted and primary colours; both pointed at a colour variable the theme redefines as a bare HSL triplet.

## v0.130.1 — 2026-11-01

**Real email addresses in the dashboard, and a readable CRM inbox**

- Staff see real email addresses across the dashboard again: Cloudflare no longer replaces them with "[email protected]".
- The CRM inbox and Support chat no longer open a column of empty boxes on the right, and real confirmations such as "Thread closed." show again.
- Email subjects and recipient names read as written ("Potvrda rezervacije", not "=?UTF-8?…?="), mail already in the inbox included.
- An email shows its text, links and layout without styles, scripts or images; long lines wrap inside the card, and the quoted earlier message folds under "Show quoted text".
- A reply goes to the other side of the conversation, keeps a single "Re:", and stays in its thread; a thread reads in time order.
- Sync now says how many messages arrived or which mailbox could not be reached; a mail account port that is not a number is an error, not a crash.
- Support chat bubbles are readable in dark mode and keep long words inside the bubble.
- A lead keeps its name, phone and company when the same email signs up again (a newsletter signup used to blank them).
- "Newsletter signup" items in the home page's activity feed open the leads list instead of a page that did not exist.

## v0.130.0 — 2026-11-01

**Printable invoice and packing slip**

- The invoice prints your business name, address and VAT or tax number, set under Settings → Payments → Checkout, cart & invoices; until they are set, the invoice tells staff where to add them (on screen only).
- Each tax rate is its own line on the invoice ("VAT 20%"), kept on the order at checkout and shown only while the lines add up to the order's tax. Orders placed before this version show one tax line.
- A packing slip for every order: what goes in the box and where it goes, with no prices. It lists the items still to send, one shipment (from the Fulfillments list), or the whole order once everything has been sent; digital items are counted, not packed. Print it from the order's More menu, the Fulfillments list or the fulfil form.
- Both pages print on the printer's own paper size (A4 or Letter) with proper margins and repeated table headings; Save as PDF in the print window keeps a copy.
- Linda: orders.documents gives the links to an order's invoice and packing slip (read only).

## v0.129.1 — 2026-11-01

**Morpheus says it is in beta; ugc_reviews' empty tables are dropped**

- The dashboard shows a Beta label next to the version, in the sidebar and on Settings → Version & updates, because Morpheus OS is not finalized yet. The version number keeps its form, so updates and automatic rollbacks work as before. The README carries a beta badge, and new GitHub Releases say beta in their title.
- The two empty tables the removed ugc_reviews app left behind are dropped, together with what was left of it and of trust_signals in the store's records.

## v0.129.0 — 2026-10-30

**Reviews own the trust strip; two apps that never worked are gone**

- The rating, verified-buyer share and recent-purchases line under a product's price is now part of the Reviews app (it was the trust_signals app). Its six settings show on Settings → Storefront → Reviews; before, that screen showed no fields at all, so every store ran on the defaults.
- The strip is translated, with Serbian entries, and the recent-purchases line is worded per visitor's language instead of being cached in whichever language rendered it first.
- ugc_reviews is removed: it never had a way to add a customer photo or video, and its two product-page blocks showed nothing. Its tables are dropped in the next release.
- The store now has 100 apps, 94 of them on by default.
- Two packages move to releases that fix newly published security issues: pypdf 6.21.4 (reading PDFs for previews and audiobook text) and graphql-core 3.3.1 (the API). Neither adds a database migration.

## v0.128.0 — 2026-10-29

**Sales show the lowest price of the 30 days before them, and shipping pages show real costs**

- Every price change is now recorded, however it was made: the product form, Linda, a scheduled price, an import or a booking listing. Each store starts with the price every product and edition had at its last save.
- A product on sale shows the lowest price it had in the 30 days before the reduction, under the price on every theme and on Montenegro's experience pages, as the EU's price-indication rules require. The line appears only when the recorded prices prove it; for an edition it follows the one the shopper picks. Linda can read a product's price history, and the GraphQL API has lowestPriorPrice.
- dotbooks' shipping page listed $5, $14, $18 and $28 rates and free shipping over $40, and its about page repeated the $40 promise, while no store has a shipping rate set up and checkout charges nothing for shipping. The page now lists the rates set up under Shipping, with cost, delivery time and free-shipping threshold, and until there are any it says checkout shows the cost for the shopper's address.

## v0.127.2 — 2026-10-29

**Seventeen Python packages updated**

- The packages the stores install move to their current releases, among them django-allauth 65.20.0 (sign-in), django-money 3.6.2, django-mptt 0.19.1 (categories), strawberry-graphql 0.336.2 with strawberry-graphql-django 0.93.0 (the API), and the OpenAI 3.35.1 and Anthropic 1.15.0 SDKs. None of them adds a database migration, so the previous release still runs on the same database.

## v0.127.1 — 2026-10-29

**GA4 sees the product page's price**

- view_item and view_item_list from a product page or listing now carry the shown price and currency. The page renders the product as a GraphQL dict whose price is {amount, currency}, which the tag read as 0 in USD; the browser tags made it visible once they started loading in v0.127.0.

## v0.127.0 — 2026-10-29

**GA4 and Tag Manager measure on every store**

- GTM or GA4 now load on every theme from the tracking app; Montenegro had a container set and none on its pages, and a GA4 measurement ID alone loaded nothing.
- The tags get the visitor's consent decision (Consent Mode update), so GA4 no longer runs on denied defaults after a visitor accepts.
- Server-side events carry the visitor's own GA client and session IDs, and the order keeps them for the payment webhook, so purchases keep their traffic source.
- Cross-domain measurement, server-side GTM, the hashed user ID, path and user-agent filters, and debug mode now do what their settings say.
- Product views are counted once: by the browser's tag when there is one, otherwise by the server.
- A page rendered for one visitor's consent choice is never cached at the edge for everyone else.

## v0.126.1 — 2026-10-28

**Irving's catalogue reads as a demo collection**

- On beta.irvingsurvival.com, products that are not on sale yet now say "Irving Survival demo collection" on product cards and the home page bundles, instead of "Pre-launch preview".
- Their product pages now open with "Irving Survival demo catalogue" instead of saying the product is not available to order. They still have no add-to-cart button.

## v0.126.0 — 2026-10-27

**Staff notifications stack repeats and can be snoozed**

- Repeats of the same thing now stack: the same product running low again, or the same automatic task failing again, adds to the notification you haven't read yet, with a count, instead of adding another one. Open a stack to see the earlier ones.
- Every notification has a level. Warnings get an amber edge, urgent ones a red edge, and the bell's counter turns red while something urgent is unread. Out of stock is urgent; low stock, return requests and failed automatic tasks are warnings.
- Snooze a notification for an hour, until tomorrow morning or for a week, and it comes back to the top of your inbox, unread. Archive one to take it out of the inbox without losing it. The Notifications page sorts them into Inbox, Unread, Snoozed and Archived, and filters by level and kind.
- Each staff member chooses which kinds of notification they get, on the new Notification settings page or straight from the bell.
- The bell refreshes its counter by itself every 30 seconds while the dashboard is open, and you can read, snooze, archive or mute a notification from the bell without leaving the page.
- Every staff member now sees their own notifications whatever their role. Before, the list needed an admin's permission, which would have hidden an inventory manager's low-stock alerts once roles are enforced.
- Linda can list your notifications and, once you say yes, mark, snooze, archive or mute them for you.

## v0.125.0 — 2026-10-27

**The all-books page loads faster**

- The Topic and Author filters on the all-books page load their full lists when you open them, instead of with every page view. The page is about a quarter smaller (305 KB, was 404 KB) and the server answers it about a third faster, and the filters work as before: the same choices, counts and search box. Without JavaScript, each filter links to its full list page.
- Book covers in product grids and carousels are sent at the size the screen shows them, so pages download less.
- Product lists ask the database far less for books sold in several formats: dotbooks' all-books page made 127 of its 180 queries just to show prices.

## v0.124.1 — 2026-10-27

**Deploy checks wait for the new code**

- After a deploy, the store checks now wait until every store runs the code just pushed, not only the same version number. A change that kept the version used to be checked before the stores had switched over, so the speed and accessibility audits sometimes hit a store mid-restart.

## v0.124.0 — 2026-10-26

**Apps a theme needs stay on, and tokens ask before bigger changes**

- An app the store's theme is built on can no longer be switched off while that theme is active. Switching off Bookings on the Montenegro store used to break every page; the Apps page and Linda now refuse and say why.
- An API token now needs your tick before it can adjust loyalty points, delete a review or cancel a subscription, like every other change that deletes, cancels or refunds. Everyday changes still run on the token's permissions.
- API tokens can no longer write or delete what Linda remembers about your store. Linda saves a fact only when you say yes in a chat.

## v0.123.2 — 2026-10-23

**Staff signing in with a password are asked for their authenticator code too**

- Staff with two-factor sign-in turned on were not asked for their authenticator code when they signed in with a password instead of the emailed code. They are now, on every way of signing in. Shoppers sign in as before.

## v0.123.1 — 2026-10-23

**Save for later's empty tables are dropped**

- The three tables the Save for later app left behind are dropped when they are empty, with its migration record and its switch. One that still holds rows is kept, and the upgrade logs it.

## v0.123.0 — 2026-10-22

**Save for later is gone; Wishlist keeps saved and shared lists**

- The Save for later app is removed. It shipped switched off on every store and never worked: the button it added to the cart did nothing. Wishlist keeps saved and shared lists, and back-in-stock alerts are Inventory's.
- Wishlist's pages use words that fit any shop instead of the bookshop's ("Nothing saved yet", "Browse the shop"), and its "Save to wishlist" button shows in Serbian on Serbian product pages.

## v0.122.1 — 2026-10-22

**The empty tables the removed apps left behind are dropped**

- The tables the ten apps removed in v0.122.0 left behind are dropped when they are empty. One that still holds rows is kept, and the upgrade logs it; on Postgres it lets go of the customers, orders and channels its rows name, so those can still be deleted.
- The Experiments app's own draft checkout_flow experiment, which no visitor ever saw, is deleted first, so it keeps no table.
- The tables of the dead models in the apps that stay are dropped whatever they hold, the old error log's rows included.

## v0.122.0 — 2026-10-22

**Ten apps that stored nothing and showed nothing are gone**

- One-click checkout, Rich post-purchase, Smart shipping, Referrals, Experiments, Functions, Environments, the Journal editor, Brand kit and Lumina are removed. Shoppers lose only dotbooks' "Write a book" footer link; Supernatural's journal is its CMS pages, which stay.
- dotbooks' Lumina page is now a regular page at /p/write-a-book/, and /create/ redirects there.
- The Brain page no longer has a Daily Reports tab; nothing ever filled it.
- For developers: five GraphQL fields of the two removed API apps are gone (docs/MIGRATING.md).

## v0.121.0 — 2026-10-22

**A store an update leaves down goes back to the previous version by itself**

- If an update leaves a store down for several minutes, it is put back automatically on the version it ran before, and its operators get an email: which version failed, which one runs now, and where the data from just before it is.
- After every update that comes up, a check confirms each store can still be watched this way.
- Error, health-check and rollback emails go to the addresses in `ERROR_ALERT_EMAILS` when it is set. Until now that setting was ignored and they always went to the store's superusers.
- Settings → Version & updates says when a store was put back. Until a fix is released, do not redeploy the store from Coolify: that would deploy the failed version again.
- The PDF library (pypdf) is updated to a version that fixes a newly published security issue.

## v0.120.1 — 2026-10-21

**Security updates for image handling**

- The image library (Pillow 13) and the list of trusted certificates (certifi) are updated to versions that fix newly published security issues. Photos and pictures work as before.

## v0.120.0 — 2026-10-21

**Restore a backup from the dashboard**

- A superuser can now put the store's data back as it was when a backup was made. Settings → Version & updates lists the nightly backups, those made before an update and those made before a restore. Before anything happens, it says what will be replaced, such as the orders placed and the customers who signed up since, and asks for the store's name.
- A restore changes everything or nothing. The store first backs up its data as it is, so a restore can be undone the same way, and shows everyone a "restoring" page while it runs.
- Fixed: when the database restarts, or a restore ends its connections, the next pages no longer fail. Each connection is checked before it is reused.

## v0.119.0 — 2026-10-20

**Dashboard pages use the full width, and an update keeps the previous version working**

- Every dashboard page now uses the full width of the window. Some pages used to stop at a narrow column while others were wide.
- A new version can no longer change the database in a way the version before it cannot run on: removing or renaming a column or a table, raw SQL, or a new required column with no default in the database. So the store can always go back to the version before. A change like that now ships in two versions.

## v0.118.0 — 2026-10-19

**Safe deploys: the database is backed up before any update that changes it**

- Before an update that changes the database, the store now backs the database up first and keeps the last five of these backups. If the backup fails, the update stops before changing anything.
- Settings → Version & updates shows the version the store runs, its commit, when it was installed, and the newest of those backups.
- On stores that update when a new version is released (all of ours), that page no longer offers Check for updates and Update now buttons that could not work there; it says so in one line, and Linda says the same.
- Fixed: the web container had no permanent backup folder, so a backup made from it was lost at the next deploy.

## v0.117.0 — 2026-10-19

**Edit vendors from the dashboard**

- Dashboard → Vendors has an Edit button on every vendor and on each vendor's page: change the name, web address, description, logo and whether the vendor is active. A new web address keeps the old one working, so links and search results still reach the vendor's page.
- Linda can list your vendors and change one too, and asks you before she saves.
- Supernatural's product cards keep their names level when a product has no category.

## v0.116.1 — 2026-10-19

**Supernatural's home page: content between the carousels, larger type, and cards that name the shelf**

- Between the carousels: a strip of the shop's standards, the guides as numbered cards, and the standards band, with the shelves last.
- Text is about 6% larger across the shop.
- Every product card shows its category above the name and two lines of its description, in carousels too.

## v0.116.0 — 2026-10-19

**Qwen Cloud for AI, stories out of search when you want, and faster AI feeds**

- Qwen Cloud (Alibaba) is a new AI provider in Settings → AI: add its key and pick qwen-plus, qwen-max or qwen-flash. Linda can run on it too, and its cost counts toward the daily AI spend cap.
- Settings → Web Stories has a new switch to keep every story out of search engines, so stories don't compete with your product pages there; they still play and their links keep working.
- Supernatural's grey text now passes the colour-contrast check in the footer, the cookie banner and reviews.
- The product feed for AI shopping assistants (/ai/products.json) is rebuilt in the background, so it no longer takes several seconds for the first visitor after it expires.

## v0.115.2 — 2026-10-19

**Home page carousels that look like the shop's own rows, four products to a row on Supernatural**

- A carousel block now looks like the shop's own product rows, with Add to cart on every card. A carousel limited to one category also shows its subcategories, puts products with a photo first and links to the category with "See all"; "New in" links to the newest products.
- "Best sellers" stays hidden until something has sold in the last 90 days, instead of showing new products under that heading.
- Supernatural's home page rows show four products on a desktop (they showed seven) and three on a tablet.

## v0.115.1 — 2026-10-18

**Uploaded photos show the picture you uploaded, and two stores' sitemaps keep their pages**

- A photo added to a product after another was deleted could show the deleted picture in the dashboard and on the shop, because it got the same file name. Every upload now gets a name of its own: the product's title plus a short random part.
- On Supernatural and Irving the sitemaps sometimes left out the shop's own pages (the shop, categories, staff picks, journal, about, contact, shipping and returns) since 14 October. Fixed.

## v0.115.0 — 2026-10-18

**Help inside the dashboard for every app**

- Help (/dashboard/help/) explains every app: what it's for, how to set it up and common tasks, from a guide in the app's own folder, plus where its screens and settings are and what Linda can do there, read live from the running store.
- Search across all of it from the Help page; every dashboard page links the help of the app it belongs to, and the Apps catalogue shows each app's one-sentence summary.
- Linda reads the same help (help.apps, help.read) before answering how to do something, for every staff member whatever their role.
- Every guide is checked in CI: an app without a guide, or a guide that links a page or setting that no longer exists, fails the build.

## v0.114.1 — 2026-10-16

**Book cards that name the book, and a share preview that shows the cover**

- dotbooks book cards name the genre, the author and the formats (Print · PDF · Audiobook), with a larger title and a typeset cover for a book without one; the grid adds no query per card.
- The SEO card's share preview shows the product's cover when no share image is set, as the shop does, and follows the gallery as photos are added, reordered or removed.

## v0.114.0 — 2026-10-16

**Better book filters on dotbooks**

- All books: filter by genre, topic, author, format (print, PDF, audiobook) and length, several values each, with a book count next to every choice.
- Chosen filters show as removable chips; on a phone the filters open in a sheet; every filtered view is a link you can share.
- One search, in the header: the all-books page keeps a header search while you filter, and has no search box of its own.
- New sorts: Title A–Z, Author A–Z, Shortest, Longest.

## v0.113.0 — 2026-10-15

**Nothing leaves the store without consent; AI stops when you say stop**

- Conversion APIs (Meta, TikTok, Pinterest, Snapchat, Reddit), GA4 server events, the Google Ads tag and Meta audience sync send only what the shopper agreed to; the order records the choice at checkout. Stores that don't ask for consent are unchanged.
- Every AI call obeys the kill switch and the daily spend cap, including page help, the brain, the briefing, autopilot, self-improvement, description fill, embeddings and narration; their spend now counts.
- Crawlers and visitors browsing pages no longer cost a session write or lose the edge cache (a shopper's product views still keep a recently-viewed list); expired sessions are cleared daily.
- Merchant webhooks: one POST per event after commit, in one shape; staff-entered URLs must be public and redirects are not followed.
- Attribution: ROAS reads one 30-day total (was ~31x), and Facebook/Instagram traffic counts as Meta.

## v0.112.0 — 2026-10-15

**Search finds what visitors type**

- On Montenegro, search matches every word in any order (“kayak kotor”), with or without accents or Cyrillic (zabljak, Жабљак), in Serbian (kajak), with a typo (kayac) and with a possessive (Kotor's), and shows the best match first.
- A date shows only the experiences with a seat left that day, and the category links in the menu find their experiences again.
- Suggestions appear as you type: experiences, places and categories.
- One search bar on the home page, the experiences and the shop; on a phone it folds into one line that opens full screen.
- The results page says what you searched for, with removable filters, close matches, and popular categories when nothing matches.
- Searches now show in search analytics, and suggestion requests no longer count as page views.

Measured on the store's 142 live listings, before (the live site, 2026-10-14) and after:

| Search on montenegro-experience.me | Before | After (top result) |
|---|---|---|
| `kayak` | 7 | 7 — Kayak and Snorkel Tour to Sveti Nikola Island, Budva |
| `kayak kotor` | 0 | 4 — Sunset Kayak Tour on the Bay of Kotor |
| `rafting tara` | 0 | 9 — Half-Day Tara River Rafting in the Tara Canyon |
| `sunset budva` | 0 | 3 — Budva Riviera Sunset Cruise to Sveti Stefan |
| `blue cave tivat` | 0 | 6 — Full-Day Blue Cave and Beaches Boat Trip from Tivat |
| `wine tasting podgorica` | 0 | 6 — Šipčanik Wine Cellar Tour and Tasting, Podgorica |
| `kajak` (Serbian) | 0 | 7 — Kayak and Snorkel Tour to Sveti Nikola Island, Budva |
| `kayac` (a typo) | 0 | 6 — Kayak and Snorkel Tour to Sveti Nikola Island, Budva |
| `zabljak` | 0 | 15 — Durmitor Ring Jeep Safari from Žabljak |
| the menu's Water Sports link | 0 | 32 |
| Where: Kotor Bay | 41 | 41 |
| a date | ignored | only experiences with a seat left that day |

## v0.111.3 — 2026-10-14

**Site search finds experiences again**

- On Montenegro the site-wide search (/search/, used by browsers and OpenSearch) sends a query to the experiences again; since v0.109.0 it had landed on the empty goods page.

## v0.111.2 — 2026-10-14

**Experience cards lead with the name**

- On Montenegro's experience and shop cards the experience's name is now the title and the location sits below it; titles use the heading level each page's outline calls for, and each card's link text is just the name.

## v0.111.1 — 2026-10-14

**Clearer menu groups**

- In the dashboard menu, a page of its own that follows a group of pages is set apart by a thin divider, so it no longer reads as part of the group above it.

## v0.111.0 — 2026-10-14

**CRM in the menu, sections fold open**

- CRM is its own entry in the dashboard menu, next to Customers: Overview, Inbox, Support chat, Pipeline and Tasks.
- Every menu entry with more than one page folds open to them again, grouped as the page's tabs are; the section you are in opens by itself and the others stay as you left them.
- The tabs and pages are unchanged; when the menu is narrowed to icons, the page links hide.

## v0.110.0 — 2026-10-14

**Experience pages answer first**

- Every experience page opens with a short answer of what, where, how long and for whom, then the facts at a glance: duration, group size, languages, meeting point, cancellation.
- Guest questions sit in the page before the reviews; each experience links the places of its region; the Reviews heading rates only reviews from a real booking.
- Search engines see each experience as a trip with its itinerary, and a price only where the page shows one.
- The product editor and Janus edit an experience's itinerary and guest questions.
- A long name or summary typed in the product editor no longer stops the experience page from updating, and a host's price edit keeps the product's formatted text.
- New apply_listing_content command writes listing copy with a backup that restores it.

## v0.109.2 — 2026-10-14

**Experiences edit like products**

- The product editor shows an experience's basics again: name, address, SKU, short and full description, category, host, price and was-price.
- An experience's page takes its title and description from the product's SEO panel, so the page says what the editor previews.
- Text formatted in the product editor (bold, lists, headings) shows formatted on the experience page; feeds and structured data get clean plain text, and a host's price change keeps the formatting.

## v0.109.1 — 2026-10-14

**Faster storefront pages**

- Repeated GraphQL queries are parsed and checked once instead of on every call (about 5 ms saved per query; a storefront page sends several).
- The product list's filters cost four database queries however many filters a store has (they cost three per filter).
- CMS page sections, menus, blocks and forms no longer re-run every page-wide lookup (store settings, market, cart, navigation) once each.
- Seven code files nothing used are gone, and the test suite keeps uploads in memory instead of filling media/.

## v0.109.0 — 2026-10-14

**Experiences are products**

- Every experience and local good on a booking store is now a product in Dashboard → Products, with a Booking details card: type, region, place, duration, languages, group sizes, meeting point, highlights, what's included, what to bring and the cancellation policy.
- Edit on a booking page opens the product editor; the listing editor keeps the listing photo, web address and Top pick, and a tab left open there can no longer overwrite the product. Linda's product tools and listings.update change the same product.
- Experiences stay off every shopping surface (product grids, feeds, sitemaps, llms.txt, the AI feed, upsells, Merchant Center and Meta catalog pushes) and cannot be added to a cart; /products/<experience>/ leads to its booking page, even after the product is renamed.
- The product's web story shows on the booking page.
- For every store: the product editor kept non-USD products in USD on save (now each product keeps its currency, and a variant sells in its product's); bulk activate, draft and archive now save each product, so search, caches and linked listings follow.
- New command: manage.py link_listing_products --backup <file> (--dry-run lists what it would do).

## v0.108.0 — 2026-10-13

**Marketplace listings in the dashboard**

- Products → Listings shows every experience and local good your marketplace sells, from every host, with an editor for all of them.
- On a listing's page, the staff bar's 'Edit this listing' now opens that editor in the dashboard.
- Linda can find listings and change them, with your yes.

## v0.107.2 — 2026-10-13

**New styles reach visitors right after a deploy**

- Stylesheets and scripts now get a new address whenever they change, so a store behind a CDN shows a design change as soon as it is deployed instead of hours later.

## v0.107.1 — 2026-10-13

**Montenegro category strip polish**

- The category strip on Montenegro's home page is one compact row, and the gap under the hero is gone.

## v0.107.0 — 2026-10-13

**Montenegro storefront: fixes and honest ratings**

- The category bar no longer pins over the page while scrolling, the search box fits its text and shows 'Any date', and the hero buttons are readable.
- Ratings, review counts, Superhost and guest quotes now come only from reviews left after a real booking; the 'Loved by 10,000+ customers' and '500+ experiences' lines are gone.
- Footer social icons appear only for profiles the store has, and there is one language switcher.

## v0.106.5 — 2026-10-13

**Edit marketplace listings from the storefront**

- On a marketplace store (Montenegro), the staff bar on an experience or local-goods page now has 'Edit this listing', and staff can change any host's listing in the listing editor.

## v0.106.4 — 2026-10-13

**Forms work on cached pages**

- On a store whose pages are cached by its CDN (Montenegro), a new visitor's form posts failed with a security error, including the cookie banner's Accept all. Every storefront form now uses the visitor's own security token.

## v0.106.3 — 2026-10-13

**Valid AMP pages for journal posts**

- Journal posts' AMP pages now pass Google's AMP validation: images keep their own size once and drop an attribute AMP does not allow. Search Console reported this on Montenegro; it applied to every store.

## v0.106.2 — 2026-10-13

**CI fix**

- A dashboard test now checks the Bookvault column by its label, after the phone layout gave the column a class. No change for merchants.

## v0.106.1 — 2026-10-13

**Safer error log, and quieter logs**

- The error log never stores secrets: API keys, tokens and passwords in an error's text are removed before it is saved or emailed.
- Old errors close by themselves after two quiet weeks, so the error page lists what is broken now; one that comes back shows as regressed.
- When Linda cannot answer (a timeout or a crash), it is recorded as an error and reaches the daily email.
- Less noise: harmless browser messages and repeated server warnings at start-up are gone, and the products table fits a laptop screen.

## v0.106.0 — 2026-10-13

**A cleaner dashboard in light and dark mode, and full category descriptions**

- Dark mode now covers the whole dashboard: checkboxes, menus and scrollbars match, cards stand out from the page, and status labels are easier to read in both modes.
- Nothing hides any more: the products list fits the screen again, the Linda button no longer covers the last row, and on a phone the search, buttons and order and product lists fit.
- Plainer words: the order timeline says Delivered and Shipped, empty boxes say so, Linda's Pulse shows formatted text, the home page greets you by name, and number badges stop at 99+.
- Linda's section has fewer tabs: Activity, Observability, AI Act evidence and Proposals now share one Oversight tab.
- Categories have a full description below their products, written with the same editor as product descriptions; the short description stays as the intro above them. Linda can write both.
- Linda's Pulse no longer repeats the same alert: one store had collected over a thousand copies of one abandoned-cart card.

## v0.105.0 — 2026-10-13

**Linda can report Morpheus bugs to the Morpheus team, and works within each person's role**

- Linda writes up a defect she finds in Morpheus itself (what is wrong, where, and how it was or could be fixed) on the new AI → Reports page. Words, never code, and nothing leaves the store on its own.
- The owner reviews and edits a report, then sends it: GitHub's new-issue form opens filled in, in the owner's own browser and account, with emails, phone numbers and IP addresses hidden. The store holds no GitHub token.
- When a store enforces staff roles, Linda only does what that person's role allows on the dashboard: an inventory manager's Linda can adjust stock but cannot switch apps off, change settings, install updates or refund. Under the default 'log only' nothing changes, and owners keep everything.

## v0.104.1 — 2026-10-13

**A reasoning model no longer returns a blank reply to background agents**

- AI: when a reasoning model spends its whole budget thinking and returns nothing, background agents (the daily briefing, bulk workers) now retry once with more room, as the dashboard's AI already did. They no longer get a blank answer.

## v0.104.0 — 2026-10-13

**AI obeys your guardrails everywhere; old learned-skills loop removed**

- AI: switching AI off, or reaching today's spend limit, now also stops the dashboard's Generate buttons, the Pulse rewrite, product classification, store setup and bulk copy. They say why instead of running.
- AI: those calls now count toward the daily spend limit, which used to see only the agents.
- Bulk rewrite, translate and expand of product copy work again; every product used to fail.
- Linda: the old learned-skills system and its post-run review are removed. Janus has its own skills, shown under Authored skills.

## v0.103.0 — 2026-10-13

**Shop memory is Morpheus's own layer; Janus keeps its learning**

- Linda: what she knows about your store (its positioning, your preferences) is now the shop memory, given to every conversation as "what you know about this store".
- Linda can propose a fact about your store; it is saved only when you confirm it. A superadmin can see and edit the shop memory on the dashboard.
- The old background learning loop no longer writes generic notes and tool gaps into the shop memory. Janus keeps its own learning separately, so your store's facts stay clean.

## v0.102.0 — 2026-10-13

**Linda's chat is interactive: her words, questions with buttons, Approve for changes**

- Linda: while she works, the chat shows what she says before each group of steps, a running token count, and when the AI provider fails, its status and whether she tries again.
- Linda: she can ask you a question with up to four answer buttons under her reply. A click answers her question; it never approves a change.
- Linda: a change waiting for your yes shows as a card with the exact change and Approve or Decline, and the step reads "Waiting for your approval" instead of failed.
- Errors: a provider error with a fresh request id each day is now one group instead of one per day, and Safari's harmless view-transition abort is no longer recorded.
- AI Pulse: the morning rewrite of the dashboard's insight cards may take up to 90 seconds per card, so a reasoning model no longer times out (Irving).
- Apps: linda_generated is deleted. It loaded an empty package and could never hold anything again.

## v0.101.0 — 2026-10-12

**Sold files stay private, and the shop makes no promises it does not keep**

- Security: a digital product's file can no longer be downloaded from its public address. Buyers download it through their download link, and staff can still open it.
- Flipbook: the preview shows a PDF of the book's first pages, made on the server, instead of linking the whole file.
- Checkout: the second checkout form that appeared under the real one, with "Pay USD 0", is gone. Its app, checkout_experience, is deleted.
- Refunds: marking an order refunded from Linda or the API now records a refund, gives back gift card and points balances and sends the refund event, like a refund made through the store.
- Shop: the cart's free-shipping bar is gone (it always said 40 USD to go), the dot_books and montenegro themes no longer promise free shipping over $40 or €40, and the returns block no longer promises shipping within 48 hours.
- Feeds: the OpenAI feed publishes a return policy only when the merchant sets one, and the six channel feeds use the store's name when no feed title is set (they all said "Dot Books").
- Reviews: a review from a customer who paid for the product is published at once and marked as a verified purchase. Other reviews wait for the merchant's approval.
- Shop: the footer's Membership link appears only once a membership plan exists, and the empty membership page is not indexed. Recommendation rails and customer photo blocks no longer show a heading with nothing under it.

## v0.100.0 — 2026-10-12

**Categories include their subcategories**

- Shop: a category page and the shop's category filter now list the category's own products and those of all its subcategories (switched-off subcategories excluded).
- Shop: the Category dropdown on the products page shows every subcategory, indented under its parent, in all four themes.
- Dashboard: the category list counts each category together with its subcategories, and shows how many products sit in the category itself.
- API and Linda: filtering products by category in GraphQL and in Linda's product tools includes subcategories too.

## v0.99.1 — 2026-10-12

**The shop's category filter skips switched-off categories**

- Shop: the Category filter on the products page lists only categories that are switched on; a switched-off category showed an empty shop.

## v0.99.0 — 2026-10-11

**Linda schedules automations from a chat, and Cancel cancels again**

- Linda: ask in a chat for something on a schedule ("every Monday at nine, tell me what is low on stock") and she sets up the automation; she can also list, pause, resume, run and delete them. Each change waits for your yes, and only your own chat with Linda can make one.
- Automations: a schedule can be five cron fields on the store clock, e.g. 0 9 * * 1-5 for weekdays at 09:00, on the Automations page too. Linda automations run at most every 15 minutes.
- Automations: an automation's chat is read-only. It shows the report; act on it in a new chat.
- Automations: resuming one that runs at a set time waits for its next slot instead of running at once.
- Dashboard: on 21 forms, Cancel in the confirmation went ahead anyway, among them deleting redirects, pages and menus, sending a newsletter campaign and turning off two-factor. They now ask in the dashboard's dialog, and Cancel stops them.
- Tests: the CI test job was red from v0.98.0 (the Worker agent lacked the error-log tools' scope), and a sandbox test left a thread spinning that slowed every later test.

## v0.98.2 — 2026-10-11

**One group per problem in the error log**

- Errors: a problem that repeats with a fresh id each time (a provider's request id, a dated file name) now stays one group with a count, instead of a new group per occurrence.

## v0.98.1 — 2026-10-11

**Fixes from the first error report: forms saved with images, clearer stored errors, no nightly false alarm before launch**

- Dashboard: saving a form with an image no longer logs an error or drops that save's webhook; webhooks get the file's name, size and type.
- Errors: an error recorded from a log line keeps that line, so the report says what was being done when it failed.
- Health check: before launch, the nightly cart check skips products that are previews and not yet for sale, instead of reporting the store as broken every night.

## v0.98.0 — 2026-10-11

**Detailed error capture with a report for Claude Code**

- Errors: a Detailed capture switch on Settings → Developer → Errors, on for 24 hours or 7 days, and off by hand or by itself at the end time. While it is on the store also records warnings, rejected requests, broken internal links, pages slower than 3 seconds, retried background jobs, and in browsers console errors, failed requests and missing images or scripts, each with the request it happened in. Passwords, cookies, request bodies and secret-looking values are never kept.
- Errors: Copy for Claude Code puts one report of the open errors on the clipboard, errors first, with tracebacks, request details and what to do; Download report saves it as a file. The same report runs on the server as python manage.py errors_report, and agents with diagnostics access read it through errors.recent and errors.get.
- Errors: Mark resolved on an error's page; if the error comes back it shows as Back again, so a fix that did not hold is not hidden.

## v0.97.0 — 2026-10-11

**Affiliate and vendor portals; a category picker that adds categories in place; dashboard confirmations that wait for a yes**

- Partners: affiliates and vendors (suppliers on Irving) get one portal that looks native in every theme. Affiliates see clicks, orders, conversion and commission for 7, 30 or 90 days against the period before, a link builder that keeps links on the store, orders by commission state, analytics, payouts, coupon, creatives and widgets. Vendors see sales and earnings, orders to send with an inline Mark shipped, products running low, best sellers, payouts and settings. Fixed on the way: an affiliate link could send visitors to another site, the vendor account tile never rendered, payout requests could stack, and partner pages carried a second robots tag.
- Products: the category field on the product editor is a searchable tree of categories and subcategories, for the primary category and for Also surface under, with New category (name and parent) right in the list. A name that already exists under the same parent picks that category instead of making a copy.
- Products: saving a product in the editor no longer clears its category and vendor. Since 13 June the editor showed both as empty and every save stored them empty; re-assign the categories of products that lost theirs (the picker makes that quick).
- Dashboard: Delete and every other action with a confirmation popup now waits for the answer. The popup opened while the action already ran in the background; Update now and Purge everything did not ask at all.
- Storefront: a closed cart drawer is really closed in all four themes; it sat just past the right edge, casting a shadow and catching the Tab key.

## v0.96.1 — 2026-10-10

**Product deletes work again on stores without the book app; Irving's shop filters sit above a four-column grid; a slightly larger Supernatural product photo**

- Catalogue: deleting a product works again on stores that run without the book app (Supernatural Shop). The book app's data model was still attached to every product there, so each delete failed on a table that store never had.
- Irving Survival: the shop has no sidebar any more. Category, brand, attribute filters and the sort sit in one row above the products, four to a row on a desktop. Search stays in the top bar, and an active search, tag or price filter is kept when another filter changes. The default order is labelled Recommended instead of showing Newest.
- Irving Survival: on phones the header fits the screen again. It had pushed the menu button off the right edge and let the page scroll sideways.
- Supernatural Shop: the product photo is a little larger, up to 600px wide instead of 540px.
- Housekeeping: the plugin standard baseline drops an entry that no longer applies; CI's lint gate failed on it after v0.96.0.

## v0.96.0 — 2026-10-10

**Janus for external agents over MCP and GraphQL, an API tokens page that hands over connections, uploads without reloads, an editor that reads imported copy**

- Janus for external agents: Hermes Agent, OpenClaw, Claude Code or any script can ask Janus, the store's own agent, over MCP (janus.ask and janus.reply on /mcp/admin/v1/) or GraphQL (askJanus and janusTurn). Janus works with exactly the asking token's power, its scopes and the protected tools the merchant ticked for it, and nothing said in that conversation counts as consent. A turn runs on a worker; the call waits up to 25 seconds and otherwise returns a turn id to fetch the answer with. A token must have Talk to Janus ticked explicitly; full access does not include it.
- API tokens page: a token is created for a purpose (Janus: ask and read; Janus: ask, read and change; Read only; Full access; Custom) instead of silently getting full access. Its connection details, shown once with the secret, carry everything the other party needs and ready setup for Hermes Agent, OpenClaw, Claude Code, Cursor-style MCP clients and curl; Connect shows them again without the secret and New secret replaces it. Tokens record who created them and every change is audited. The approvals list now names the protected tools a token can be granted (it was always empty, and every save wiped the grants). The two example cards are gone.
- Product gallery: a dropped or picked photo is saved and shown in place without reloading the page, which also lost anything typed elsewhere on the form. Deleting from the edit dialog no longer reloads either, and a photo dropped just outside the drop zone no longer opens in the browser instead of the dashboard.
- Product editor: descriptions imported from suppliers, whose tables the sanitiser had stripped to bare lines between paragraphs, showed as one run-on line or an empty editor. Every top-level run of text now loads as paragraphs.
- Supernatural Shop: the product page photo is smaller (at most 540 px wide and never taller than the screen allows), the details column wider and the thumbnails back in view. The account menu's Sign in button keeps its colours when focused from the keyboard on Supernatural Shop and Irving Survival.

## v0.95.0 — 2026-10-10

**Account menu with partner logins, product photos named after the product, Irving written for a worldwide audience**

- Supernatural Shop and Irving Survival: the account icon opens a menu. A visitor gets Sign in, Create an account, and the affiliate and vendor (on Irving: supplier) logins; a signed-in shopper gets My account, Orders, the two partner dashboards and Sign out. The menu names links, never the shopper, so a cached page carries nothing personal; without JavaScript the icon is still a link to the account page.
- Both themes: a Partners column in the footer and partner links in the mobile menu lead to the affiliate and vendor dashboards (each sends a visitor to sign in and back). Each link disappears with its app, and supernatural's footer links are now guarded the same way.
- Catalogue: a new product photo is stored under the product's title (wind-up-emergency-radio.jpg, then -2, -3) instead of the camera's or supplier's file name, for image search. Stored photos keep their names, so no published link changes; a dashboard upload without alt text takes the product's title.
- Irving Survival: the home page title and description, tagline, about page and guides intro now speak to households worldwide instead of UK households. The calculator still cites the UK Government figures it uses, and the returns page still states UK consumer law.

## v0.94.0 — 2026-10-10

**CJdropshipping and AliExpress dropshipping apps, New category in the dashboard, GraphQL open to external agents, a larger Supernatural hero**

- cjdropshipping (opt-in): CJdropshipping's Open API 2.0. Search CJ's catalogue and import a product as a priced draft, send paid orders to CJ on their own (pay later from the page, or from the CJ balance at once), and ship them with the tracking CJ's signed webhooks report. A 20-minute sweep catches what was missed; a store cancellation deletes the CJ order while CJ still allows it.
- aliexpress (opt-in): AliExpress' official dropshipping API. Connect the AliExpress account by OAuth (state-checked, tokens renewed before they expire), import products as priced drafts, place paid orders on their own (one per seller, idempotent by order number) with the payment deadline AliExpress sets, and ship once every seller's tracking is in. AliExpress has no cancel method, so a store cancellation is flagged for a cancel in AliExpress.
- plugins/dropshipping: one importer for every supplier app (a draft product, its variants and photos through the catalogue's own services, price = cost x markup ending in .99, supplier HTML on the rich-text allowlist) and store_currency(), read from the currency column: loading only the price deferred it and djmoney raised KeyError, caught by the new tests before it shipped.
- Dashboard: New category is a dashboard page. The button linked to Django's stock admin, which only runs in development, so it answered 404 on every live store; the category form also broke on a new row (a UUID id exists before the first save). A guard test fails on any dashboard link into the stock admin.
- GraphQL: POST /graphql/ with an Authorization: Bearer token now reaches the token check. The route had no CSRF exemption, so every external agent got Django's 403 before its token was read; a session request is still CSRF-checked.
- Supernatural Shop: the home hero's picture is larger and pinned to the right margin, the copy on the left in much larger type, and the hero's styles moved into the head so it is never drawn unstyled first.
- CI: the opt-in supplier apps run in the test job, and their migrations are applied on real Postgres in the migrations job.
- Rule: Torsor ADR 0039, Janus is the brain of Morpheus. Every capability ships with the agent tool that lets Janus use it, every door into Janus runs one gate chain, and consent only comes from the merchant. Also in the charter and CLAUDE.md.
- Docs: the CJ and AliExpress API contracts in docs/plans/cj-aliexpress-dropshipping.md; README at 114 apps.

## v0.93.0 — 2026-10-10

**Web Stories rebuilt — no more markup on screen — and one media uploader for every image in the dashboard**

- Web Stories showed the product description's HTML as text (<p>, <span>, lists) on three stores; story text is now plain, cut at a sentence or word, and stories already stored are cleaned when shown
- Each story says one thing per page: the cover, the opening lines, the key points from the description's list, more detail, the other photos, and a closing page with the product link as AMP's own call-to-action button; it validates with the official AMP validator
- Every story gets a real 3:4 poster (720×960, the photo on its own background colour) as Google asks; product shots are shown whole on their background instead of being cropped
- Stories shorter than four pages, and stories of products hidden from search (pre-launch), are kept out of the sitemap and carry noindex; the /stories/ page no longer says "dot books" on other stores
- Web Stories settings now appear (Settings → Storefront) with the switch for the story card on product pages
- Dashboard: the category image uses the same media uploader as product media — drag and drop, preview tile, remove — saved with the form; the uploader now also works after in-app navigation, and the product gallery's counter shows the real number

## v0.92.0 — 2026-10-10

**Forms agents can drive in the browser, Irving's centred stage captions, and the plugin-contract check green again**

- Declarative WebMCP: the search form, the describe-what-you-need form, the product page's add-to-cart form and the footer newsletter form in every theme carry tool names and descriptions, so an agent driving the shopper's browser can use them; one vocabulary, never on a per-product card
- Irving Survival: the captions under the two lead products on the home stage are centred
- Irving Survival's search box suggests what the shop sells (water, torch, radio, first aid) instead of the pantry's oils
- CI: the plugin-contract baseline drops the entry the consent app's new tests repaid, so the lint job is green again

## v0.91.0 — 2026-10-10

**Consent that gates the tags, the montenegro theme's missing global slots, a sender-domain check and Irving's two-product stage**

- The cookie decision now gates what loads: every ad pixel (Google remarketing, Meta, Microsoft UET, Pinterest, Reddit, Snapchat, TikTok) renders only with marketing consent and the analytics beacon only with analytics consent — until now the banner recorded a choice that no pixel read; a store with GDPR features off keeps its tags
- Global Privacy Control (Sec-GPC) counts as a refusal of everything non-essential until the visitor chooses otherwise, and the preferences page says so
- The montenegro theme now emits the global storefront slots (head, body end, footer legal and extra): the store had been running without the cookie banner, the analytics beacon, the PWA registration, the chat widget and the GDPR footer links; a guard now checks every theme base; its home search selects carry labels
- The nightly health check verifies SPF and DMARC for the sending domain over DNS-over-HTTPS and names what is missing
- Irving Survival: the stage under the hero copy shows the two lead products side by side

## v0.90.0 — 2026-10-10

**Agent-ready, round two: MCP 2026-07-28 on every endpoint and Web Bot Auth verified at the origin**

- Every /mcp/*/v1/ endpoint is a dual-era MCP server: the stateless 2026-07-28 envelope (per-request _meta, mirrored MCP-Protocol-Version / Mcp-Method / Mcp-Name headers, server/discover, resultType, ttlMs and cacheScope, the reserved error codes, Origin validation) next to the 2024-11-05 initialize handshake, which legacy clients keep
- Web Bot Auth at the origin: an agent that signs its requests per RFC 9421 (Ed25519 key published at its /.well-known/http-message-signatures-directory, tag web-bot-auth) is recognised with or without Cloudflare in front, and the agent origin is stamped on the orders it places; a request that does not verify stays anonymous, never refused, and the directory fetch is guarded (public https host only, fixed path, 64 KB cap, failures remembered, 30 fetches a minute)
- /.well-known/agent.json advertises the Web Bot Auth contract; tools/list returns tools in name order in both eras

## v0.89.0 — 2026-10-10

**Agent-ready, round one: UCP profile to spec, ACP feed with variants, a ChatGPT Shopping feed app and WebMCP tools on the storefront**

- /.well-known/ucp serves the Universal Commerce Protocol profile (ucp.version 2026-08-25, the shopping service over MCP); /.well-known/ucp.json stays as the legacy manifest and links to it
- /acp/feed.json follows the ACP product-feed shape: one entry per product with its variants (prices in minor units, the option that distinguishes each variant, availability from the inventory app) and a seller block linking the store's policy pages
- New app openai_shopping (on by default): the ChatGPT Shopping feed in OpenAI's feed specification at /feeds/openai-products.jsonl, with the seller, country, eligibility, variant-group and return fields from its settings panel, pushed every six hours to an allow-listed endpoint when one is configured, and a coverage tab under Channels; Perplexity's merchant program takes the same file
- WebMCP: storefront pages register three tools (search_products, add_to_cart, get_cart) with the browser's model context where it exists (Chrome 149+ origin trial), backed by the GraphQL API
- README counts re-measured: 112 apps, 116 dashboard pages, 63 settings panels, 81 storefront blocks

## v0.88.0 — 2026-10-10

**Linda's work is visible: every Janus turn is a run, refusals and consents reach the AI-Act export**

- Every Janus turn is recorded as an AgentRun named linda (provider, model, tokens, tool calls, duration, error) so Observability, the runs list and the AI-Act export see Linda's work; the daily run cap skips those rows because her tokens already count toward the spend cap
- The signed turn token names the provider and model the turn is wired to, and every decision row the MCP edge writes carries them
- Refused writes (mcp.tool_denied) appear in Activity and Observability with a Refused writes count; the AI-Act export gains a consents sheet (consent and denial rows with tool, outcome, actor and conversation)
- CI: the Dockerfile test follows the lock-based build and the postgres-only step names the dynamics test module correctly (the two v0.87.4 failures)

## v0.87.4 — 2026-10-10

**The image installs the hashed lock CI tests; Janus pinned and cached; CI audits the lock weekly and runs the plugin contract check**

- Build: the Docker image installs `requirements.lock.txt` with hash checking — the same file CI tests — instead of the floors in `requirements.txt` (production had floated to 48 packages the lock never saw); the lock is regenerated (111 packages: Django 6.1.2, PyJWT 2.15.1, pillow 12.3.0, strawberry 0.332.1, oauthlib 4.0.0 …) and the stray `gunicorn==23.0.0` pin is gone. A new dependency goes into requirements.txt AND the lock in the same commit (CLAUDE.md)
- Janus: pinned to a reviewed commit (`ARG JANUS_REF`, tagged `morpheus-known-good` in the Janus repo) and installed before `COPY . /app`, so its 216 MB layer is cached across deploys instead of rebuilt on every push (tetra's disk gained ~800 MB per push from it)
- CI: pip-audit runs over the lock; a weekly `audit-weekly` workflow audits the lock (enforcing) and the Janus venv (reported in the step summary until the Janus repo bumps its own pins); the plugin contract check `scripts/check_plugin_standard.py` runs in lint with its 41-entry baseline (four stale entries removed); the three postgres-only tests run in the migrations job instead of never
- Repository: Dependabot alerts and security updates switched on

## v0.87.3 — 2026-10-10

**Scope gates on every staff GraphQL surface, CSRF kept for sessions, affiliate payout rules enforced, checkout stores country codes**

- GraphQL: CRM leads, customer timelines and tasks, agent runs and steps, and payment intents for any order asked `is_staff` and so let any valid MCP token through whatever its scopes; they now ask `has_scope` for their own scope (`crm.read`, `crm.write`, `agents.read`, `orders.write`). A dashboard session is judged by the RBAC seam too, so a role that lost a capability loses the GraphQL write once `rbac` enforces. An explicitly empty token scope list is no longer projected as a wildcard
- CSRF: the four JSON endpoints that serve both API clients and the dashboard (LLM tasks, agent invoke and stream) are exempt only for `Authorization: Bearer` requests; a staff session goes through the normal check (`core.auth.csrf.csrf_exempt_for_bearer`); the Ops console sends the token. `SESSION_COOKIE_SAMESITE='Lax'` is stated
- Affiliates: the minimum payout is enforced in `request_affiliate_payout` (the page only hid the button), the referral cookie lives as long as the program's window, and the three Settings → Affiliates keys are read: new programs start from them, the fallback threshold comes from them. Found on the way: the payouts page 500'd for any affiliate with approved earnings — `pending_payout_amount` deferred a djmoney currency column (the CLAUDE.md landmine)
- Checkout: the country is stored as a code — 'UK', 'United Kingdom', 'gb' become 'GB' (shipping zones compare codes, so a non-code matched no zone and shipping fell back to free); a fresh form starts from the store's own country instead of 'US' (Irving theme updated)
- Copy: the membership page and the seeded accessibility and cookie pages no longer mention books or a bookstore

## v0.87.2 — 2026-10-10

**Ten fixes from the improvement-plan scan: honest payment capture, COD orders no longer expire, Linda automations can't overlap, failed MCP calls show as failed**

- payments: the base gateway `capture()` returned success without taking money; it now fails closed like `refund()` (no shipped gateway implements capture yet)
- orders: `expire_pending_orders` no longer cancels cash-on-delivery and bank-transfer orders after an hour — they are paid later by design (Irving's only method was COD)
- Linda automations: one run at a time per automation (a cache lock that lives as long as the task may run), a 15-minute floor for the Linda engine (was 60 s, enough to fill every worker slot), the dashboard form stores the floor
- Activity: failed Linda/MCP tool calls are flagged and counted — the MCP edge now stores `{'error': …}` like the Worker, and the feed also reads the old `'error: …'` string rows (dotbooks showed 11 failed calls instead of 23)
- AI pricing: model names match with or without a vendor prefix and with dots or dashes (`anthropic/claude-3.5-sonnet`), the hermes and moonshot defaults are priced (approximately), and Settings → AI → Janus refuses a pinned model Morpheus has no price for — the spend cap saw $0 for it
- error log: the browser's own View Transition abort (`InvalidStateError: Transition was aborted…`) is dropped on the client and the server; it was the most common 'error' on three stores
- /healthz/deep: anonymous callers see which check failed but no longer the exception text (it can name a key or a host); staff still see it
- CI: IndexNow pings go through `seo.services.indexnow.ping_in_background`, which starts no thread under the test runner — the daemon thread touching the database during table creation was the 'database table is locked' flake in 4 of the last 8 red runs
- deploy smoke (`scripts/deploy_smoke.sh`): waits for every store (dotbooks, supernatural, montenegro, Irving) to serve the pushed version, not only dotbooks.store; runs on macOS bash 3.2 too
- beat: a test now asserts the self-improvement jobs are in the effective schedule; CLAUDE.md gains the capture and thread landmines; the improvement plan records W0/W1 status

## v0.87.1 — 2026-10-10

**One scope check for every staff GraphQL mutation; API keys accepted by inventory, orders and books**

- catalog, inventory, orders and book_product mutations authorise through one function, `api.graphql_permissions.mutation_scope_error`: a core API key holding `inventory.write`, `orders.write` or `catalog.write` is accepted by setStock, markOrderFulfilled and setBookProduct (they refused every API key since v0.83.5 fixed only catalog); session staff, scoped MCP tokens and wildcard tokens behave as before
- plugin-boundary baseline 116 → 113: inventory, orders and book_product no longer import agent_mcp
- docs/plans/morpheus-improvement-plan-2026-10.md — the ranked improvement plan from the 2026-10-10 code + production scan and the market/regulatory research (W0–W10, owner decisions, sources)
- Irving Survival theme (merged at 00:45 without a bump; this release carries it): pre-launch previews show no cart buttons on the product page, the sticky bar or product cards built from rows; category tiles without a photo read as an index, not an empty square.

## v0.87.0 — 2026-10-10

**Automations run on Linda — the store's cron**

- Linda → Automations can now run Linda herself on a schedule: "every day at 07:30" or every so many minutes. Write what she should do — check stock, look for product pages without descriptions, sum up yesterday's orders — and each run answers in its own chat (listed under Chats, Open chat from the automation); the latest answer also shows on the Automations page.
- An automation reads and reports; it never changes the store. Nobody is there to say yes, so Linda lists what she would change and you ask for it in a chat. This is enforced, not just asked of her.
- Scheduled runs need Settings → AI → Enable autonomous operator, as before; the Automations page now says so when it is off. Run now works either way.

## v0.86.0 — 2026-10-10

**Pick Linda's model per message, with backups**

- Linda's typing field has a model picker when more than one AI provider is set up: choose, for example, Grok or DeepSeek for the next message and the chat simply continues. It lists providers that have a key in Settings → AI and a known price, so the daily spend limit can count them; "Default model" uses the store's usual one.
- Backups: Settings → AI → Janus → "If the provider fails". When the main provider refuses a call — out of credit, rate-limited, overloaded — Linda switches to the next one you ticked, within the same answer, instead of telling you she couldn't reach the model.
- Product pictures on product pages now follow Settings → Products → Image shape on every theme — the main picture, the thumbnails and the empty frame of a product with no photos — and a product without photos shows your placeholder image from Settings → General → Default images. Irving Survival's product pages were still portrait although the setting says square; they are square now. Stores that never chose a shape look exactly as before.

## v0.85.0 — 2026-10-10

**Linda keeps your chats**

- Linda has a Chats tab: every chat you had with her, newest first. Open one to continue it where you left off — she keeps that chat's context — rename it, or archive it. "New chat" starts a fresh one, and the first message names it. Each person sees only their own chats. The Linda button on other pages keeps its one running conversation, which is listed too.
- Each chat is separate for approvals as well: a "yes" in one chat can never approve a change Linda proposed in another.
- Linda's daily spend limit now also counts turns that ran out of time; those are often the most expensive ones, and they used to count as zero.
- Small fixes on Linda's pages: agent runs on the Home activity list opened a missing page; Observability was titled "Linda insights" like the Insights tab; Activity and Memory described things Linda no longer does.

## v0.84.1 — 2026-10-10

**Help and About open from the website**

- The account menu (top right) has a Help page, and About Morpheus OS shows what the platform is and its licence. Both are pages of morpheus.direct shown inside the dashboard, in your light or dark theme, so they are written once and stay current for every store; Open in a new tab is above each. The old About page, with its list of installed apps, is gone; Settings → Apps lists every app on your store.

## v0.84.0 — 2026-10-09

**Pre-launch mode, an affiliate program page, and vendors and affiliates up front**

- A store can stay out of search engines until it launches: Settings → SEO → "Hide the store from search engines until launch". Every page then asks not to be indexed, the sitemaps are empty, the AI discovery files are off and nothing pings IndexNow; visitors still see the store. Turn it off on launch day.
- Products can be shown before they are for sale: with Settings → Payments → Checkout & cart → "Products hidden from search are pre-launch previews" on, a product marked noindex can be viewed but not added to a cart or ordered, whichever way the order comes in. Irving's theme already hid the buy button; until now the cart still accepted them.
- A public affiliate program page at /affiliates/: what each open program pays, how long an order counts after a click, the payout minimum, and a button that fits the visitor (sign in, apply, or open the affiliate dashboard). The apply page no longer promises terms nothing backs (payouts on the 1st, a $25 carry-over, +10% for store credit, a review within days) or talks about books on every store; its terms come from the program.
- Dashboard: Vendors and Affiliates now sit right after Customers in the sidebar, and Affiliates is a section of its own instead of a tab inside Marketing. Each appears only on a store running its app.
- Irving Survival: Suppliers and Affiliates in the header and mobile menus, and a "Work with us" footer column (our suppliers, sell with us, affiliate program).
- Supernatural Shop: the product picture in the home page slider is as large as the window allows — up to 600px beside the text on a computer (it was 360px) and twice as wide on a phone — without making the slider any taller.
- Linda: the typing field has a soft drop shadow, and the tabs above her (Chat, Activity, Automations…) are centred like the chat.
- Security: running, pausing, resuming or deleting an automation now needs the same permission as the Automations page itself; a read-only role could do it by posting to the button's address.

## v0.83.6 — 2026-10-09

**Share cards no longer claim every image is 1200×630**

- Every page's Open Graph tags declared its image 1200 by 630 pixels, whatever the picture really was: a square product photo, a square default social image, a journal cover. Facebook, LinkedIn and others lay out the share card from those numbers before they fetch the image, so a square picture got a card shaped for a wide one. The size isn't known where the image is chosen, so the two tags are now left out and each platform reads the real size from the image. Both head renderers did this (the storefront head and the older meta block).

## v0.83.5 — 2026-10-09

**API keys can write the catalog, book previews can be indexed, Irving pre-launch products hide their buy button, and a push without a version bump no longer passes CI**

- A core API key holding `catalog.write` can now run the catalog GraphQL mutations on `/graphql/agent/` (create and update products, variants, images and categories), the way CMS mutations already accepted a key's scopes. `deleteProduct` and `archiveCategory` need `catalog.delete`; a key without the scope is still refused. The first attempt at this (ea0c12f, pushed without a version) did not work: the catalog check read the empty scope set the GraphQL view leaves for any Bearer token that is not an MCP token, so it refused every key, and its own test failed in CI.
- dot books: the book preview reader (`/p/<book>/flipbook/`) can be indexed. It carried a second robots tag saying `noindex` beside the head's own, and the stricter one wins, so no preview page was ever indexed. It now has one robots tag, and a title, description and share image of its own ("Read a preview of …", the book's cover), rather than repeating the book page's title on a second indexable URL.
- Irving Survival: a product that is still pre-launch (marked noindex) shows a "Pre-launch preview — not available to order" notice in place of its add-to-cart form. The cart itself does not refuse these products yet, so this is a page change, not an order block. It shipped in 02f239f without a version number of its own; this release gives it one.
- The version check that guards every deploy missed a direct push to main: on main the comparison point was the commit itself, so it saw no changes and passed. On a push it now compares against the commit before the push (and against the parent when run on main by hand), so a code change without a version bump fails CI as it does on a pull request. Replaying 02f239f through the new check fails it and names the changed template.

## v0.83.4 — 2026-10-09

**CI installs its locked dependencies again**

- The dependency lock CI installs had become incomplete: the Anthropic SDK pinned there needs httpx2, which the lock left out, so every CI test run stopped at the install step. The lock is regenerated with the same tool and the same pins, plus what was missing. The stores are unchanged; they install from requirements.txt.

## v0.83.3 — 2026-10-09

**Linda's chat is simpler, product deletes work, CI checks run again**

- Linda's chat has no border round the typing field: it is a quiet filled box, a shade darker while you type. The suggested prompts are gone. The floating Linda panel matches.
- Deleting a product that has photos works again. While the photos were removed, the web story was rebuilt for the product being deleted, and the database refused the whole delete. The story is now rebuilt only after the delete, and only for a product that still exists.
- Photo uploads on beta.irvingsurvival.com work. The server's front proxy for that address accepted at most 1 MB per request, so every photo failed before it reached the store; it now accepts up to 128 MB, like the other stores.
- CI checks run again: the security scan accepts the two fixed GitHub addresses Janus's updater reads, and the accessibility audit installs a browser driver that matches the test machine's Chrome.

## v0.83.2 — 2026-10-09

**Dependencies and CI brought up to date**

- The minimum versions in requirements.txt and the lock file CI tests against now match what the live stores already run, such as Django 6.1, the OpenAI SDK 3 and the Anthropic SDK 1. The stores themselves do not change: every build already installs the newest versions.
- CI uses the current versions of the GitHub actions it relies on: checkout, setup-python, setup-node, upload-artifact and docker build-push.
- An early Janus settings branch is recorded as merged with none of its code taken. Its work shipped differently in v0.65.0, and its migration would have stopped every store from starting.

## v0.83.1 — 2026-10-09

**Uploads work on new stores again**

- On beta.irvingsurvival.com every image and file upload failed with 'Permission denied'. The store's media volume had been created owned by the system instead of the app, because the server image had no media folder to copy the owner from. It is fixed on that store, and the image now creates the media folder with the right owner, so a new store starts with working uploads.
- The nightly health check now saves and deletes a small test file and emails the owner when uploads would fail. The upload page only showed a message, so the error reached nobody.
- Janus's rollback now counts an engine error that mentions generating a reply as a real failure. A filter for rate limits matched the 'rate' inside 'generate'.

## v0.83.0 — 2026-10-09

**Linda works like an agent, and Janus keeps itself current**

- Linda takes a job all the way: she plans multi-step work, searches the web for facts from outside the store, and looks back through earlier parts of a conversation, then checks her result before she answers. Every change still needs your yes in the chat.
- She may take up to 30 steps and four minutes on one message by default, and up to 60 steps and five minutes on Settings → AI → Janus. Stores that had the old 10 steps and 120 seconds saved were moved to the new defaults.
- While she works, the chat shows what she is doing: her plan as a checklist, each step with its time, and what each store tool was asked and answered. When the answer arrives it folds into one line, such as 'Worked for 42s · 6 steps', which opens again on click. The floating Linda panel shows the same.
- The purple ring around the chat box is gone. The box shows focus with a firmer grey border.
- Janus keeps itself current from GitHub. Every three hours a store installs the newest commit beside the current Janus and switches to it only after it passes Morpheus's compatibility check; if real messages then keep failing, Linda goes back to the previous Janus. Every build runs the same check and falls back to the last known-good Janus.
- Settings → AI → Janus shows the Janus build in use, its check result and the newest commit on GitHub, with a Check now button. Web search and automatic updates can each be switched off there.
- Subagents stay off: Janus's delegate tool can start any program the model names, so they wait for a fix in Janus.

## v0.82.1 — 2026-10-09

**Dashboard icons sit centred again**

- A note in the dashboard's stylesheet contained '*/', which ends a CSS comment. Its tail became the selector of the rule below it, so the browser dropped the rule that centres every dashboard icon in its box. Since 2026-09-23, icons outside buttons and the sidebar (settings tiles, cards, help marks, the search field) sat slightly low and to the right. They are centred again.
- A test now fails the build when any stylesheet or <style> block has a comment that closes early.

## v0.82.0 — 2026-10-08

**Supernatural Shop becomes a longevity pantry; a new Irving Survival theme**

- Supernatural Shop's storefront follows the owner's content analysis: shopping by shelf (Daily staples, Mushrooms, Pantry, Aromatherapy, Guides), a home page that starts with the staples, an Our standards block, a new About page, and the US supplement disclaimer in the footer.
- No storefront page states a shipping rate or a threshold any more: 'Free shipping over $40' left supernatural_shop's product page and cart, and the shipping and returns fallbacks say only what checkout and the store's terms do. A merchant's own CMS pages still replace them.
- New theme irving_survival, direction 1a from the owner's design canvases: Geist, warm grey and ink with one orange signal, a supply calculator and a readiness check built from the UK Government's Prepare guidance that run in the browser, and UK statutory returns wording. Active on beta.irvingsurvival.com.
- Fixed: saving a product with images inside a transaction failed on stores without the book app. The web-story builder asked that app for an author, the query failed and Postgres aborted the caller's transaction. The story now builds in its own savepoint and skips the book app while it is off.
- supernatural_shop's product page CSS moved into the head, so the details column no longer jumps beside the gallery on slow connections.
- A multi-line {# #} comment, which Django prints as page text, now fails the build.

## v0.81.0 — 2026-10-08

**The dashboard is sections, tabs and cards**

- The sidebar is eleven sections plus Settings — Home, Linda, Orders, Products, Customers, Marketing, Channels, Content, Analytics, SEO, Vendors — where it carried 95 to 100 links. A section with nothing in it is not listed.
- Each section's pages are tabs at the top of the page; an app with several pages (Affiliates, CRM, Newsletter, each sales channel's catalog and ads) is one tab with sub-tabs. Big apps keep their own pages; SEO, CRM, Affiliates, the marketplace and booking pages are unchanged inside.
- New Marketing overview at /dashboard/marketing/: Coupons, Promotions, Gift cards, Newsletter, Affiliates, Live shopping and Eco impact side by side as cards. The Products, Customers and Analytics pages carry cards too (stockout forecast, content audit, loyalty, referrals, NPS, feature adoption). A card that fails shows its error and is logged; the page stays up.
- Settings: eleven categories that say what is in them (Payments & checkout, Shipping & tax, Storefront, Team & security and Data are new); an app's settings page is a card on its category instead of a sidebar link, and old category URLs redirect.
- Apps catalogue grouped by the same areas, each app saying what it adds, with a filter box.
- Fixed: three shell links had answered 404 for months (Improve with AI on Products, the Agents tile and the low-stock View all on Home); Import, Export, Bootstrap store and the notifications bell now leave with their apps; the Coupons menu entry opened a raw debug table while the coupon manager was in no menu; twelve icons drew a blank circle; three nav-badge queries ran on every storefront request.
- For app authors: DashboardPage gains group= and hint=, new DashboardCard via contribute_dashboard_cards(); old section and category keys are aliased; an unknown one is a manage.py check warning (morpheus.W003–W005). See MIGRATING.md v0.81.0.

## v0.80.2 — 2026-10-08

**Serbian pages finish the job — breadcrumbs, page descriptions and place facts in the visitor's language**

- Absolute links to the store itself — breadcrumbs are built that way — now stay in the visitor's language too, and the structured-data breadcrumb trail on a /sr/ page names the Serbian pages. v0.80.1 moved only relative links, so the breadcrumbs on /sr/ pages still led back to English.
- Page descriptions and breadcrumb names the shell writes are translatable: about, contact, journal, search, shipping, returns, the hosts directory and each host's page ('The domaćini behind…' mixed two languages). montenegro's 'What to expect' and cancellations pages describe themselves in their own words instead of 'Delivery options, estimated times and shipping rates'.
- Place pages' key facts ('Best time', 'Time needed', 'Getting there', 'Nearest airport') show their labels in Serbian; the values are the merchant's text. montenegro's contact page no longer asks visitors to 'suggest a title'.
- Guards: core/tests/test_localized_links.py (absolute links, the BreadcrumbList on /sr/), booking_marketplace/tests/test_seo_integration.py (place facts in Serbian).

## v0.80.1 — 2026-10-08

**Montenegro in Serbian end to end — links stay in the visitor's language, the interface is translated, every indexed page describes itself**

- Serbian pages keep visitors in Serbian: on a /sr/ page every internal link to a page gets the /sr/ prefix (core/i18n_links.LocalizedLinksMiddleware). On montenegro-experience.me 106 of the 108 links on the Serbian home pointed into the English tree, so the first click left Serbian and the Serbian pages linked only to English ones. Links to sign-in, the dashboard, files, the hreflang alternates and a language switcher's own links are left as they are.
- The montenegro interface is translated: about 650 strings that rendered in English under /sr/ — the booking and enquiry forms, stay pages, sign-in, account, cart and checkout, footer and menus, the host and vendor back office, region, place, hotel, amenity and event labels, the hotel 'Staying in…' paragraph and page titles. Counts use real plural forms ('37 experiences', '2 gift cards' were English suffixes).
- montenegro's About page described a bookshop ('we don't carry books we haven't read', 'free shipping on orders over $40'); it now describes the travel marketplace using only what the site states elsewhere. Shipping, cancellations, search, checkout and empty-category copy is translatable, and the 'Browse books' / 'whole shelf' links point at the experiences instead of the empty product grid.
- Region pages and the regions index have meta descriptions written from what they list (all ten were missing after v0.80.0 put them in the sitemap); a category nobody described gets one from its products (dotbooks /category/books/).
- Web Stories name a square raster publisher logo — the merchant's when it qualifies, else the store's app icon — instead of the SVG favicon Google's rich results reject.
- Guards: core/tests/test_localized_links.py, booking_marketplace/tests/test_serbian_catalog.py (every string montenegro's templates mark for translation has a Serbian entry), region and category description tests, Web Story logo tests.

## v0.80.0 — 2026-10-08

**Every page answers for what is on it — real 404s, honest sitemaps, one head, store-branded sign-in**

- Not-found pages say only that: a title (now in the visitor's language), a description and noindex, follow — no canonical, hreflang, Open Graph or structured data naming the dead URL, which every store's 404 carried. Missing files (/static/, /media/, .php probes) get a few bytes of plain text instead of a full themed page.
- A noindex page never names another URL: no hreflang, prev/next or JSON-LD, and a canonical only when it is the page itself. Internal search results (/products/?q=, /bookings/?q=) are noindex, follow instead of indexable pages claiming to be the catalogue. hreflang is built from the canonical and no longer echoes ?utm_source= or ?fbclid=; a market publishes alternates only with country codes and an indexable ?market= (dotbooks' en → /?market=eu claim is gone). The graph describes the canonical URL.
- Sitemaps list only pages with something on them: categories, collections, vendors and authors need active items; the storefront lists /products/, /vendors/, /journal/, /staff-picks/ and /categories/ itself, only with content; book, CMS and web-story urls leave with their app when it is switched off. A listing with nothing on it is noindex, follow (views report seo_item_count). On montenegro-experience.me 181 of 520 sitemap urls were empty pages.
- Host pages on the travel store show the host's experiences, stays and local goods (STOREFRONT_VENDOR_SECTIONS, VENDOR_LISTING_COUNTS): 170 hosts that read '0 listings' are real pages, the hosts directory lists them all, and the shell calls vendors by the theme's word (Hosts, Publishers, Makers) instead of 'Publishers' everywhere. A search on that store lands on the experiences.
- One JSON-LD graph per page: booking pages contribute Product, Hotel, TouristDestination, Event and FAQPage nodes to it instead of pasting two or three extra blocks; the FAQPage on /bookings/ and /shop/, whose questions the page never showed, is gone, and the hotels index's planning questions are one list for the page and its markup. /shop/ is headed as a shop. A deactivated host's experiences and hotels 404.
- Book landings: a publisher, series or imprint carried only by withdrawn books 404s; an empty genre or topic stays out of the index; every landing has a description (the merchant's, the term's copy, or one written from the shelf — 1,527 topics had none); big shelves paginate (/format/paperback/ was 1.5 MB); /language/English/ 301s to /language/en/; index pages count books in print only and no longer name 'dot books'. An author with no books in print 404s.
- Listings and redirects: inactive categories 404; /categories/, /category/<x>/, /search/ and journal redirects keep the visitor's language prefix; the journal index, vendor pages, /bookings/ and /hotels/ paginate (the journal showed 50 of 150 posts); 'previous page' links name page 1 by its clean URL; /shipping/ and /returns/ show the merchant's own CMS policy page (one URL each); /stockists/ placeholder and /offline/ are noindex; /affiliates/terms/ 404s while the affiliates app is off.
- Themes: sign-in, sign-up, password-reset and email-code pages render inside every store's own theme (they were 'Sign in · Morpheus' pages on dotbooks and supernatural); ~190 dead {% block title %} overrides removed; <html lang> follows the page; the dot_books/supernatural footer keeps its side gutter on phones; montenegro's gift-card links point at the shop that exists; book language editions' hreflang comes from the head document with ISO codes. Serbian translations for the new titles and pages.
- SEO app: the site audit now checks how the store answers a missing page, sitemap pages whose canonical names another URL, and hreflang alternates that are not canonical URLs. Guards: seo/tests/test_head_rules.py, test_sitemap_soft404.py, test_site_audit_404.py, book_product/tests/test_facet_soft404.py, booking_marketplace/tests/test_seo_integration.py, themes/test_head_contract.py (404 under every theme, no raw JSON-LD/hreflang, no dead blocks), themes/test_auth_pages.py, core/tests/test_not_found_handler.py. Plan: docs/plans/seo-professional-2026-10.md.

## v0.79.0 — 2026-10-06

**Zendrop dropshipping app, and one shared supplier module under both dropshipping apps**

- New opt-in app zendrop (MORPHEUS_EXTRA_APPS): Zendrop connects natively only to Shopify, Wix, TikTok Shop and ClickFunnels and has no CSV order path, so the app connects over Zendrop's MCP server (app.zendrop.com/mcp/v1, scoped access token, JSON-RPC over HTTP) and shows the merchant exactly which tools their token reaches — the basis for automating fulfilment and tracking once the catalogue for this account is known — while running the manual loop fast today: a per-order sheet with the supplier-ready address and the Zendrop product/variant ids, "placed in Zendrop" bookkeeping (and the move to processing), and shipping with tracking one order at a time or from a tracking CSV, the platform way (Order.ship() + Fulfillment, so the shopper's email fires once). Spec: docs/plans/zendrop-dropshipping.md.
- plugins/dropshipping: the supplier machinery both apps share — paid/shippable eligibility, address normalisation (full country names, cleaned lines, phone digits), header-tolerant tracking CSV parsing, and ship-with-tracking — moved out of dsers into shared plugin infrastructure at the plugins package root (like feed_mapping for the channel apps). dsers behaves exactly as before.
- Guards: plugins/installed/zendrop/tests (MCP client over JSON and SSE with token-free errors, order sheets, placed/shipped bookkeeping incl. the single ORDER_FULFILLED fire, dashboard actions, product-form card, cancel-after-placing, manifest + migration), plugins/tests_dropshipping.py. CI's test job loads both dropshipping apps.

## v0.78.0 — 2026-10-06

**DSers dropshipping app — supplier mapping, order export, tracking import; opt-in, live on supernatural-shop**

- New opt-in app dsers (MORPHEUS_EXTRA_APPS=plugins.installed.dsers): a product-form card links each variant to its AliExpress item and supplier SKU; the DSers page exports paid, shippable orders as DSers' import_orders CSV (21 columns, full country names, cleaned addresses, phone digits only) and the import_products mapping file; uploading DSers' tracking export ships each order the platform way — Order.ship() plus a Fulfillment row with carrier and tracking link — so the shopper's "on its way" email and every subscriber fire as for a hand-fulfilled order.
- Exported orders are marked (never exported twice) and move to processing; an order cancelled after export is flagged so it can be cancelled in DSers too. Settings → Apps → DSers dropshipping: order memo for suppliers, tracking link template, the processing move.
- Why CSV: DSers connects natively only to Shopify, WooCommerce and Wix; its Open API ("Channel App") is released to approved partners only (dsers.dev, up to 15 business days). The CSV bridge is DSers' documented path for other platforms. Spec and the API follow-up: docs/plans/dsers-dropshipping.md.
- Guards: plugins/installed/dsers/tests (eligibility, CSV shape and normalisation, tracking import incl. the single ORDER_FULFILLED fire, dashboard downloads/upload, product-form card, cancel-after-export, manifest + migrations package). CI's test job loads the app.

## v0.77.1 — 2026-10-06

**Product page: the real layout-shift cause, an eager hero image, and no more raw originals**

- dot_books: the product page's own stylesheet — including the rule that turns the layout into two columns — sat after the grid markup. The grid's inline style is single-column, so on a slow connection the details column was first laid out below the hero, off screen, and jumped up beside it when the rule arrived: the 0.275 layout shift every Lighthouse run measured (threshold 0.1). The stylesheet now renders in the head block. (v0.77.0 blamed the hero slider's stylesheet order for this; that was wrong — the slider's own box was fine.)
- product_gallery: the first slide is the page's largest contentful paint and rendered lazy with no fetch priority; it is now eager with fetchpriority=high, the rest stay lazy.
- dot_books + supernatural_shop: the <link rel=preload> of the hero was the raw original (a 1.7 MB PNG, fetched at high priority) while the hero renders the proxied AVIF/WebP — removed on the product and home pages.
- dot_books: the variant chooser's 48px thumbnails loaded the raw original once per variant; dynamics: the recommendation carousel printed raw originals for 260px cards. Both go through the responsive image proxy. On the live Peter Pan page these were 6.5 MB of a 7.5 MB oversized-images finding.
- Guards: themes/test_pdp_images.py (stylesheet order, no raw preload, proxied variant thumbnails), product_gallery/tests/test_hero_layout.py (first slide eager), dynamics/tests/test_carousel_images.py.

## v0.77.0 — 2026-10-06

**Retire the metrics rollup that had nothing to read; the deep health probe checks the outbox for real; the product page stops shifting and stops re-running every context processor per block**

- Storefront: `{% storefront_blocks %}` rendered every block with a fresh request context, re-running every context processor per block — ~50 times on a product page (101 store-settings queries, 52 market resolutions, 50 cart loads), 80% of its 0.6 s server time. Blocks now render from the page's own context; the processors run once per request.
- Product page: the hero slider's stylesheet moved ahead of its markup — on a slow connection the browser laid the hero out as an empty box and grew it to 618 px when the rules arrived, a layout shift of 0.42 measured by the post-deploy lighthouse run (the "bad" threshold is 0.25). Its thumbnail strip and the dot_books "you might also like" grid go through the responsive image proxy instead of loading the raw originals (7.2 MB of PNGs on one page).
- observability: MerchantMetric, the hourly/daily rollup_metrics beat jobs and the GraphQL metricSeries/supportedMetrics fields are removed (breaking — see docs/MIGRATING.md). The rollup read the event outbox, which the hook bus writes only when a NATS broker is configured, so on every store it had produced nothing since 12 July, its series sat frozen at that date, and no dashboard surface read it. Migration observability.0002 drops the table.
- /healthz/deep: the outbox check filtered on sent_at, a field OutboxEvent never had; the error was swallowed and the check reported ok "unavailable" on every store since it shipped. It counts PENDING rows now, and a failing query reports not-ok like every other check in the probe.
- The read:metrics GraphQL scope gates nothing now; a token that still lists it is unaffected.
- Guards: api/tests_healthz.py; core/tests/test_beat_schedule.py names a live app job (feature_adoption.flush) as its example; core/tests/test_storefront_blocks_context.py counts processor runs; product_gallery/tests/test_hero_layout.py and themes/test_pdp_images.py pin the stylesheet order and the proxied covers.

## v0.76.5 — 2026-10-06

**Accessibility: card covers no longer repeat the title; live audits run after the deploy**

- dot_books: a product card's cover is decorative (alt="") inside the link it shares with the title — a screen reader announced every book twice (axe image-redundant-alt, 80 occurrences across the live home and listing pages).
- dot_books: the home hero panels are <div role="tabpanel">, not <article>, which does not permit that role (axe aria-allowed-role).
- The lighthouse and accessibility workflows run after deploy-smoke has seen production converge (workflow_run), instead of on the push — when the store still served the previous build, then a 503 mid-swap. Both had been red on every run since 22 September for that reason.
- axe waits 2 s for the theme's scroll-reveal fade before auditing (text sampled mid-fade read as a 1.8:1 contrast failure, 42 times on one run); Lighthouse retries once on a runtime error, never on a failed budget; the axe-reports artefact now uploads (its directory was hidden, which upload-artifact skips).
- Guard: themes/test_a11y_markup.py renders the home and listing pages and fails on a cover alt that repeats the title or a tabpanel on an article.

## v0.76.4 — 2026-10-04

**Settings controls that did nothing are gone**

- 77 settings controls across 30 apps that no code read have been removed: changing them never had an effect. The sharpest was Payments → Capture strategy, where 'manual' suggested funds were only authorised while Stripe always captured. The full list is in docs/plans/dead-settings-2026-10.md; values already saved for them are ignored.
- Six apps had nothing left on their settings page afterwards — Books, Drops, Lookbook, Rich post-purchase, Save for later, UGC reviews — so those pages are no longer offered.
- A new test fails the build if a settings key is added without code that reads it.

## v0.76.3 — 2026-10-04

**Plugin layer: scheduled tasks, channel coverage, dashboard links**

- Feature adoption: the hourly flush was scheduled under a task name the worker did not recognise, so usage counters were never written on any store. Every scheduled task name is now checked against the registered tasks.
- Sales channels: the overview recomputed every channel's feed coverage on each visit (49 seconds on the bookshop). Coverage reports are cached and refreshed every 30 minutes in the background.
- Eco impact: the dashboard entry linked to a URL the app never served; it now opens the contributed page. Every contributed page's link is tested.
- Analytics: the 'days of raw event log to retain' setting is applied by the nightly trim; it was fixed at 90 days.
- Docs: the sitemap contribution point is SITEMAP_URLS (SEO_SITEMAP_SOURCES is declared but never fired). An inventory of 78 settings controls that nothing reads is in docs/plans/dead-settings-2026-10.md.

## v0.76.2 — 2026-10-04

**Maps on Serbian pages, dead facet links, feed caching**

- Montenegro: maps on Serbian pages work again. Coordinates were rendered localized (42,42), which the page script turned into NaN, so every /sr/ place, experience and stay map failed while the English pages worked.
- Books: a free-text print type (one book stores 'PDF report') is no longer linked from the product page or listed in the sitemap, where the link 404'd; only values the /format/ and /language/ routes can serve are linked.
- Responsive images no longer carry a bare storage-path attribute (data-src-rel) that nothing read and that crawlers resolved against the page into roughly 13,000 404s a month.
- /ai/products.json is served from a 15-minute server cache; it was rebuilt on every request, taking 12 seconds for 1.25 MB on a 1,000-product store.
- GitHub: the release workflow's tag step now has a git identity; it failed on v0.76.1 with 'empty ident name', so no tag or GitHub Release was created.

## v0.76.1 — 2026-10-03

**License: Business Source License 1.1**

- Morpheus is licensed under the Business Source License 1.1 from this version (ADR 0038). Non-production use (evaluation, development, testing) is free; production use needs a commercial licence per store; each version becomes Apache 2.0 four years after it is published.
- Versions up to v0.76.0 were published under Apache 2.0 and remain so. The README, CONTRIBUTING, CHARTER and the morpheus.direct site no longer describe the platform as open source.

## v0.76.0 — 2026-10-03

**Sign-in activity**

- Contacts shows when each customer and admin last signed in: a new, sortable Last sign-in column, also on the Admins tab.
- Each person's page lists their ten most recent sign-ins with the time, browser and device, and IP address.
- Every sign-in route (emailed code, password, two-factor, SSO) is recorded in the audit log. Entries are deleted after 90 days, because IP addresses are personal data.

## v0.75.27 — 2026-09-28

**Scheduled maintenance jobs now run**

- Jobs scheduled by Morpheus itself had never run: the nightly error-log cleanup, the daily update check behind "update available", the event outbox drain, the optional daily briefing, and the new health check and error digest. They run from this release on.
- A passing health check no longer shows a failure note next to it.

## v0.75.26 — 2026-09-28

**Error emails and a nightly health check**

- Each morning you get an email listing the previous day's server errors, grouped by cause; nothing is sent on a clean day. Errors were recorded all along, but nobody was told: in September a group of product pages failed for ten days unnoticed.
- A nightly health check emails you straight away if something would stop the store selling: no working payment method, email not set up, order emails missing, a cart that can't be priced, or shop pages that don't load.
- Alerts go to the store's superusers, or to the addresses in ERROR_ALERT_EMAILS when that is set.
- Checkout is now tested under every theme.

## v0.75.25 — 2026-09-28

**Unfinished features switched off, store credit spendable, guest orders under accounts**

- Save for later, one-click checkout, referrals and rich post-purchase messaging are switched off: their buttons and settings had nothing behind them, and the referral block promised "Give $5, get $5" credit nobody received. Each can be switched back on in Dashboard → Apps.
- The post-checkout suggestion keeps its product link on the order confirmation page; the in-checkout "add" button, which did nothing, is gone.
- Store credit from returns is applied at checkout for signed-in customers, and comes back when an order is cancelled or refunded.
- A shopper's earlier guest orders appear in their account once they sign in with an emailed code or confirm their email.
- Converting a draft order reserves stock, sends the order confirmation, counts like any other order, and can't create the order twice.
- The AI assistant no longer runs a background agent on every order, sign-up, abandoned cart and new product: nothing used the result, and it timed out on every order.

## v0.75.24 — 2026-09-28

**Shipping emails, safe refunds, a real order export, and an enquiry inbox**

- Customers get the "on its way" email with the tracking number when you mark an order shipped. Shipping from the order page skipped that step, so no shipped order had sent it; post-purchase follow-ups and webhooks now fire too.
- A refund clicked twice refunds once.
- Orders → Export downloads your orders, following the list's filters, and exporting selected orders does too. It used to give the product catalogue.
- The order page has staff notes, shows the customer's note, shows the address as an address, and prints an invoice.
- Bookings: a new Enquiries inbox lists every guest request for experiences and stays, with reply by email and new / contacted / closed. A Stays screen lists hotel bookings.
- Bookings: enquiry alerts go to the store's contact email when a listing has no owner, and replying to an alert answers the guest. Stay enquiries now confirm to the guest.
- Montenegro: the cart icon appears only when the cart has something in it, and the sign-in code pages match the site.
- The AI shopping assistant can add items to the cart again.

## v0.75.23 — 2026-09-28

**Checkout takes payment with the methods you have, and order emails are sent**

- Checkout offers only the payment methods that are set up: Stripe needs both keys, PayPal its credentials, bank transfer its bank details. When card payments aren't set up, cash on delivery is pre-selected, so shoppers no longer hit a card-payment error.
- Order emails are sent: order placed, paid, shipped, cancelled, refunded, download links and welcome. Their templates could not be found, so none had gone out.
- Tax rates for a state or province now apply at checkout. Settings → Tax no longer offers "Stripe Tax" or "Prices include tax", which had no effect.
- A product priced at 0 can't be bought and shows as unavailable until it has a price.
- A tree-planting offset shows as its own line on the order, in the order email and in the dashboard; order emails also show discounts.
- Marking a cash-on-delivery or bank-transfer order paid confirms it, and the orders list shows shipped or delivered orders still waiting for payment.
- The test payment method is offered to staff only.

## v0.75.22 — 2026-09-27

**New stores no longer publish the sample journal essays**

- A brand-new store no longer publishes dotbooks' three sample journal essays under its own name. They're still created, as drafts you can edit or delete. Existing stores are unchanged.

## v0.75.21 — 2026-09-27

**Store emails use the sender address you set**

- Emails now go out from the sender address in Settings → Notifications. It only took effect once something in the same process had opened a mail connection, so most emails, including newsletter confirmations, went out from the server's fallback address instead.

## v0.75.20 — 2026-09-27

**Backups run again; missing email setup is visible; crawlers aren't visitors**

- Nightly backups work again: the worker can write to its persistent backup volume (it failed with a permission error every night). The settings panel's backup directory and retention are now honoured.
- A store with no outgoing email configured now says so: the dashboard setup step checks for a real SMTP server (it used to pass on the default sender address), and every undelivered message is logged as a warning.
- New command newsletter_resend_confirmations re-sends the confirmation email to newsletter subscribers stuck at pending (their confirmations were dropped while the worker didn't know the email task).
- Analytics: search-engine and SEO crawlers no longer count as visitors, pageviews, product views or searches; the same crawler check is shared with GA4 tracking.

## v0.75.19 — 2026-09-27

**Deep-debug batch: payments, bookings, agents, search, SEO**

- Payments: a Stripe payment whose first webhook processing failed is now processed on Stripe's retry (it was acknowledged unprocessed, leaving a paid order unpaid).
- B2B bulk reorder prices variant lines at the variant's price (it used the parent's 0.00 placeholder).
- Bookings: closes three overbooking paths, applies a room's adult limit, and enquiries keep the guest's chosen date and party size.
- Back-in-stock subscribers are emailed when stock returns; re-cancelling an order no longer frees other orders' stock holds.
- Agent tools: catalog and SEO update tools apply the fields they are given (price changes stay on the gated price tool); the recent-orders, order-summary and revenue tools work again.
- GA4: product views are sent for shoppers (not crawlers), at the shown price, without delaying the page; cart and order lines report what was charged.
- Journal: stores no longer serve another store's sample essays. The nightly SEO audit is no longer throttled by its own store and completes on large catalogs.
- Storefront and SEO: low-stock badge, account points page title, titles clamp on a word, honest sitemap index with vendor pages, quick-search and PDP stock notices agree with checkout, full search queries, trust-strip rating, web-story logo.
- Dashboard: the Theme builder preview renders; the marketplace Reports page loads; re-posting a review keeps its moderation; a taken profile email shows a message instead of an error.
- The self-improvement analyzer uses the configured AI provider again.

## v0.75.18 — 2026-09-27

**Product editor keeps stock tracking and shipping on save**

- Saving a simple or bundle product in the dashboard editor no longer switches stock tracking and shipping off, and Featured/Taxable can be unticked again (they now appear once, in the Status card, for every product type). Digital products still never track stock or ship — the server decides that now.

## v0.75.17 — 2026-09-27

**Emails and search sync run again (worker task registration)**

- The Celery worker never registered tasks defined outside an app's tasks.py, so it discarded them: every order-lifecycle and newsletter email (since 2026-07-12), the search-index sync, and the query-embedding warm-up. The owning apps now import them, and a test boots a worker-like interpreter to catch any task the worker would not know.

## v0.75.16 — 2026-09-27

**Security: merchant-capable agents require staff to invoke**

- The agent invoke endpoints (REST /api/agents/<name>/invoke and /stream, and the GraphQL invokeAgent mutation) now treat the generic Worker (audience 'any') like a merchant agent: staff only. One predicate serves both surfaces.
- A Bearer token must hold every scope an agent holds (or the wildcard) to invoke it, so a narrow token can no longer reach tools outside its own scopes through an agent.

## v0.75.15 — 2026-09-24

**Dashboard settings: General leads the categories again (after Settings overview)**

- Restore General to the top of the settings categories so the menu reads Settings overview → General → Payments → Shipping → Taxes → …

## v0.75.14 — 2026-09-24

**Dashboard settings: General moves below Payments/Shipping/Taxes**

- Reorder the settings categories so commerce config (Payments, Shipping, Taxes) leads and store basics (General) follows the group, in both the settings sidebar and the overview cards.

## v0.75.13 — 2026-09-24

**Unify the two update pages into one 'Version & updates'**

- The updater (check / apply core + app/theme updates) and the changelog lived on two separate dashboard pages. Fold the updater into the single Version & updates page: it now shows the running version, the platform + per-app/theme update checks with one-click apply, and the full changelog.
- /dashboard/updates/ redirects there while the release_notes app is on, and still renders the standalone updater when it's disabled (the update mechanism survives a disable). Settings card relabelled to match.

## v0.75.12 — 2026-09-24

**Linda chat: composer stays put when the sidebar nav is expanded**

- The desktop sidebar (lg:static, inside a min-h-screen flex body) had no height bound, so expanding a nav group grew it past the viewport, stretched the content column, and pushed the Linda chat composer — an absolute inset:0 child of #main-content — below the fold.
- Pin the desktop rail to the viewport (position:sticky; height:100dvh) so its own nav scrolls internally instead of growing the page. The composer stays fixed at the bottom on every page.

## v0.75.11 — 2026-09-24

**Product editor: saving works again (un-nested variant forms)**

- The variant delete/add/edit forms were nested inside the product form, which is invalid HTML — the browser adopted the add-variant modal's empty required name/SKU into the product form, so native validation aborted every save ('An invalid form control is not focusable') before it could run.
- Un-nested them: delete buttons now target their form via form=, and the add/edit modals are dialogs outside the product form. Saving now succeeds and runs through the interactive AJAX path — a button spinner ('Saving' → 'Saved'), no full-page reload.

## v0.75.10 — 2026-09-23

**Deeper, unique hotel pages: data-grounded 'Staying in' intro + 'Best for' profile**

- Hotel detail pages were thin and shared one boilerplate 'Staying in…' paragraph across all 68 (SEO audit). New stay_content composes a unique intro from each property's own type, star rating, region and the real nearby-place names, plus a 'Best for' audience profile derived from its type/stars/amenities. No invented facts, no LLM — pure and unit-tested.

## v0.75.9 — 2026-09-23

**Fix montenegro header hiding under the admin bar + dashboard icon baseline alignment**

- Montenegro: the admin-bar offset targeted .topbar (which this theme doesn't use), so with the admin bar now correctly pinned the header slid under it — offset the real <header> and the home categories rail by 32px instead.
- Dashboard: Remix icon-font glyphs render low on the baseline; flex-center every icon glyph in its box (not just on .btn/.nav-link surfaces) so the top-bar search field and other icon+element pairs align.

## v0.75.8 — 2026-09-23

**Montenegro SEO: hotels hub meta description + trimmed over-long hub metas**

- The /hotels/ hub had 1,700+ words but no meta description (stay_detail set one, stays_index didn't) — added a 154-char description. Trimmed the /events/ (167) and /places/ (172) hub meta descriptions to a SERP-friendly ~154 chars.

## v0.75.7 — 2026-09-23

**Fix the admin bar scrolling away and leaving a gap above the sticky header**

- The motion plugin's page-enter animation ran on <html> with a transform keyframe, which makes the root a containing block for position:fixed — so the staff admin bar scrolled away with the page instead of staying pinned, leaving a ~32px hole above the sticky store header on every theme (visible only when signed in). The entrance is now an opacity-only fade.

## v0.75.6 — 2026-09-22

**Self-heal the legal pages if their seed was ever swallowed**

- gdpr now re-runs its idempotent legal-page seed on post_migrate, so a seed that failed once (e.g. mid store-cutover) and left the 0002 migration marked applied with zero pages — 404ing every footer legal link — recovers on the next deploy instead of staying broken forever.

## v0.75.5 — 2026-09-22

**Fix product pages crashing on any tagged product**

- PDP 500'd for every product carrying a tag (180 of 684 on the supernatural store) — the tag-chip link used {{ tag.slug|default:tag.name }}, but GraphQL returns tags as plain strings, so the eager filter argument raised VariableDoesNotExist. Now uses {% firstof %} across all three themes; renders string and object tags alike.

## v0.75.4 — 2026-09-22

**Bigger, left-aligned product image on the Supernatural Shop PDP**

- The product-detail image was capped at ~412px and centred in a narrow 2fr/3fr column, inset ~48px from the page's left edge. Both were sized for portrait book covers: the column comment literally says a cover "doesn't need half the page", and the product_gallery plugin caps the hero by (100svh − reserve)/1.5 — the 1.5 being a 2/3 cover ratio that under-sizes this store's square images.
- The PDP now uses a 50/50 split; the image fills its column (~640px, +55%) and its left edge lines up with the breadcrumb. Scoped to the supernatural_shop theme (overrides the shared plugin with !important) — dotbooks and montenegro keep their book-cover layout. Mobile (<900px, single column) is unchanged.

## v0.75.3 — 2026-09-22

**Supernatural Shop copy drops leftover book-shop vocabulary**

- The Supernatural Shop theme is a clone of the book theme, so an essential-oils store showed book vocabulary in its copy: the PDP said "About this book", "Reader questions", "Reader letters" and "Readers who picked this also reached for"; the cart column read "Book" and its empty state said "pick a book or two"; checkout said "Browse books"; the privacy page said "ship you a book"; account pages said "book reviews" and "for other readers". All 12 are now product-neutral ("About this product", "Common questions", "Customer reviews", "Item", "Browse the shop", "ship your order", …).
- The shop's deliberate apothecary voice is untouched: the "Made for the workbench, not the bookshelf" tagline and the "shelf / bench" metaphor stay, because they are the brand, not a leak.
- Book-taxonomy nav panels (authors/genres/topics) and the /authors/ page are book_product-driven and off on this store, so they don't render — left as-is rather than editing dead templates.

## v0.75.2 — 2026-09-22

**Product cards show clean text, and survive the book vertical being off**

- Supernatural Shop product cards rendered raw HTML entities — "bring it back&#8230; It&#8217;s been…" — because the card used |striptags, which removes tags but leaves entities to escape into literal text. It now uses first_sentence, which decodes entities and strips markup into clean prose (matching the other themes).
- That filter, first_sentence, lived in book_product's book_extras — but every theme's shared product card uses it, and montenegro + supernatural just disabled the book vertical. Their cards `{% load book_extras %}`, which fails to parse once book_product is uninstalled: a latent 500 that only stayed hidden because those stores have no catalog products to render a card for. first_sentence moved to core's morph (always loaded); the three cards no longer load book_extras.
- Guarded both ways: core/tests/test_first_sentence.py (entities/markup never leak) and a scan that fails if any theme's shared _product_card.html loads book_extras again.

## v0.75.1 — 2026-09-22

**Supernatural Shop product images are no longer tiny squares**

- The Supernatural Shop product grid packed up to 6 columns on desktop, rendering every product an ~208px square — bookshelf density inherited from the book theme, wrong for a boutique shop of essential oils, hydrosols and ritual goods. It now shows 2 columns on phones, 3 on tablets and 4 on desktop, so each product image is ~318px — about 50% larger.
- Scoped to the supernatural_shop theme's own base.html; dotbooks (dot_books) and Montenegro keep their own layouts untouched. The horizontal --rail carousels set their own flex layout and are unaffected.

## v0.75.0 — 2026-09-21

**A non-book store can switch off the book vertical**

- book_product ships as a default app (the first Morpheus store sold books), so the Montenegro travel marketplace served live /genres/, /authors/, /series/ pages and a "Book taxonomies" dashboard page it can never fill. A new MORPHEUS_DISABLED_APPS env lets a deployment subtract a default app; montenegro + supernatural switch off the book vertical (book_product, audiobooks, and the entirely book-gated eco_impact) in their own Coolify env.
- This deploy changes nothing on its own: a store that sets no MORPHEUS_DISABLED_APPS — dotbooks — is completely unaffected and keeps its whole book vertical. The switch is opt-out, per deployment, no code fork.
- book_product's Genres/Topics nav context processors moved from settings.TEMPLATES to register_context_processor, so a store with the vertical disabled runs none of that code instead of querying unloaded models on every request. INSTALLED_APPS also now dedupes, so listing an app in both the default and extra lists can't double-register it.

## v0.74.1 — 2026-09-21

**Hotel stay policies are data-driven, not hardcoded in the theme**

- The stay-policies block added in v0.74.0 hardcoded the four policy keys and their labels in the montenegro theme. The theme no longer knows the shape of a hotel's policies dict: POLICY_LABELS (the plugin's models) owns the labels and their order, a _policies view helper resolves them, and the template just loops what it is given — the same arrangement amenities already use.
- A policy key the theme has never heard of now renders, humanised, with no theme edit — so adding a policy is a data change, not a template change. Existing hotels render exactly as before.

## v0.74.0 — 2026-09-21

**Hotel pages now link out to the region around them**

- A montenegro hotel page ended at its room list with two generic links. It now carries three internal-linking blocks: the destination guides in the hotel's region (/places/), other hotels in the same town and region (/hotels/), and the stay's own cancellation, children, pets and payment policies — a field that was stored on every hotel but never rendered.
- The related-hotels rail is ordered by star class, a real attribute, and shows ★ — never the guest rating this store stopped publishing. Same-town hotels rank ahead of the wider region; a hotel never links to itself, and an inactive hotel or vendor never appears.
- This is the audit's §4.2 hub<->spoke: a stay now points at the region pages that rank for its area, and they point back, so crawlers (and readers) can move between them. Every block is hidden when it has no data, so a hotel with no region or policies degrades cleanly.

## v0.73.3 — 2026-09-21

**Every hotel got its own meta description**

- montenegro's hotel pages drew their meta description from a string built out of star rating, type and town alone, so nine 4-star Podgorica hotels all published "An upscale hotel in Podgorica." — 18 such groups, 52 hotels, the site audit's top warning.
- Each hotel's meta description now leads with its own name and names its real amenities ("… in Podgorica, Montenegro, with a pool, a restaurant and a gym"). Across all 100 live hotels: 100 distinct descriptions where there were 66, every one inside the 70–160 character window, and none naming an amenity the hotel does not have.
- The generator was fixed and a `refresh_hotel_blurbs` command rewrites the already-seeded hotels in place. It only touches a description still holding the old generated string, so a hotel a host has since written up keeps its own words.
- Nothing a shopper sees changes: the hotel page's on-page description was already unique and is untouched.

## v0.73.2 — 2026-09-21

**The AI feed stopped claiming reviews nobody wrote**

- `/ai/products.json` put an `aggregateRating` on 225 of the Montenegro store's 242 listings — 40,733 reviews in all — read from the denormalised `rating`/`review_count` columns. The database held 559 reviews, every one written by `seed_reviews` with no booking behind it, and the 100 hotel ratings were computed from a hash of each hotel's slug: hotels have no review model at all.
- A rating is now claimed only from reviews carrying the evidence `create_review` demands — a confirmed or completed booking (`booking_marketplace/services.py:verified_reviews`). The experience page's `aggregateRating` and its `Review` nodes come from that one set; the page had claimed "4.8 from 3 reviews" whenever the columns said so, whatever it showed.
- Hotels never carry a guest rating in the feed now, matching the hotel page, which already omitted it for exactly this reason. The hotel's star class is a fact about the hotel and stays.
- Nothing changes on the page a shopper sees: which reviews a merchant displays is their content. What the platform asserts to Google and AI crawlers is not.
- The feed computes the verified rating for every listing in one query, guarded by a test that fails if it ever becomes one query per row.

## v0.73.1 — 2026-09-21

**404 pages were titled Error**

- The shared 404 passes title='Page not found' to storefront_head, but _title_from_object only reads the page's OBJECT and an error render has none — so _fallback_title Title-Cased the subtype and every 404 shipped as 'Error — <store>'. The resolver now names the error page explicitly, and a title the template supplies still wins.

## v0.73.0 — 2026-09-21

**One store's brand was published on every other store**

- The storefront shell hardcoded dot books inside SEO descriptions, so two other live businesses introduced themselves to Google as a bookshop. supernatural-shop.com About read 'dot books is an independent bookshop, run by readers, for readers'; montenegro-experience.me Shipping read 'How dot books ships your order — tracked, signed-for, free over 40 dollars'. Verified live on both before the fix.
- The shipping line is the serious one: a rate and a threshold published on stores whose checkout has no such rule — the same shape as the invented shippingDetails in the offer-claims landmine, a promise checkout will break. It now describes delivery generically and names no rate the shipping app did not supply.
- Worse still, the CCPA opt-out page asserted 'DotBooks does not sell personal data' — a privacy claim, under another company's name, on every store. It now describes the RIGHT rather than any store's data practices, which the shell has no way to verify.
- Descriptions come from the merchant's own StoreSettings (store_name, store_description / meta_description), and fall back to nothing rather than to invented copy. 'All books' was hardcoded in six places for titles and breadcrumbs, so an oils shop's listing was titled All books; the book vertical owns that word now and every other store gets the neutral one.
- templates/404.html overrode the whole seo block with its own title and robots meta, so error pages on every theme without their own 404 shipped one store's brand, no canonical, no Open Graph — and the v0.70.3 error-page noindex rule could never reach them. It calls storefront_head now. templates/500.html renders with an empty context so its brand is simply gone.
- Guarded by storefront/tests/test_store_identity.py (no brand and no 'All books' anywhere in the shell) and the head-contract guard extended to the shared error templates.

## v0.72.2 — 2026-09-21

**The sitemap dashboard and the SEO audit saw a fraction of the real sitemap**

- Both read iter_sitemap_entries(), which yields only the URLs seo builds itself. A vertical's routes arrive through the SITEMAP_URLS filter and were invisible to both: on the Montenegro marketplace the Sitemap page reported 59 URLs while /sitemap.xml served 343, and the new site audit checked the same 59 — every booking, stay, place and event, i.e. the entire commercial catalogue, was skipped by the two screens that exist to cover it.
- Both now read the merged corpus. Contributed URLs get their own count rather than being absorbed into manual_count, which means a hand-written SitemapEntry row and would have misreported both. Guarded by a test asserting the dashboard total equals what /sitemap.xml actually serves.

## v0.72.1 — 2026-09-21

**Site audit reported every page as a redirect on production**

- SECURE_SSL_REDIRECT is on in production and off in dev, so the in-process request the audit makes was 301ed to https by SecurityMiddleware before it reached a view. The first production run reported 59 of 59 sitemap URLs as critical Sitemap lists URLs that redirect — the dashboard lying at maximum volume, and invisible to every local test because dev does not set the flag. The audit now makes a secure request, and a test pins SECURE_SSL_REDIRECT on so this cannot regress.

## v0.72.0 — 2026-09-21

**The SEO page shows what is wrong, not how many of things there are**

- The page led with five counters — meta complete, redirects, 404s, keywords, audits. None of them is a problem you can act on: '12 redirects' is a fact, not a finding. And none could surface the three defects a paid audit of a live Morpheus store actually found in Sep 2026, because all three exist only BETWEEN pages and all three render as valid markup: two URLs sharing a title, a sitemap inviting crawlers to a URL that redirects, and a bilingual store emitting no hreflang.
- New site-wide scan (seo/services/site_audit.py) renders every URL in the sitemap through the real stack and reports twelve classes of finding, each with the reason it costs traffic, up to five real example URLs, and a link to where it is fixed. Ordered worst-first by severity then page count, with a health score and head-coverage bars measured from what the page RENDERED rather than whether a column is non-empty (the seo_gap landmine).
- It never runs in a request: a full render per URL inside a live request would re-enter the middleware stack and hold a worker for the length of the catalogue. It runs nightly at 03:10 via a new beat task, on demand from `manage.py seo_site_audit`, or from the page's Scan button which dispatches to a worker — and says so plainly when no broker is reachable rather than reporting 'queued' for work that never ran.
- Results are cached, not stored in a table: this is derived data that is recomputable at any time, so a migration would buy history nobody needs. The cache outlives a daily run by two hours, so a failed night shows the previous report instead of an empty page.

## v0.71.0 — 2026-09-21

**Product image shape is a setting, not a book cover**

- Every image frame on the platform was hardcoded 2/3 — a book cover — because the first store here sold books. Six in the dashboard alone (the product list's h-10 w-7 = 28x40, the media library tile and modal, the cover slot, the variant modal) plus every theme card. A store selling soap, tours or wine showed square photographs letterboxed into portrait slots in the merchant's own product list.
- Nothing could change it: the Images panel's grid_image_width/height and og_image_width/height had ZERO consumers in the tree — the 'a settings field with no consumer is a lie' landmine, four keys over. grid_* was superseded by the on-demand /img/<fmt>/<w>/ resizer; nothing on this platform generates an og:image at all (SeoMeta.og_image is a URL the merchant supplies). Both pairs are removed.
- New Settings → General → Images: image shape (square / portrait / tall / landscape / wide / original), how images fill the frame (cover / contain), image quality (40-100, was hardcoded 82/60/85 per format), and an off-by-default crop that bakes the shape into the stored variant.
- One resolver, core/images.py, read by the dashboard, all three themes and the variant pipeline, so they cannot drift on what shape an image is. It reads the catalog plugin's config by name — the same inversion core/agents/guardrails.py uses — so neither shell imports the other's plugin.
- The {% image_frame_style %} tag emits nothing until a merchant actually chooses, so an existing storefront is never reshaped on deploy: dot_books keeps its portrait frames, and the dashboard falls back to square, which is the fix.

## v0.70.3 — 2026-09-21

**Error pages asked to be indexed**

- The 404 template resolved as an ordinary static page, so the head document emitted 'index, follow' on every error page of every theme. Removing montenegro's hand-written noindex in v0.70.2 exposed it: what had looked like a duplicate-directive bug was a theme papering over a resolver gap. resolve_page now recognises Django's documented 404 context ({request_path, exception}) and returns a private page with 'noindex, follow' — noindex because the page is not worth indexing, follow because its nav is the same nav as everywhere else.

## v0.70.2 — 2026-09-21

**404 emitted two robots directives; the contract guard now checks every theme that signs it**

- The montenegro 404 carried its own <meta name="robots" content="noindex"> next to the one the head document emits for a KIND_PRIVATE page — two directives for one URL, which is precisely what head_contract = 1 exists to prevent.
- It survived because HeadContractTests renders only the ACTIVE theme, and CI runs with dot_books. A second theme could sign the contract and never be looked at. themes/test_head_contract.py now also scans every theme declaring head_contract for tags the head document owns, with no request cycle — Django comments are stripped first (a comment may legitimately quote the markup it warns about) and AMP templates are exempt, since the AMP spec requires each to carry its own canonical.

## v0.70.1 — 2026-09-21

**FAQPage reads the article's own labelled FAQ section**

- The H2-only reader found FAQ content on 1 of 34 live journal articles — while 33 of them end in a literal 'Frequently Asked Questions' H2 whose H3s are the questions and the paragraphs beneath are the answers. That section is the article declaring its own FAQ, which is also exactly what Google requires (the Q&A must be visible on the page in that form). Serbian headings recognised too. The question-shaped-H2 reader stays as the fallback; neither ever converts a noun-phrase heading into a Question.

## v0.70.0 — 2026-09-21

**Montenegro SEO/AEO audit: hreflang, /categories/, llms.txt and journal markup**

- hreflang x-default named whichever page emitted it, so / declared / the default and /sr/ declared /sr/ — two contradictory claims per cluster, which is the same as none. It now names the LANGUAGE_CODE tree.
- /categories/ 301'd unconditionally to /genres/, a route only the optional book_product app mounts, while the sitemap advertised it — so every store published a sitemap URL that redirects, and a non-book store redirected into a 404. The shell's own category index is restored (both themes already shipped the orphaned template), and the sitemap entry moved to its owner.
- llms.txt emitted 45 double-slash URLs (a missing rstrip the agents.md renderer already had) and opened a '## Products' heading before checking for rows — telling AI crawlers the shop had no catalogue. New SEO_LLMS_SECTIONS filter: booking_marketplace now publishes its experiences and stays.
- Journal bodies authored as full documents repeat the title as their own <h1> plus a byline, both of which the template already renders; 19 live articles shipped two <h1> elements. Stripped at the journal_dict seam, so existing content is fixed without a re-seed.
- author.sameAs, citations and wordCount reached no live page: every theme passes them to {% seo_article_jsonld %}, which the head contract shims to ''. They are now read from the entry by the graph builder.
- FAQPage for journal articles, built only from H2 headings that are genuinely questions — converting every H2 would assert questions the page never asks.
- booking_marketplace stopped seeding placeholder Privacy/Terms pages that duplicated gdpr's; seed_cms_pages retires the existing rows to draft and seed_seo_redirects 301s their paths.

## v0.69.1 — 2026-09-21

**Broken product images now fall back cleanly, including the homepage hero**

- A product whose image file is missing now shows its title card everywhere, including the homepage hero — that one slipped through the previous release because it loads earlier than the rest of the page.

## v0.69.0 — 2026-09-21

**Product photos fill their frames, and Montenegro pages tell search engines the truth**

- Supernatural Shop: product images now fill their card instead of sitting at a third of the width with empty space beside them, and the fake book-spine shadow that was drawn over every photograph is gone.
- A product whose image file has gone missing now shows its title card rather than a broken-image icon.
- Montenegro: every page's title, canonical, robots and social-share tags now come from one place, so the shop finally publishes language alternates for its Serbian pages — search engines could not tell the two languages apart before.
- Montenegro: the homepage has a destinations strip; the code for it existed but no page had ever shown it.

## v0.68.7 — 2026-09-20

**CI is green again, and the Montenegro store's live SEO and Serbian defects are fixed**

- Fixed three different Montenegro pages sharing one browser-tab title and one search-result title: the experiences list, a category-filtered list and the Shop each have their own again.
- The Serbian listing heading and the Highlights section on an experience page now actually appear in Serbian; the heading's translation had been stranded by an English copy change.
- The journal seeding command no longer deletes store pages it was only ever meant to retire — it unpublishes them, so nothing a merchant wrote is destroyed.
- Developer-facing: the build's lint and test gates pass again after the Montenegro fold, and the booking app's 180 tests run in CI instead of erroring.

## v0.68.6 — 2026-09-18

**Your store's name, not ours**

- Every document an AI shopping agent reads to identify your store — the UCP, Trusted-Agent, MCP and plugin manifests — now carries your store name and contact address instead of the platform's. They previously introduced every shop as 'Morpheus' with a support address that does not exist and a terms link that 404s; the contact and logo are now omitted entirely when you have not set them.
- Apps whose inventory is not a catalog product (bookings, stays, tickets) can now add their own entries to the sitemap and the AI shopping feed, so a store built on them no longer advertises an empty catalogue to crawlers.
- Fixed the referral block on the account page, which could fail to render and take the whole block with it.

## v0.68.5 — 2026-09-17

**Real covers in the shop window**

- The homepage slider now features only books with real cover artwork. The 752 classics carrying an auto-generated typographic cover keep it on their product cards and still sell normally — they just no longer lead the front page.
- Bigger type in the slider's left column, so the copy reaches across the page instead of leaving a channel of empty paper beside it.
- Slightly wider page margins throughout.

## v0.68.4 — 2026-09-17

**The book fills the shop window**

- The featured book now runs the full height of the homepage slider, flush to the right margin, with a proper drop shadow — it used to float mid-page at a third of the height.
- The slider is half as tall (1334px to 663px), so the shelf below it is visible on landing. A single 120-character book title had been setting the height for all four books.
- Long titles now step down the type scale instead of running to nine lines; the copy and the book share the same top and bottom edge.

## v0.68.3 — 2026-09-16

**The nightly SEO scan runs again**

- The daily SEO scan has failed on every run since 1 June: it looked for a description column that content pages have never had, so the scan died before it could check a single page. It now completes and finds 8 pages that need a description.
- Products are no longer reported as missing an Open Graph title — a blank one renders from the page title, so there was nothing to fix. That rule alone was 648 of 861 products of phantom SEO debt.
- A description saved in the SEO panel now counts: a product or page described there is no longer reported as missing one.

## v0.68.2 — 2026-09-15

**Linda follows orders to their products**

- Fixed: when Linda looked at the products in an order, she often could not find them, because order lines use each variant's SKU. She now finds the product from either SKU, and order details include each line's product.

## v0.68.1 — 2026-09-15

**Linda's longer answers are no longer lost**

- Fixed: after about ten steps of work, or every tenth message in a conversation, Linda could finish her answer but show "I couldn't put an answer together" instead. Her answer now always arrives.

## v0.68.0 — 2026-09-15

**See Linda work**

- While Linda works you now see what she is doing: each store lookup or change appears in the chat as it happens, with a running "Linda is working" timer.
- Linda can take up to two minutes on a message by default (up to about three, in Settings → AI → Janus), so bigger questions finish instead of timing out.
- Long conversations stay quick and affordable: Linda no longer re-reads the whole history twice, and starts a fresh working session after a long pause or many messages, with a short recap.
- Each reply now records the AI tokens it used, so the conversation cost panel shows Linda's spend and the daily spend cap in Agent guardrails includes it.
- Sales summaries now state the currency instead of guessing it.

## v0.67.0 — 2026-09-15

**Linda can do the job**

- Linda can now reach the store tools merchants actually ask about — stock and restocking, SEO checks, order fulfilment and shipping, product edits, returns, promotions, reviews, apps and more — in every mode. Sales, Support and Operations modes were limited to a single tool before.
- Every change Linda makes now waits for your own yes in the chat, including changes that previously ran without asking. Saying yes once is enough; she no longer asks twice.
- Linda answers faster: she thinks at a quicker level by default (Settings → AI → Janus → How hard Linda thinks), no longer carries dozens of unrelated built-in skills, and no longer browses platform internals looking for tools.
- Clearer answers: Linda leads with the answer, stops naming internal tools, and says plainly when something took too long instead of reporting an AI provider error.
- Fixed: store settings and app descriptions could not be read; tool discovery failed while the cache was down; external MCP clients were refused by a security check since v0.64.0.

## v0.66.1 — 2026-09-15

**Deleted notes are fully forgotten**

- Deleting a note on Settings → AI → Janus now also removes it from Linda's memory journal, so she can no longer recall it.
- Linda's notes about one team member are no longer written to the store-wide memory journal, where colleagues' conversations could find them.

## v0.66.0 — 2026-09-15

**Linda keeps what she learns**

- What Linda learns while she works — notes about the store, notes about each team member, skills she writes and lessons from past work — is now kept in the store's database and used in every conversation. It survives redeploys on any host, with no disk volume or Coolify storage needed.
- Settings → AI → Janus has a new switch, "Linda keeps what she learns", and a "What Linda has learned" card where you can review and delete any note, skill or lessons. Each team member sees only Linda's notes about themselves. Deletions are recorded in the audit log.
- Learned notes can guide Linda but never approve anything: every store change still needs your own yes in the chat. Skills she writes are scanned before they are saved.
- Linda saves memories only through her engine's own memory now; the separate memory.remember and memory.forget tools are no longer offered to her. Existing remembered facts still reach her.
- The Janus settings page no longer shows its breadcrumb twice.

## v0.65.0 — 2026-09-14

**Janus settings page, and Linda runs only on Janus**

- New page: Settings → AI → Janus. Turn Linda on or off, use the store's AI provider or pin one just for Linda, cap tool steps and the time per message, add standing instructions, switch the built-in store skills on or off, and run a connection test. Changes are recorded in the audit log.
- Linda now runs only on Janus. The old built-in assistant loop is gone, along with its fallback and the LINDA_ENGINE and LINDA_MCP_TOKEN settings.
- Removed Linda's self-coding features: the Self-development page, code proposals and their review, and the weekly tool-drafting job. The staged-changes inbox is unchanged.
- Removed old API endpoints: /api/agent-tools/openai.json, /api/agent-tools/anthropic.json, /api/mcp/tools/list, /api/mcp/tools/call, and /dashboard/assistant/invoke/. Use the MCP servers under /mcp/ instead; see MIGRATING.md.

## v0.64.1 — 2026-09-14

**Linda answers again**

- Fixed: every Linda message failed with a permission error since v0.63.0. Linda kept her working files inside the app folder, which the server can't write to. They now live in a private temporary folder, or wherever LINDA_JANUS_HOME points.
- Linda now stops after 8 tool steps per message and answers, instead of exploring until the 55-second limit cut her off.

## v0.64.0 — 2026-09-14

**Linda can use the store's tools again, with your approval on every change**

- Linda's Janus engine can now read and act on the store. Each chat turn carries a short-lived signed identity for the staff member and conversation, so the store's tool server knows who is asking.
- Every change Linda proposes still needs your own yes in the chat. Approval is bound to the exact change, works once, and 'no' or 'but not that one' always wins.
- Fixed: a request that already contained an approving word, such as 'set the price to 20, ok?', could approve its own retry before you ever saw the proposal. Approval now only counts from a message you send after Linda asks.
- The Sales, Support and Operations modes now run on Janus too, and still limit which tools Linda can see and use.
- Every change Linda attempts, allowed or refused, is recorded in the audit log under your name.
- Linda stops starting new turns once the daily run or spend limit in Agent guardrails is reached.
- Removed the static Linda MCP token setting; nothing replaces it and nothing needs configuring.
- Linda's first reply no longer starts with a Janus security-scanner warning, and Janus reaches the store's tools inside the server instead of through the public internet.

## v0.63.1 — 2026-09-13

**Linda on Janus: store-only tools, working follow-ups, correct provider**

- Janus turns are restricted to the store's tools and skills. Before this, every turn loaded Janus's default toolset — shell, file writes, code execution, browser — running as the user that owns the app.
- Follow-up messages work. Janus's continue flag only resumed sessions tagged for its own CLI, so every second message in a conversation failed; turns now resume by stored session id and start fresh if that session is gone.
- Janus uses the store's configured AI provider and model. It previously guessed from environment keys, sent turns to OpenRouter with the wrong key, and never saw a key saved in the dashboard.
- Janus is installed with its MCP client, without which it had no store tools at all; the image build now fails if that client is missing.
- Replies are clean text (quiet mode), and Janus always runs in the conversation's own home so it never picks up an engine checkout's developer instructions.

## v0.63.0 — 2026-09-13

**Janus is the store agent; Linda is brand**

- Janus Agent is always installed from magnetoid/janus@main and is the default store engine. Linda remains the merchant-facing name.
- Each conversation home loads bundled daily-ops skills: orders, catalog, content/SEO, and store operator.
- Tests still force the in-process loop. Restricted modes and YOLO stay fenced.

## v0.62.0 — 2026-09-11

**Linda's Janus subprocess engine, gated and opt-in**

- Linda can run her turn on an out-of-process Janus engine (LINDA_ENGINE=janus). Default stays 'legacy': a subprocess reaches its tools over MCP, so it bypasses the in-process scope/budget/deadline/consent stack and the write audit.
- The engine subprocess no longer inherits the platform environment — it gets an allowlist, so DATABASE_URL, SECRET_KEY and payment keys stay in the parent.
- Auto-approve (Janus yolo mode) is off unless LINDA_JANUS_AUTO_APPROVE is set; on, it would make core/safety.py's FORBIDDEN_PATHS unenforceable for that process.
- A scope-restricted conversation mode (sales/support/ops) falls back to the in-process loop instead of silently receiving the wildcard tool palette.
- Fixed: inverted trailing-slash handling that broke every MCP tool call, a write-once config that pinned a rotated token, a hardcoded loopback port, discarded conversation history, a crash-after-partial-output reported as success, and a JSON envelope parsed from only the first 200 characters.
- Turn timeout now defaults to 55s (under GUNICORN_TIMEOUT) and failures emit a self-improvement signal. Janus image build pinned to a commit instead of @main.

## v0.61.3 — 2026-09-04

**Homepage hero: the book sits closer to its title**

- the gap between the copy and the cover is tightened, and both columns are content-sized so a short title no longer leaves a gulf across to a right-pinned cover
- on a phone the book leads again — v0.61.2's DOM reorder had pushed the cover below the dots

## v0.61.2 — 2026-09-03

**Homepage hero: the remembered editorial composition**

- copy on the left, one large cover on the right, dot navigation under the copy — the small-cover rail is gone
- the book title returns to display-xl as the dominant line (the "two big texts" arrangement), with "The book that moved this month." leading above it
- still no autoplay, no decode effect, no JS measurement — the constant-geometry panel stage is unchanged

## v0.61.1 — 2026-09-03

**Homepage hero: the original editorial opening returns**

- "The book that moved this month." — the shop's first hero headline — leads the bookshop window again as its single display headline
- the selected book's title is demoted to the first hero's serif italic line, so two headlines never compete in one column
- the four-cover shelf, no-autoplay behaviour and geometry-not-measurement layout of v0.51.0 are unchanged

## v0.61.0 — 2026-09-03

**Outbound SSRF gate for server-initiated fetches**

- SECURITY: webhook delivery POSTed to a stored endpoint URL with no SSRF guard and no validation at creation. A staff user — or any agent holding system.write — could register a webhook pointing at http://169.254.169.254/ (cloud instance credentials) or an internal admin port, and Morpheus would POST event payloads to it from inside the network, with retries. Both sinks (webhooks_ui delivery and core.tasks) are now gated.
- The SSRF check is promoted to core/net.py as a reusable seam and catalog now delegates to it instead of keeping its own copy — two copies of a security check drift, and the looser copy becomes the hole. It resolves the host and requires EVERY returned address to be public; literal metadata IPs are blocked belt-and-braces.
- A transient DNS failure is deliberately distinguished from an unsafe host (UnresolvableHostError, a subclass so plain catches still work). Conflating them would let a brief resolver outage permanently fail every queued webhook instead of retrying it; allowing the retry concedes nothing, since an unresolvable host cannot be connected to and the full check reruns if it starts resolving. The catalog download path stays strict via a non-raising wrapper — a one-shot synchronous agent fetch should fail fast, not retry.
- Known limit, stated in the module: getaddrinfo resolves, then requests resolves again on connect, so DNS rebinding (TOCTOU) remains theoretically open — closing it needs a pinned-IP transport adapter. What is guaranteed is that a host resolving unsafe at check time is refused.

## v0.60.0 — 2026-09-02

**GraphQL wired to the RBAC capability seam**

- has_scope() granted on is_staff alone, so a role revoked in the dashboard still had full GraphQL access — the surface consulted core/authz.py nowhere. Session-authenticated staff now route through a scope-to-capability map (admin:seo -> seo.write, read:orders -> orders.read, ...), which is what finally makes a dashboard role change reach the API. This closes the deferred 'eight divergent GraphQL auth patterns' item from the API audit.
- Three deliberate safety properties. check() is used, never has_capability(): check() is mode-aware, so under the default 'log' mode a failed check still returns True while recording the would-be denial — this changes NO behaviour today and starts denying only when a merchant flips enforcement (has_capability would have denied immediately, i.e. a lockout). An unmapped scope keeps the previous is_staff fallback, so adding a resolver can never accidentally deny. Bearer tokens are untouched — a token is judged by its own scopes; vendor:self is deliberately unmapped because it describes a customer-owned relation, not a staff capability.

## v0.59.0 — 2026-09-02

**System-wide RBAC capability coverage (roadmap Milestone 1.2)**

- Capability coverage expands from 43 to 250 gated views (~13% to ~77% of the staff surface) across 64 files — the roadmap's Phase 1 milestone, and the prerequisite its own risk-mitigation section names for scoping external AI access. NOTHING DENIES YET: enforcement_mode stays 'log', which records what would be denied without denying it, and is what makes a sweep this size safe to land at once.
- marketing.read / marketing.write added to the admin + marketing_manager role templates in the SAME change as the views that demand them. This is mandatory, not cosmetic: a capability no role can hold denies EVERYONE once enforcement flips. Guarded by core/tests/test_authz.py::CapabilityVocabularyTests, which passes on all 250.
- Two corrections made mid-sweep. (1) Classifying read-vs-write by view NAME under-gated 65 mutating views behind a .read capability — e.g. tax/dashboard.py:regions, a POST-handling dispatch view; re-scanned by actual POST handling and upgraded 54 to .write. (2) seo/views.py already uses a BETTER pattern — page gated on .read, enforce(request, '<domain>.write') inside the POST branch, so a reader can open the page but not mutate it. Those 13 views were detected and deliberately left alone rather than flattened into the cruder page-level gate.
- Before flipping enforcement_mode to 'enforce' (a separate, deliberate decision): superusers bypass and the seam falls back to is_staff when rbac is absent, so exposure is narrow but real — staff who are not superusers and hold no RoleBinding would be denied. Provision bindings, then confirm a week of 'would deny (log-only)' warnings is empty.

## v0.58.0 — 2026-08-21

**GraphQL cache correctness + agent scope semantics**

- Response-cache correctness: the cache key now folds in the per-visitor vary axes (market, display currency, language) — an anonymous EUR or /fr/ visitor's response could previously be replayed to the next USD/en guest for the full 5-minute TTL. The 'cart' substring guard is replaced by a parse-based, deny-by-default allowlist of public catalog root fields, which inherently excludes mutations, introspection, the cart family, scope-gated CMS/SEO fields, and anything added later.
- The GraphQL cache middleware now runs BELOW the rate limiters, so a cache HIT is still metered (it previously short-circuited the limiter). Invalidation binds PRODUCT_CREATED / COLLECTION_UPDATED / PRODUCT_OUT_OF_STOCK / PRODUCT_LOW_STOCK in addition to the original two, so a new product, a collection edit, or a stock-out no longer leaves a stale list until the TTL lapses.
- SECURITY — agent scope semantics are now ALL, not any. A tool declaring two scopes means both; the MCP edge passed on ONE match, so a token holding just system.write could invoke the self-coding tools (code.apply_proposal, scopes=['system.write','selfdev']) WITHOUT the selfdev scope that gates them. Now aligned with the in-process runtime and Tool's own docstring.
- semanticSearch cost guard: the field is public storefront search and each miss computes an embedding, so an unauthenticated caller could drive provider spend at request rate. The expensive path is now budgeted per client and degrades to keyword search — no embed call, no spend, no error.

## v0.57.0 — 2026-08-21

**MCP + GraphQL robustness (arg validation, discovery metering, product-list N+1)**

- MCP tool-argument validation: a dependency-free JSON-Schema-subset check (required/type/enum/min-max/length) now runs before Tool.invoke and returns -32602. Invoke silently drops args the handler doesn't name, so an out-of-range or wrong-typed value used to reach the ORM as a default-valued 'success'.
- MCP discovery metering: initialize/tools/list/resources/list/ping now go through a per-token-or-IP rate limit (240/min) — they previously ran a DB query on every call with no cap (free admin-tool enumeration + DB-amplification).
- Product-list N+1: ProductType.collections/price/priceStartsFrom filtered already-prefetched relations with .filter()/.count(), discarding the prefetch cache and re-querying per product. Now Python-filter over .all() (identical semantics). Guarded by an assertNumQueries-style flat-count test.

## v0.56.0 — 2026-08-21

**Cart-mutation IDOR fix + GraphQL query hardening**

- SECURITY (cart IDOR): every cart mutation looked a cart/item up by caller-supplied id and mutated it with NO ownership check — any anonymous caller could empty, re-price, strip the gift card off, or check out any cart whose id they named. One ownership seam (orders/graphql/_ownership.py) now gates all eight mutations, the cart query, and shipping's shippingRates: a non-owning session gets the same NOT_FOUND as a missing cart (no enumeration oracle) and the cart is left untouched; read:carts tokens remain the agent escape hatch.
- addToCart now IGNORES the caller-supplied session_key (it let anyone add to — and read back — another visitor's cart); the session is derived from the request cookie, minting one when absent so anonymous carts get a real owner. CartType.sessionKey returns '' (was the session-hijack primitive). Both fields kept for API stability, deprecated.
- orders(order_by:) whitelists the sort key (a raw string reached .order_by() → FieldError 500 / relation-span leak); journalEntries(limit:) capped at 100 (was uncapped).

## v0.55.0 — 2026-08-21

**MCP + GraphQL authorization hardening**

- Agent-tool ownership: deleted duplicate agent_core tools that let plugin load order decide the winner — inventory.adjust_stock resolved to an UNGATED twin, so the approval gate silently never fired on stock writes. register_tool is now first-owner-wins and refuses cross-plugin duplicates. Orders owns analytics.summary/top_products; the analytics rollup pair renamed to analytics.traffic_summary/top_viewed_products. inventory.set_stock gained approval parity.
- MCP scopes fail closed: the token dashboard no longer wipes other tokens' scopes/approvals on save (a create/revoke used to silently promote every token to wildcard); a malformed scope value denies instead of reading as wildcard; bearer resolution stashes deny-first. 22 tool scopes missing from the vocabulary (incl. system.write → plugins.enable/disable) are added so tokens can actually be scoped. The merchant kill switch now reaches the MCP write path.
- GraphQL authorization: a Bearer token resolved to a shared is_staff service user, so any valid token passed EVERY scope (admin:seo, read:orders, …); has_scope now authorizes a token against its own scope set. Fixed vendor-financials IDOR on myVendorOrders/myVendorPayouts and a metricSeries filter that leaked all channels.
- Cache + price: the invalidation guard tested dead code (api/cache.py, never wired) instead of the real writer — repointed and deleted the dead file. Variant price and the agent product feed now pass through the price seam like the PDP + checkout (displayed=charged).
- Repo is public; pre-existing bandit B310 false-positives in the update system marked (https already enforced).

## v0.54.1 — 2026-08-21

**SEO title patterns now actually apply on live product pages**

- Fix: the SeoTemplate token reader read model fields unguarded; on the PDP (loaded with .only()) a deferred djmoney column raises KeyError through getattr's default, and the fail-soft wrapper turned that into 'pattern silently absent' on every live product page — the v0.46/v0.49 deferred-field landmine, third bite.
- Token reads now skip deferred columns outright and guard each read; a broken column costs one empty token, never the render. Regression test loads the product with .only() the way the live view does.
- The apply_templates fail-soft now logs (debug) instead of swallowing silently.

## v0.54.0 — 2026-08-20

**SEO templates: one pattern titles every page of a kind**

- New Dashboard -> SEO -> Templates: write one pattern - {name} - buy online | {site_name} - and it titles every product (or category page, journal post, CMS page) at render time. Nothing is written onto rows, so editing the pattern re-titles everything it covers on the next page load, and deleting it puts the old titles straight back. That render-time design also made a 'bulk apply' step unnecessary.
- Precedence keeps the v0.47 lesson honest: a title the merchant typed always beats a fill-empty-fields pattern - and a pattern beats the autofill guess the platform mints for every product, which is exactly the class of value the lesson says must lose to a human decision. 'Override everything' mode is the deliberate inversion, for re-branding titles typed before the pattern existed.
- Grammar, kept small: {tokens} from the page's fields and metafields plus {site_name}/{sep}; alternatives {author|"Anonymous"}; filters truncate:N/title/lower/upper; and bracket blocks [ by {author}] that vanish whole when nothing inside resolves, so separators never dangle. A pattern in which no token resolves declines entirely rather than publishing boilerplate. Patterns can be scoped to one category by slug; scoped beats global.
- The engine resolves the PDP's GraphQL dict as well as ORM objects (the surface that matters most), fires SEO_TEMPLATE_TOKENS so apps can contribute their own vocabulary (the event finally has its producer), and compiles to a cache invalidated on save - including the dashboard's own edit path, which uses update() and therefore drops the cache by hand.

## v0.53.0 — 2026-08-20

**Full-screen feedback capture with console log; plugin routes resolve before discovery**

- Feedback reports now tell the whole story: the screen-capture picker preselects the entire screen instead of the current tab (you can still choose a window or tab), and each ticket carries the last 50 console lines alongside the JS errors, server errors, page, browser and version. The console buffer lives in core's error-capture script, which runs in the page head - so a ticket includes chatter from before the feedback modal ever loaded.
- Plugin URL mounts now resolve most-specific-prefix first, making the dashboard's app-discovery router the fallback it was meant to be. Before this, anything a plugin mounted one segment deep under dashboard/apps/<name>/ was silently swallowed by the discovery route - bookvault's Connect and Disconnect buttons have been dead since they shipped, with every test green. They work again. One intended flip: a plugin's own settings/ route now beats the legacy plugin-settings redirect that shadowed it.
- Also: the README says plainly that the repository is private and how to ask for access, so its opening git clone no longer fails silently for readers; and the bookvault contribution tests no longer assert exclusive ownership of the shared product-list-columns accumulator (they broke the day seo's score column shipped and CI's billing outage hid it).

## v0.52.4 — 2026-08-20

**Refactor pass over v0.51-v0.52.3: one owner per mechanism**

- Four-angle review (reuse / simplification / efficiency / altitude) of everything shipped since v0.51.0, applied: 17 mechanisms consolidated.
- One owner of recent client errors: core's error-capture.js now retains its shipped payloads in window.morphClientErrors (same dedup, same cap), and the feedback modal reads that instead of running a second listener pipeline - tickets now also include errors fired before the modal's own script loaded, and their entries match what /api/errors/client/ ingested.
- Feedback queue uses the shared dashboard machinery it sat next to: paginate_and_sort (page links keep an active ?status= filter, the per-page selector works, the footer hides on single pages), the index_tabs strip with per-status counts, dashboard_trail (restores the root crumb and fixes a detail-page crumb that pointed at a URL that does not exist), Morph.csrf, core_version, and {% url %} instead of a hardcoded path.
- Dashboard sticky bars are one .dash-sticky-bar class instead of three inline copies, and the pinned header now consumes --dash-topbar-h - the token and the bar height can no longer drift apart.
- Theme geometry moved to the theme: dot_books declares its measured 158px PDP chrome on its own :root; product_gallery only reads the variable. The old escape hatch was unusable - the plugin's element-scoped declaration would have beaten any theme override. Also: .sr-only is a theme-base utility now, hero thumbnails stop requesting an image width the pipeline never serves, and a handful of dead CSS/guards from the hero rewrite are gone.

## v0.52.3 — 2026-08-20

**Sticky offset only where the scrollport is the window**

- Fixes a regression from v0.52.2: dashboard table rows were invisible. Table headers live inside .card.overflow-hidden, which :has(table.morph-table) gives overflow-x:auto - that makes the CARD the sticky scrollport, not the window, so offsetting them by the topbar height pushed each header 48px down inside its own card and straight over the first row (measured: card top 219, row top 258, header top 267). The Feedback queue showed 'Showing 1-1 of 1' with no visible row.
- The rule: only sticky elements whose scrollport is the window take the topbar offset. Table headers and the variant modal's media column are back to top:0; the page-level filter bars on products, orders and customers keep var(--dash-topbar-h), verified by walking each element's ancestors to find its real scrollport.

## v0.52.2 — 2026-08-20

**Dashboard top bar stays put; sticky elements work again**

- The dashboard top bar no longer scrolls away. <body> is min-h-screen flex, so nothing bounds <main>'s height and the window is the real scroller - the sidebar is fixed and stayed put while the header had no positioning at all and scrolled off, taking search, notifications and the account menu with it.
- Every position:sticky element inside the dashboard content was silently dead. <main> carried overflow-y-auto but never actually scrolled (measured scrollHeight == clientHeight), which made it the scrollport for its sticky descendants - a scrollport that never moves. Table headers and the products/orders/customers/product-form filter bars therefore stuck to nothing. Removing that one class makes all five work.
- Sticky offsets now key off a shared --dash-topbar-h token instead of each hardcoding top:0, so they park under the pinned bar rather than sliding beneath it.

## v0.52.1 — 2026-08-20

**Product gallery: reserve the real chrome above it**

- Follow-up to v0.52.0: the gallery cap reserved only the sticky topbar (65px), but the gallery actually starts 158px down the page (topbar + section padding + breadcrumb), so it still overflowed by 77px and the thumbnail strip stayed clipped. Reserving the measured offset fits it: 412x726, thumbnails visible, 16px clear at 1440x900.

## v0.52.0 — 2026-08-20

**Feedback tickets, and the product gallery fits the screen**

- New Feedback app: a 'Send feedback' entry in the dashboard account menu opens a modal that takes your message, offers to capture the screen, and attaches the JavaScript errors the page already logged. Each report becomes a ticket under Settings -> Feedback with the page, viewport, browser, version and request id alongside it.
- Screen capture uses the browser's native getDisplayMedia, so it adds no dependencies. It is best-effort by design and the ticket records WHY an image is missing (declined / unsupported / too large / failed) - a report that quietly lost its screenshot would otherwise look identical to one where sharing was refused.
- Two new shell contribution points: DASHBOARD_USER_MENU (account-dropdown entries) and DASHBOARD_BODY_END (templates at the end of the dashboard body - the shell's equivalent of the storefront's global_below_body slot). Both are hook-gated, so a contributed entry or modal disappears when its app is disabled.
- Product page: the gallery no longer runs off the bottom of the screen. The slide is aspect-ratio 2/3, so its height came entirely from the column width and nothing bounded it against the viewport - at 1440x900 the cover rendered 763px tall and the thumbnail strip fell below the fold. The width is now capped so the cover plus its thumbnails fit one screen (871px -> 819px at that size).

## v0.51.0 — 2026-08-20

**Homepage hero rebuilt as the bookshop window**

- The homepage hero is rebuilt: one book stands face-out and still, and the other editor's picks stand beside it on a hairline shelf as real covers instead of four anonymous dots — every featured book is now visible on landing and one click away.
- Removed the per-letter decode scramble. It rendered the hero's headline AND the book title as coloured gibberish for about a second on load and again on every 5.6s auto-advance, so the shop's front page was illegible a meaningful share of the time.
- Removed the auto-advance timer and the second competing display headline. Motion is now one crossfade plus a short staggered rise; the slider only moves when a shopper asks it to.
- The hero no longer fills the viewport: 835px to 733px at a 900px viewport, so 102px of the shelf below is visible on landing instead of nothing.
- Deleted the machinery the scramble needed to look stable: the JS title fitter, the reserved tallest-title box, contain:layout, the top-anchored grid and the :has() sale-row collapse. The copy is a constant-height stage with centred panels, so the shelf never moves between books and no JS measures anything. Hero section 774 lines to 403; its script 250 lines to 45.
- The homepage now has an h1. It had none at all — the marketing sentence that was removed had been the page's top heading.
- Hero covers are wired into the theme's shared spine/edge-light and missing-cover title-page treatments rather than carrying their own copies.

## v0.50.0 — 2026-08-19

**You decide which URLs of your shop belong in search**

- Page numbers that do not exist now say so. /products/?page=999 answered with your first page of products while telling Google it WAS page 999 — so every number anyone appended became another copy of your shop, competing with itself and spending the crawl budget meant for your products. Out-of-range page numbers now return 'not found', and ?page=1 sends visitors to the clean address instead of serving a second copy of page one.
- Every page of a listing used to carry the same title. Page 2 onwards now has its own, so a search result can tell them apart — and so can a shopper reading the tab.
- New: Index rules, under SEO. One rule per link parameter — sorting, filters, campaign tags — saying whether it makes a real page, a page to keep out of search, a landing page for the values you choose, or an address crawlers should not visit at all. Paste any URL to see exactly what your store publishes for it and which rule decided.
- Filter pages no longer send search engines two contradictory instructions. A page you kept out of search also named your category page as its 'real' address, and the documented consequence is that the exclusion can carry across and take the category with it. A page you hold back is now its own address, and nothing else's.
- robots.txt is assembled from the apps that own each address. Your cart, checkout and sign-in pages are kept out of search by the storefront itself rather than by a list hardcoded in the SEO app, so an app you install can protect its own private pages without anyone editing another one.

## v0.49.1 — 2026-08-19

**Books sold in several editions keep their group markup**

- Fixes a v0.49.0 slip. A book listed in more than one edition carried its variant markup but described itself as a single product, because removing the duplicate book claim from the page erased the group type along with it. Google ignores variant properties on a plain product, so the editions were published and then discarded.

## v0.49.0 — 2026-08-19

**Products with variants are described as one item**

- A product sold in several versions — print and ebook, hardcover and paperback, several sizes — is now described to Google as one item with choices, each carrying its own price and its own real stock, instead of a single entry that mentioned none of them. This has been written and switched off since v0.30: the code was reachable only from a path your product pages never take.
- Products on sale now show their previous price, so search results can display the saving. It appears only when the compare-at price is genuinely higher than what you charge — a leftover compare-at price equal to the current one is not a sale and is not advertised as one.
- Fixed: a product page could lose its entire product markup. Reading a price field that the page had not loaded raised an error the markup builder swallowed, leaving the page valid but with nothing in it describing the product. Money fields are read defensively now, and there is a test for it.

## v0.48.1 — 2026-08-19

**Availability: untracked stock is not zero stock**

- Fixes a regression in v0.48.0. A shop that does not track inventory has no stock records at all, and the new availability check read that emptiness as 'none left' — so every product page declared the item out of stock while its add-to-cart button worked normally. A product is only out of stock when its stock is actually counted and has run out; products with inventory tracking switched off, and variants nobody counts, are purchasable as before.

## v0.48.0 — 2026-08-19

**Product markup states only what is true**

- Every product page was advertising free shipping. The shipping and return policy in your product markup was assembled by the SEO app from settings that no screen ever wrote — so every store published the same invented policy, and because the free-shipping threshold defaulted to a value that read as 'yes', every product claimed free delivery whatever your shipping rates said. Both now come from the apps that hold the data, and are simply left out when you have not configured them.
- Out-of-stock products were telling Google they were in stock. The stock check ran on a code path the product page never took, so the markup said 'in stock' for the whole catalogue. Availability now comes from your real inventory — including backorders — and matches what your channel feeds send.
- Star ratings counted reviews the page does not show. The rating aggregate included unapproved reviews while the review snippets filtered them out, so a product could advertise a rating built partly from reviews nobody can read.
- Product pages carry their full markup again. The page renders through GraphQL, and the markup builder skipped everything only the database can supply — so ISBN/GTIN identifiers, the image gallery, ratings, reviews and the book details were missing from every product page, and the SKU was published empty.
- The product form now shows your real domain and edits the URL in place: one line reading https://your-store.com/products/your-slug, click the slug to change it. The separate slug box and the duplicated URL beneath it are gone.
- 'Include in the sitemap' works. The per-page control shipped last release without being connected to anything; the sitemap now honours it, and pages you have set to noindex are kept out automatically rather than being submitted for crawling and then discarded.

## v0.47.0 — 2026-08-19

**Per-entity SEO has one owner and one editor; redirects that actually hold**

- One SEO editor everywhere. Products, categories, collections and journal pages now share the same panel — live Google and social previews, character counters, canonical, indexing, snippet controls — contributed into each form by the SEO app, so it disappears cleanly when the app is off. The product form's separate 13-field SEO block is retired.
- What you type is what ships. A meta title typed into the product form used to be saved and then ignored: the platform autofills an SEO record from the product's name, and that outranked the field you filled in. A value a human typed now wins over one the platform guessed.
- Product pages finally say they are products. Every product page declared og:type=website, so Facebook, LinkedIn and Pinterest rendered share cards for a generic page instead of an item with a price. Run 'manage.py seo_backfill_meta' to correct existing records.
- Redirects grew up: prefix rules that move a whole branch, pattern rules, 410 Gone for pages removed for good, CSV import and export, automatic chain collapsing, and a cached resolver. Renaming a product now keeps its old URL alive with a 301 automatically, so a rename stops costing you the page.
- Three redirect bugs fixed: a rule could point off-site (an open redirect), a rule stored as /old/ never fired for visitors browsing in another language, and the query string was dropped on the way through — breaking campaign attribution for every link ever shared.
- Cloudflare was purging URLs this platform does not serve, so product and category pages had effectively never been dropped from the edge. Meta edits, redirects and sitemap regenerations now request a purge too.
- The SEO dashboard checks permissions. Every page needs 'seo.read' and every change needs 'seo.write' (enforcement stays off until you turn it on). The 404 monitor no longer writes to the database when you merely look at it, and Redirects finally has a sidebar entry.
- The 'auto-noindex thin product pages' setting works again — it had had no effect since v0.46 — and each page can now set its own snippet and image-preview limits, which is what governs how much of it AI Overviews may reproduce.

## v0.46.0 — 2026-08-18

**SEO 3.0 phase 1 — the storefront head is a core contract**

- The <head> is now built by core and filled in by the SEO app, not by the theme: a theme calls {% storefront_head %} once and gets title, description, canonical, robots, Open Graph, Twitter, hreflang (language and market), pagination links, verification metas, discovery links and one JSON-LD @graph — on any page, in any theme (ADR 0036).
- Fixes found by diffing the old output against the new: /search/ rendered with NO <title> at all; the product page emitted og:type twice; WebSite and CollectionPage JSON-LD were emitted twice on most pages; category, collection and journal titles carried the shop name twice; the sitelinks SearchAction and Book ReadAction Google retired were still being emitted.
- The shop name is out of the templates and views (20 hardcoded suffixes removed) — it comes from settings, so two merchants can run the same theme. The bundled fallback storefront, which previously emitted a hardcoded title and no SEO at all, now gets the same head as a designed theme.
- robots.txt, sitemaps, llms.txt, agents.md, the feeds and /.well-known/security.txt are no longer language-prefixed (a multi-language store was publishing a second copy of every discovery file per language), and the IndexNow key route no longer shadows every other root-level .txt URL.
- Apps now contribute SEO instead of being imported by it: new STOREFRONT_HEAD, SEO_RESOLVE_PAGE, SEO_JSONLD_GRAPH, SEO_ENTITY_ADAPTERS, SEO_SITEMAP_SOURCES, SEO_ROBOTS_RULES, SEO_TEMPLATE_TOKENS and SEO_STRUCTURED_DATA_FOR_OBJECT events; catalog -> seo and seo -> catalog leave the boundary baseline (120 pairs).
- Guarded by a recorded head profile of 15 page types (seo/tests/test_head_parity.py) and a theme head-contract test (themes/test_head_contract.py), both mutation-tested; legacy {% seo_* %} tags still work and go silent on a migrated page — see docs/MIGRATING.md.

## v0.45.0 — 2026-08-16

**Paid memberships collect a card; every shell surface now vanishes with its plugin**

- feat(subscriptions): P4a part 2 — a paid **Stripe** plan is sold online at last. `/membership/subscribe/<plan>/` mounts a Stripe Payment Element on a SetupIntent (`usage=off_session`, the same flow the account 'saved cards' page runs live); Stripe returns to `…/confirm/`, which **verifies the caller-supplied SetupIntent** against Stripe (`succeeded` and *this* customer's vault — `StripeSubscriptionAdapter.payment_method_from_setup_intent`), creates the subscription, calls `start_subscription`, and **deletes the row if Stripe refuses** so a failed attempt never greets the shopper as a member. `invoice.paid`/`payment_failed` reconcile from there (existing subscribers, now with a producer). Free plans unchanged; a paid plan on any other provider is still refused honestly. 27 tests, four guards mutation-tested. **Not yet exercised against Stripe test mode** (no test keys here) — before enabling a paid plan for real, run one signup with a test card and confirm the webhook lands. No paid Stripe plan exists on dotbooks.store, so nothing changes there until one is created.
- fix(disable-safety): P6 interim — every remaining shell→optional-plugin read is gated on `app_registry.is_active()` (ADR 0013), so the surface disappears when the merchant toggles the plugin off instead of surviving behind a `try/except` that only ever guarded absence: storefront `catalog/content/home/vendor` (book_product ×9, metafields ×6, cms ×5, product_videos, crm, consent, marketplace) and dashboard `views_split/*` + `forms/*` (cloudflare ×7, cms ×8, marketing ×5, seo ×4, product_videos ×4, ai_assistant ×3, metafields ×3, draft_orders ×2, ai_content, analytics). Views that exist only for a plugin — coupons, theme builder, video CRUD, `orders/new`, email-template edit — return 404 while it is off. Two unguarded imports that would have 500'd if the plugin were uninstalled (`content.py` crm, `theme_builder.py` cms) are gated too. New `storefront/tests/test_disable_safety.py` + `admin_dashboard/tests/test_disable_safety.py` toggle each plugin, GET every shell page, and assert three surfaces per shell actually vanish; gates mutation-tested.
- fix(admin_dashboard): the email-template editor (`/dashboard/settings/email-templates/<key>/`) had 500'd since 2026-06-13 — its placeholder help wrote literal `{{ "{{ order.order_number }}" }}`, which the template lexer cuts at the first `}}` (TemplateSyntaxError). Now `{% verbatim %}`; the page is asserted 200.
- docs: CLAUDE.md — the interim disable-safety rule and a literal-braces landmine; boundary-debt plan marked interim; open-core plan P4a part 2 status + Stripe test-mode caveat.

## v0.44.0 — 2026-08-16

**Per-app / per-theme update channel; runtime toggles reach the live URL resolver**

- feat(updates): apps and themes installed on their own now update one at a time from the signed manifest (`core/component_updates.py`). Chain, fail-closed at every link: signed `sha256` required → artifact streamed + hashed over HTTPS with a size cap → every tar member inspected (no absolute paths, `..`, links, devices; exactly one top-level dir) → `tarfile` data filter → `app.py`/`theme.py` marker → app `migrations/__init__.py` present → rename swap → fresh-interpreter boot probe → migrate → check → rename-back on any failure; `restart_required` reported. Refuses anything that ships with core (`MORPHEUS_DEFAULT_APPS` / git-tracked) and `core/safety.py` protected paths; `min_core` gate; same `MORPHEUS_SELF_UPDATE_ENABLED` opt-in and dry-run default.
- feat(updates): `morph_check_updates` lists app/theme updates; `morph_apply_update --app NAME | --theme NAME`; `morph_sign_manifest --components FILE` signs `apps`/`themes` entries (validated: version, https artifact, 64-hex sha256). Dashboard Updates page: 'App & theme updates' card populated by the daily check / Check button, one-click apply. `SignedManifestSource.components()`; the GitHub source deliberately publishes none (transport-authenticated only). Every guard mutation-tested; verified end-to-end with a real fresh-interpreter boot probe.
- fix(plugins): runtime enable/disable never reached the live URL resolver — `_refresh_urlconf` rebuilt `plugins.urls`, which nothing has included since the ADR 0022 split into `plugins.chrome_urls` + `plugins.storefront_urls`; and `activate()` refreshed only on first wiring, *before* `_active.add`, so an enable never mounted URLs and a re-enable never remounted them. A disabled app's endpoints kept serving until restart; an enabled one 404'd. Now rebuilds the included modules in place after the active set changes, on every toggle. Guarded by `LiveResolverDisableTests` (asserts on the live resolver, not `get_urlpatterns()`).
- fix(seo,theme): dot_books' `<head>` hard-reversed `seo:journal_rss`/`journal_atom` — with seo disabled and the process restarted, that NoReverseMatch 500'd every storefront page. Feed autodiscovery is now a seo-owned `global_head` block that vanishes with the plugin. New `storefront/tests/test_disable_safety.py` toggles each optional plugin and asserts the storefront still answers.
- fix(versioning): `theme_versions()` called `theme_registry.active` — a property — so it raised inside its fail-soft guard and returned `[]` on every deployment: the Updates page said 'No themes discovered' and `morph_versions --json` (the stable contract) never listed a theme. The old test excused the empty list; it now asserts `dot_books` is present and exactly one theme is active. Theme discovery also skips dot-dirs so a mid-swap crash cannot register a phantom duplicate.
- rbac: `updates_apply` and `updates_apply_component` gated on `system.write`.
- docs: UPDATING.md rewritten to state precisely what is built and what is not (hosting still open); CLAUDE.md +2 landmines (URL-refresh-on-the-wrong-module, verify-the-bytes-not-just-the-manifest); PLUGIN_DEVELOPMENT 'shipping updates to installed copies'; roadmap reconciliation updated.

## v0.43.3 — 2026-08-12

**Signed release manifests (Ed25519)**

- core/signing.py adds Ed25519 signing and verification over a canonical JSON form, SignedManifestSource fetches and verifies a manifest before trusting a word of it, and manage.py morph_sign_manifest generates keys and signs releases on the publisher side. A signed manifest takes precedence over the GitHub source, because it proves the publisher produced the bytes — HTTPS only proves you reached a server.
- Verification fails CLOSED, deliberately the opposite of the authorization seam. An unsigned manifest, a bad signature, a wrong key, a missing public key or a non-HTTPS URL all cause the source to be ignored entirely. Running unverified code is worse than not updating; locking a merchant out of their dashboard is worse than a missed permission check. The two postures are opposite on purpose.
- cryptography is now a direct requirement rather than a pyjwt[crypto] transitive, since core imports it. The same keypair will serve the commercial edition's licence checks.
- Not built, and labelled as such in docs/UPDATING.md: hosting the manifest, verifying an artifact during apply, and per-app/theme channels. The apps and themes keys are emitted empty and clients read core only, so filling them later is backwards-compatible.

## v0.43.2 — 2026-08-12

**Update checks work without git; TLS verified against certifi**

- A deployment built as a container image has no .git, so the updater could not even ask whether an update existed — it reported 'unavailable' and stopped. core/update_sources.py adds a pluggable UpdateSource with a GitHub Releases implementation, and platform_update_status() falls back to it. Configure with MORPHEUS_UPDATE_REPO (owner/repo) and, while the repository is private, MORPHEUS_UPDATE_TOKEN. Check only — applying is unchanged and still gated by MORPHEUS_SELF_UPDATE_ENABLED.
- A private repository answers 404 to an anonymous client, which is indistinguishable from 'no releases yet'. That is reported as unknown with a reason, never as 'up to date' — telling a merchant they are current when we cannot see the releases is the worst thing an updater can do.
- TLS is verified against certifi's bundle when present. urllib uses the interpreter's default trust store, which is empty on a python.org macOS build, so every request failed with CERTIFICATE_VERIFY_FAILED and the source merely looked unreachable. Found by contract-testing against the live GitHub API; every mocked test had passed. Verification is never disabled.

## v0.43.1 — 2026-08-12

**Every test passes; a production cache bug fixed**

- The GraphQL response cache was never actually invalidated. api/cache.py keys entries graphql:query:<hash>, the invalidator deleted gql:*product*, and nothing has ever written that prefix — so a product edit invalidated zero keys and the API kept serving the old price and title until the TTL lapsed. Production only: dev and tests use LocMem, which has no delete_pattern and falls through to clearing everything, so development always looked correct.
- Fixed the six long-standing test failures. Four came from one test registering a real agent tool under a fake owner and then dropping that owner, which deleted the real catalog tool from the process-global registry for every later test. One posted a page slug that gdpr.0002 already seeds during migrate, so it asserted on collision handling while claiming to test creation. One asserted product ordering with body.index('One'), which matched the theme's own marketing copy 26,000 characters before the product grid — the ordering had always been correct.
- The full suite now runs clean: 2,621 tests, zero failures.

## v0.43.0 — 2026-08-11

**RBAC enforcement, phase 1 — capabilities are finally checked**

- Roles and capabilities have shipped since v0.x but nothing ever called has_capability(): all 83 dashboard views were gated on is_staff alone, so a support agent or content editor held the same power as the owner. Roles were labels with no effect.
- Adds the authorization seam core/authz.py. Core asks (AUTHZ_CAPABILITY_CHECK), the rbac app answers from role bindings — a direct dashboard->rbac import would be the plugin-to-plugin coupling the boundary ratchet blocks. Same inversion as the pricing seam.
- Enforcement is OPT-IN and defaults to log-only: every check runs and records what it WOULD have denied, then allows it. Settings -> Other apps -> Roles & permissions switches between off / log / enforce. Installing this changes nobody's access.
- The seam fails OPEN on absence: if rbac is missing or cannot answer, the check falls back to the historical is_staff behaviour. An authorization layer that failed closed when its own answerer is missing would lock every merchant out of their dashboard.
- Gated in this phase: order refunds and state changes, product/variant/image/video writes and deletes, customer/address/collection deletes (21 views). Read-only views and remaining settings surfaces still behave exactly as before.
- Superusers always pass, so you cannot lock yourself out. Staff with no role hold nothing — assign roles before switching to enforce.

## v0.42.0 — 2026-08-11

**Apps, not plugins: one vocabulary, one surface, one protected-app gate**

- BREAKING for out-of-tree app authors: the manifest file is now app.py (was plugin.py), the SDK door is morpheus.app (was morpheus.plugin), the registry singleton is app_registry (was plugin_registry), and the settings lists are MORPHEUS_DEFAULT_APPS / MORPHEUS_EXTRA_APPS. The MORPHEUS_EXTRA_PLUGINS env var is still read as a fallback, so existing deployments keep their extra apps.
- The merchant-facing word is Apps everywhere — page titles, subtitles, the settings category, empty states. plugins/installed/ and the MorpheusPlugin base class deliberately keep their names; moving the directory would rewrite ~2,000 imports and both CI boundary baselines.
- Fixed: a fresh Postgres install could not finish migrate. Reading plugin config swallowed a DatabaseError, which on Postgres leaves the whole transaction aborted, so Django's own write to django_migrations failed and the deploy stopped partway with 51 apps unmigrated. sqlite never reproduced it.
- Fixed: the AI could disable apps the merchant dashboard refuses. PROTECTED_PLUGINS existed twice with different contents — Linda's disable tools allowed catalog, orders, payments and morpheus_brain while the dashboard blocked them. One gate now; an app manifest can add protection but never remove it.
- Version & updates no longer repeats the whole app list as a second table; Installed and Browse are now two tabs on one Apps surface.

## v0.41.1 — 2026-08-11

**Five plugins' database tables were never created**

- brand_kit, lookbook, media_3d, rails and smart_shipping each shipped a migrations/ folder with no __init__.py, so Django never recognised it as a package and reported "no migrations" — their tables were never created on any real deployment. Local tests passed throughout because Django creates tables directly for apps it thinks have no migrations, so the gap only ever existed in production.
- Consequence: the design-token set a merchant configures had nowhere to be stored, and the new look page returned a server error instead of "not found". Adding the missing package markers makes all five sets of tables get created on the next deploy.
- The five initial migrations were regenerated rather than patched: since Django had never seen them, no installation had ever applied them, so a clean regeneration avoids a risky primary-key alteration on tables that do not exist. Verified against real PostgreSQL — all ten tables create cleanly.

## v0.41.0 — 2026-08-10

**Backend settings now reach the storefront; dead customer links fixed (P-wiring)**

- SECURITY-ADJACENT: maintenance mode did nothing. The Storefront settings panel has offered a maintenance switch with no consumer at all — a merchant could flip it and the shop stayed wide open. It now returns 503 with the merchant's message, while staff keep browsing and the dashboard, APIs, payment webhooks and health probes are never gated.
- Brand-kit design tokens never reached the browser. The token block shipped reading values nothing supplied, so every palette and typeface a merchant configured rendered as a hardcoded default on every page. A contributed context processor now feeds the active token set — and it vanishes cleanly when the plugin is disabled.
- Store identity is read from the row the merchant edits, not from environment variables: store name, logo and favicon now show on the storefront instead of being silently ignored. An unconfigured install is unchanged.
- Shelf prices could disagree with the product page. Dynamic and rule-based pricing was applied on the product page and at checkout but not on listing cards or the home page, so an active pricing rule quoted one price on the shelf and another at the till. All three now go through the same seam.
- Every customer who rated an order saw "link expired": the NPS thank-you route was shadowed by the token route, so the post-survey redirect resolved back into the survey view and failed signature verification.
- Fixed dead customer-facing links: the lookbook "See the full look" link 404'd because the page it advertised was never routed (now built), two collection links used a plural path that does not exist, and the theme's newsletter section posted to a non-existent URL.
- Newsletter signups become CRM leads again. The capture lived in a storefront view that a plugin route shadowed, so it never ran; it now travels on the event bus, where it works regardless of routing and stops cleanly when CRM is disabled.

## v0.40.0 — 2026-08-10

**Membership entitlement requires proof of payment (P4a part 1)**

- SECURITY/REVENUE: any logged-in customer could POST /membership/subscribe/ and become a member of a PAID plan without paying — the view created the subscription in an active state and never touched payment — then take that plan's member discount off every order, forever. Reported by the completeness audit; the endpoint was live.
- Entitlement no longer trusts the subscription's state string. A member perk now requires evidence the plan was actually paid for: the plan is free, a payment-provider subscription exists, or a paid invoice is on file. This also de-entitles any row already created the old way, with no data migration, and means the next code path that writes 'active' cannot silently reopen the hole.
- The signup view now refuses a paid plan outright instead of minting a membership that entitles nobody. Free plans still activate immediately. Online sign-up for paid plans returns with the Stripe billing flow.

## v0.39.0 — 2026-08-10

**Stranded stock reservations released (P3)**

- An order that was created but never paid held its stock reservation forever. A failed card only marks the payment transaction FAILED and an abandoned redirect leaves the order pending, so ORDER_CANCELLED — which is what releases the reservation — never fired. Available stock shrank with every abandoned checkout until a merchant looked oversold on stock they still had. orders/tasks.py was an empty file.
- A beat task now cancels unpaid pending orders past an expiry window, which fires ORDER_CANCELLED and lets the existing subscribers release the reservation and restore any gift-card or loyalty tender. The window is a merchant setting (Orders settings, default 60 minutes); 0 disables it.
- A paid-in-the-meantime order is re-checked under a row lock before cancelling, because the gap between selecting and cancelling is exactly where a late payment webhook lands.
- Web checkout now releases its Redis cart-hold once the database reservation takes over. Only the agent checkout path did this, so every completed web order double-held its stock until the hold's TTL lapsed.

## v0.38.0 — 2026-08-10

**Dead hooks wired: pricing seam, workflow triggers, payment.captured (P2)**

- PRODUCT_CALCULATE_PRICE now actually fires. It had two subscribers (AI dynamic pricing, merchant pricing Functions) and zero callers, so every pricing rule a merchant configured was silently inert. Fired on both the displayed price and the charged price through one guarded core helper, so the two cannot drift — a shopper can never be quoted one price and billed another.
- A broken, hostile, or careless pricing rule cannot break a product page or a cart-add: a non-Money return, a negative price, or a currency swap is logged and ignored, and the original price stands.
- Two workflow triggers pointed at events that do not exist (customer.created, agent.run_failed), so any workflow built on them was bound to a listener nothing ever fired. Renamed to customer.registered / agent.run.failed with a data migration that repoints existing workflows, and inventory.overstock_detected is now selectable.
- payment.captured is fired at capture by both Stripe and PayPal. It had subscribers — the merchant webhook fan-out and analytics — but no producer, so a merchant who configured a payment.captured webhook never received one.
- Removed the orders subscriber for payment.captured: the gateways already confirm the order directly, so it would have re-run a pending-only transition and raised on every already-confirmed order the moment the event started firing.

## v0.37.0 — 2026-08-10

**Storefront slot-render repair (P1)**

- Four contributed storefront slots had no render point anywhere, so eleven plugins' surfaces were invisible to customers: brand_kit's design tokens and motion's animation CSS never reached <head>; six plugins' checkout surfaces, media_3d's 3D/AR viewer, ugc_reviews' photo strip, and the referrals/returns_portal account panels all silently dropped.
- global_head now renders last in <head> (so tokens override theme defaults), checkout_extra renders in both the multi-step and one-page checkout, pdp_below_gallery renders with the product gallery, and account_summary_extra renders below the account tiles.
- Autopilot no longer provisions blocks into a slot the theme does not render: it defaulted to home_above_grid, which dot_books deliberately dropped, so every new store got an invisible merchandising block.
- New slot-render parity test reads the runtime registry (a source grep misses dynamics, which registers slots in a loop) and fails the build if any contributed slot has nowhere to render. Intentional exceptions are allow-listed with a stated reason and checked for staleness.

## v0.36.0 — 2026-08-10

**Agent-safety + money-correctness (P0)**

- Linda now runs the same enforcement stack as the Worker: scope, token budget, deadline, and a fail-closed approval gate. Her dangerous tools previously trusted an LLM-supplied confirmed=True argument, so content she merely read could induce a write; consent is now kernel-verified against the human's own reply, single-use and bound to the exact tool+arguments.
- Linda holds an explicit scope profile — a plugin-contributed tool demanding a scope she does not hold is refused instead of silently callable.
- Refused write attempts are audited, so a blocked injection leaves a trace outside the chat transcript.
- Gift-card and loyalty-point tender is re-credited on refunds and returns, prorated to the refund and idempotent per refund. Previously only a full order cancel restored it, so shoppers forfeited the tender on every partial refund.
- Stock reservation fails closed: a DatabaseError during reserve now aborts the order instead of being swallowed, which had let checkout proceed believing stock was held (silent oversell).
- The production model is priced, so the merchant's daily USD spend cap actually trips — it previously estimated $0.00 and could never fire.

## v0.35.1 — 2026-08-09

**Fix /shop/ 500 — reconcile booking_marketplace prod schema**

- booking_marketplace: 0002_reconcile_prod_schema idempotently adds the schema prod never got when the 0001..0007 chain was squashed into one 0001 (Django skips a same-named migration): the addon + pricingtier tables and 12 columns incl. bookableservice.listing_kind that /shop/ filters on. RunPython + introspection (no IF NOT EXISTS — sqlite-safe); state_operations=[]. Verified on real Postgres incl. a populated simulated-prod divergence + idempotent re-run
- docs: README gains a 'Project memory: torsor-helper' section (how the .torsor knowledge base + MCP server are used in AI-assisted development)
- docs: CLAUDE.md documents the new plugin-boundary ratchet; reconciliation plan at docs/plans/booking-marketplace-schema-reconcile-2026-08.md

## v0.35.0 — 2026-08-09

**MCP hardening + plugin-boundary ratchet + new README**

- agent_mcp: resources/read now runs the same scope + rate-limit + audit gate as tools/call (closes an authz + AI-Act-audit bypass); a write tool can't be mapped as a readable resource
- agent_mcp: trusted-agent X-Verified-Agent-* headers are honored only from a verified Cloudflare origin (shared-secret, fail-closed); /.well-known/agent.json advertises the capability honestly
- agents: register_tool surfaces cross-plugin tool-name collisions (warning + collisions()); agent_core's slug cart tool renamed cart.add_by_slug to stop colliding with the ACP cart.add_item
- orders/catalog: orders.search reports the real match total (not page size); orders.get/products.get cap nested collections; carts reject mixing currencies
- agentic_checkout: in-flight completion 409 now reports status=in_progress
- ci: new plugin-boundary ratchet (scripts/check_plugin_boundary.py) blocks NEW undeclared plugin->plugin imports (122-pair baseline)
- docs: brand-new comprehensive README + kernel-hardening evaluation (docs/plans/kernel-hardening-eval-2026-08.md)

## v0.34.2 — 2026-08-09

**Hotfix: revert booking_marketplace 0002 (503) — restore v0.34.0 migration state**

- booking_marketplace: the generated 0002 collided with prod's pre-existing tables (prod kept the historical 0001-0007 history; codebase had squashed them into 0001). 0002 CreateModel(Enquiry) hit an existing table and crash-looped the web container. Reverted to the v0.34.0 migration state (edited 0001, no 0002), which boots. The real /shop/ schema gap (missing addon/pricingtier tables) will be fixed with a prod-aware delta separately.

## v0.34.1 — 2026-08-09

**Moonshot provider probe + booking_marketplace migration fix**

- ai_assistant: add moonshot (Kimi) probe so its Test/Fetch-models buttons work
- booking_marketplace: split the edited 0001 into a proper 0002 delta (restores prod-applied 0001; adds the 6 new models + fields the /shop/ 500 needed)

## v0.34.0 — 2026-07-29

**Adopt the three-SDK doors across all 108 plugins (morpheus.{plugin,core})**

- Big-bang step of the SDK restructure (ADR 0035): migrated all 108 plugins — 383 files — off 'from morpheus import …' and 'from core.{hooks,agents,audit.services,money,utils.site} import …' onto the SDK doors morpheus.app (Plugin/contributions/views/models/forms) and morpheus.core (events/hooks/MorpheusEvents/tool+ToolResult+ToolError+agent_registry/record_ai_decision/Money/money_str/site_base_url/absolutize).
- Expanded morpheus.core to re-export MorpheusEvents + absolutize so the two dominant core imports (hook_registry 90x, MorpheusEvents 86x) are clean identity-preserving swaps. Deep/rare core internals (core.assistant.*, core.brain, core.agents submodules, core.emails, …) intentionally stay direct — the SDK is the curated common door, not a wrapper for every internal.
- Non-breaking: the re-exports are identity-preserving (morpheus.core.tool IS core.agents.tool). Verified: manage.py check clean (prod-boot over all 383 files); static audit clean (every symbol imported from a morpheus.{plugin,core} door is in its __all__); 951-test behavioral suite green (the single failure — moonshot provider missing a probe — is pre-existing, orthogonal drift already live on v0.33.0).

## v0.33.0 — 2026-07-28

**Three-SDK foundation — morpheus.{plugin,theme,core} (non-breaking)**

- New morpheus.app / morpheus.core / morpheus.theme subpackages — the three project SDKs (torsor ADR 0035): plugin authoring, the core-kernel API (hooks/events, agents tool/ToolResult/registry, audit, money, site utils), and storefront-theme authoring. Additive facades that re-export the real implementations.
- Non-breaking: every existing 'from morpheus import Plugin' / 'from core.hooks import …' keeps working and returns the same objects; the subpackages are the canonical doors going forward, adopted incrementally as we touch each plugin (per ADR 0035).
- The big-bang migration of ~60 plugins + themes onto the new imports is scoped in docs/plans/sdk-restructure-2026-07.md (a prod-boot-critical fan-out, run as its own effort). Verified: Django boots, all three doors import, back-compat identity holds.

## v0.32.0 — 2026-07-23

**Merchant agent guardrails — kill switch, daily run/spend caps, per-action price & refund ceilings**

- New Settings → Agent guardrails panel (agent_core): a global kill switch, a daily agent-run cap, a daily estimated-spend (USD) cap, a max price-change % per action, and a max refund value per action. All OFF by default (caps 0 = unlimited), so an unconfigured store is unchanged.
- Enforced at the real seams — the kill switch aborts a delegated run (re-checked each step, so flipping it halts an in-flight run) and makes Linda decline gracefully; the daily caps refuse a new run before any model call; the price/refund caps refuse the catalog/orders money tools before any write or charge.
- All reads funnel through one core accessor (core/agents/guardrails.py), read cross-process fresh so a celery worker sees a switch flipped from the dashboard — enforcement is plugin→core, never plugin→plugin. The AI-Act evidence report's guardrails section reflects the same live config.
- Honesty note: the USD spend cap is best-effort — it estimates $0 for unpriced/self-hosted models (incl. the current prod model), so the model-independent daily run cap is the hard backstop.

## v0.31.0 — 2026-07-22

**EU AI Act evidence export (agent-decision + approval trail)**

- New Dashboard → Linda → AI Act evidence page (/dashboard/apps/agent_core/compliance/, staff-only) + a scriptable export_ai_act_report management command (--days, --format csv|json). Both render the trail of automated AI decisions (agents.decision audit rows, art. 12/13 provenance) + the human-approval history (AgentApprovalRequest) + a per-tool/per-model summary + the active guardrail config, with a date window.
- One shared builder (agent_core/compliance.py:build_ai_act_report) backs the page + the command so they never drift. Read-only over the existing audit/agent tables — no new storage, no migration. Lives in agent_core (a PROTECTED plugin, so the compliance surface can't be disabled); the data is all core/agent-owned (audit-overlap: gdpr is customer-rights, not agent-audit).
- Scope note: this is Phase 4's compliance-export half. The guardrail ENFORCEMENT knobs (spend cap, price-change %, refund cap, kill switch) touch the safety-critical core agent loop and ship as their own focused change; the export already surfaces a guardrails section that fills in when they land.

## v0.30.0 — 2026-07-22

**Real MCP cart/checkout tools + honest UCP manifest capabilities**

- Fill the previously-empty MCP cart/checkout clusters: cart.create/add_item/get + checkout.get_session/set_buyer, in a new agentic_checkout/agent_tools.py. They REUSE the ACP cart-session helpers verbatim (_get_cart IDOR+TTL resolver, _add_line_items eligibility + CartService.add_item stock reservation + pricing, _apply_buyer/_apply_fulfillment, _serialize) — zero duplicated money logic, no drift from the REST path.
- Payment COMPLETION is deliberately NOT an MCP tool — the charge stays on the /acp/ REST endpoint behind all six money-path gates (payments_enabled default-off, quote-drift, select_for_update, Stripe-after-lock). Agents build+quote over MCP, complete on the merchant checkout.
- agent_mcp: _public_tools() resolves cluster tool names from the agent registry (so buyer-cart tools surface to their clusters without polluting Linda's operator catalog); CART_TOOLS/CHECKOUT_TOOLS populated. Disable agentic_checkout → clusters shrink to storefront-only, disable-safe.
- UCP manifest honesty: /.well-known/ucp.json cart/checkout capabilities are COMPUTED from whether the tools resolve (never advertises a dead capability), and auth.required_for lists cart/checkout (tools/call needs a Bearer token; discovery is open).
- Native Web Bot Auth (RFC 9421) split to its own focused change — a security signature-verification feature warrants dedicated attention + test matrix. docs/AGENT_PROTOCOLS.md + MCP_SERVER.md updated.

## v0.29.1 — 2026-07-22

**Settings saves are in-place AJAX (no redirect to a single-panel page)**

- Both the core StoreSettings form and every plugin SettingsPanel form on the settings-category page are now data-ajax: clicking Save shows a spinner on the button and the page never navigates or reloads (fixes the redirect to a bare single-panel page).
- settings_category core-form handler now returns JSON on AJAX (200 {ok:true} / 400 {ok:false,errors}) so the JS never shows a false 'Saved' on a validation failure (dashboard AJAX JSON-contract landmine).
- Morph.reinit (run after every boosted sidebar swap) now rebinds data-ajax forms too — previously they only bound on a full page load, so AJAX saves silently fell back to a full POST after in-app navigation. Fixes it for ALL data-ajax forms, not just settings.

## v0.29.0 — 2026-07-21

**/agents.md agent-onboarding manifest + AGENT_READINESS_SECTIONS filter**

- New /agents.md at the site root (owned by seo, same crawler-file family as llms.txt): tells AI agents what the store is, how to discover it (llms.txt/feed/sitemap), and how to transact.
- New AGENT_READINESS_SECTIONS hook filter — plugins contribute their own agent-facing section; agent_mcp contributes the MCP/UCP/well-known endpoints + auth. Disable an owner → its section (and endpoints) vanish, so the manifest never advertises a dead endpoint.
- Gated by the same expose-to-AI toggle as llms.txt; served as text/markdown. docs/AGENT_PROTOCOLS.md §6 documents the discovery surface.
- Scope note: llms.txt, dense Product/Offer/FAQPage JSON-LD, and AI-referral analytics were found already shipped in seo/analytics — not duplicated (one-concept-one-owner).

## v0.28.0 — 2026-07-21

**EU AI Act Art. 50 AI-disclosure for conversational surfaces**

- Add the `{% ai_disclosure %}` core tag + AI_SURFACE_DISCLOSURE filter — a mandatory 'you are talking to an AI' label with a core legal-floor default (never removed by disabling a plugin), wording customizable via gdpr.
- Wire the disclosure into the ai_stylist chat widget header (compliance-by-construction; the dormant block is untouched).
- COMPLIANCE.md: document the Art. 50 posture (chatbot disclosure mechanism live; per-object AI-content marking assessed and deferred — agent-mediated writes are already record_ai_decision-logged).
- Fix a pre-existing gdpr seed test that assumed an empty DB + the old 3-page set (sqlite migration-seed divergence; now deletes slugs first and asserts the real count of 6).

## v0.27.5 — 2026-07-20

**Internal: agent run-state models move into core — boundary ratchet reaches 0**

- Refactor (no behavior change, zero-SQL migrations): AgentRun/AgentStep/AgentApprovalRequest moved from the agent_core plugin into core (ADR 0034) — the runtime that persists them is permanently core, and this closes the LAST core→plugin import. The database tables are unchanged (state-only SeparateDatabaseAndState migrations, verified no-op SQL); agent_core re-exports the classes so every existing surface keeps working. The core→plugin boundary ratchet is now 0 and enforced empty by CI. Phase 4 (final) of docs/plans/architecture-debt-refactor-2026-07.md.

## v0.27.4 — 2026-07-20

**Internal: brand voice decoupled via the AGENT_SYSTEM_PROMPT filter**

- Refactor (no behavior change): core no longer imports ai_content for brand voice — prompt assembly fires the new AGENT_SYSTEM_PROMPT filter and ai_content's subscriber prepends the voice, so disabling the plugin cleanly yields the plain prompt. Core→plugin boundary ratchet 3 → 1 (only the agent_core run-state coupling remains). Phase 3 of docs/plans/architecture-debt-refactor-2026-07.md.

## v0.27.3 — 2026-07-20

**Internal: catalog agent-tools decoupled to the catalog plugin**

- Refactor (no behavior change): products.update_status and products.update_price moved out of core into the catalog plugin, driving the core→plugin boundary ratchet from 4 to 3. Tool names, approval gating, staged-mode, and the pricing_change staging blocklist (autonomous runs cannot propose price edits) are all preserved. Phase 2 of docs/plans/architecture-debt-refactor-2026-07.md.

## v0.27.2 — 2026-07-20

**Internal: orders agent-tools decoupled to the orders plugin**

- Refactor (no behavior change): the orders write tools (orders.update_status/cancel/add_note/refund) and db.recent_orders moved out of core into the orders plugin, driving the core→plugin boundary ratchet from 8 to 4. Linda and the Worker resolve the same tool names from the registry; the refund hard-gate + audit and staged-mode gating are preserved, and agent_core's duplicate orders.cancel was retired (single canonical owner). Phase 1 of docs/plans/architecture-debt-refactor-2026-07.md.

## v0.27.1 — 2026-07-19

**Loyalty redemption cap correctness (odd rates)**

- The loyalty points redemption cap now floors instead of rounding up, so a point worth more than a small order can never be over-redeemed against it. At a non-default redemption rate this previously let a shopper spend a whole point on a sub-point order and lose the unused value (the recorded discount could exceed the order total). Money-safety adversarially verified across many rates/totals; the default rate is byte-for-byte unchanged (#23).

## v0.27.0 — 2026-07-19

**Correctness & deliverability — the deferred deep-debug batch**

- Gift cards and loyalty points now apply as tenders AFTER tax and shipping, so a card or points balance covers the whole order — previously they capped against the item subtotal only, leaving the shopper to pay tax and delivery out of pocket and stranding balance on the card (#7).
- Cart-recovery emails now carry a one-click unsubscribe (RFC 8058 List-Unsubscribe header + a visible footer) and honour opt-outs, keeping them out of spam (#11).
- Large email campaigns send in resumable batches that continue automatically, so a big list can no longer stall a campaign mid-send (#20).
- A timed-out AI assistant run now stops cleanly at its next checkpoint instead of continuing to drive the model and execute tools in the background (#6).

## v0.26.2 — 2026-07-19

**Refund idempotency — distinct equal-value refunds no longer collide**

- RefundService.process now includes notes in its dedup key, so two genuinely-distinct equal-value refunds (e.g. two RMAs for equal-priced items, each stamped a unique 'RMA <n>') resolve to two refunds instead of the second silently reusing the first and moving no money. A true retry (identical args) still resumes the same row (deep-debug #8).

## v0.26.1 — 2026-07-19

**Deferred deep-debug fixes — plugin disable-safety + auto-heal backoff**

- register_urls routes now unmount on plugin disable — get_urlpatterns skips inactive owners and deactivate() rebuilds the URLconf, so a disabled plugin's endpoints (e.g. digital_products downloads) stop resolving (deep-debug #13, disable litmus).
- Self-improvement: a chronically-failing auto-heal stands down after 3 failures/fingerprint within 7 days instead of re-proposing a fresh recommendation every nightly run (unbounded backlog/audit-log leak; deep-debug #18).

## v0.26.0 — 2026-07-19

**Reliability & hardening — 14 source-verified bug fixes from an adversarial self-audit**

- Security: staged-execution approval exemption now scoped to tools that actually stage (supports_staging) — a destructive tool can no longer bypass approval under a staged routine; fs.search_files no longer leaks protected paths (secret-content oracle); protected-path check is case-insensitive; fs read_file/search honor the safety boundary; hard-gated actions now write a real audit row.
- Money: return refunds prorate order-level discounts and clamp to the order total (no more over-issued store credit / blocked refunds on discounted orders); gift-card balance is re-credited when an order is cancelled (idempotent), mirroring loyalty.
- Self-improvement: error_log collector watermark no longer collapses to the last ~10 min (was dropping ~83% of errors); a stuck-AgentRun reaper closes runs orphaned by a deploy/OOM.
- Email: campaign dedupe/counts filter kind='campaign', ok=True so failed recipients are retryable and a test-send can't suppress a real subscriber; newsletter confirm() no longer resurrects an unsubscribed (terminal) subscriber via a stale link.
- Agents: LLM fallback cascade bounded by a 50s wall-clock budget (was stacking to 60-80s past the 60s worker/proxy limit); embeddings client timeout 10s + no retries on the request path; llm.py worker-timeout comment corrected to 60s.
- Plugins: a second AppRegistry no longer rebinds the global hook active-check (test-isolation footgun); contributed skills are unregistered on plugin disable (were leaking past a disable). Core→plugin boundary debt shrank 9→8.

## v0.25.0 — 2026-07-19

**Default images, self-healing repair & one-command releases**

- **Default images (Settings → General).** Set a fallback product cover *and* a default social/share image; the product fallback now shows everywhere it was missing — home, product pages, cart, and recently-viewed — not just product grids.
- **The self-improvement engine is healthy again.** Its error + zero-result-search collectors now actually feed the backlog, a fixed auto-apply no longer re-runs forever, and rejecting or snoozing a suggestion finally sticks (with nightly duplicates deduped).
- **Versioning is one command.** `manage.py release` bumps the version and writes this changelog atomically; a CI guard blocks a deploy that forgot to bump, and every version is now mirrored to a GitHub tag + Release.

## v0.24.0 — 2026-07-19

**Agent security hardening — AI actions now need a real human sign-off.**

- **The AI agent can no longer run a sensitive action on its own.** Tools that
  change money, roles, or store config (issue a gift card, grant a staff role,
  set a tax rate, change net terms, …) are now **fail-closed**: instead of
  executing silently, the agent records a pending approval and pauses; a person
  approves it from the dashboard and the run resumes. Approvals are single-use,
  expire after 5 minutes, and are bound to the exact action requested — an
  approval for one change can't be reused for another. Scheduled "staged"
  routines are unaffected: they already propose changes for review.
- **The assistant respects who's asking.** The assistant's access "mode" is now
  decided on the server from the signed-in user, not the browser request — so
  the developer/diagnostics mode is limited to engineers, and a malformed mode
  can no longer fall back to full access.

## v0.23.0 — 2026-07-19

**Eco impact, Kimi AI provider, more legal pages, and a dashboard polish pass.**

- **Plant a tree at checkout + book footprint on every product page.** A new
  *Eco impact* plugin estimates each book's production footprint — paper, wood,
  and CO₂ — from its weight and dimensions, and shows it under the price. At
  checkout, shoppers can opt in to a flat "plant a tree" offset; the
  contributions are pooled as a tracked fund you fulfil, with a public
  **/save-the-planet/** page showing the running total and how it's calculated.
  Turn the badge on/off and set the offset amount in Settings → Eco impact.
- **Moonshot (Kimi) is now a selectable AI provider.** Pick it in
  Settings → AI providers and paste your Moonshot key — long-context, strong
  agentic reasoning, OpenAI-compatible (China endpoint supported).
- **Cookie Policy, Accessibility Statement, and FAQ pages** now ship as editable
  content pages, and the footer's FAQ link (previously a dead 404) works. Edit
  the copy any time under Dashboard → Pages.
- **Dashboard consistency pass.** Stat tiles, card headers, empty states, and the
  Users filter tabs now share one visual system across every admin page.

## v0.22.2 — 2026-07-18

**Agent tool-surface hardening** (the isolated, verified findings from the
core-kernel audit — the deeper agent-authorization work is tracked separately).

- **The AI file-read tool can no longer read secrets.** `fs.read_file` now
  refuses any path on the safety boundary (`.env`, keys, credentials, and the
  financial/auth source) — closing a path where an injected agent turn could
  exfiltrate secrets into transcripts. The resolve-then-check order means `../`
  can't dodge it.
- **The AI plugin-disable tool honours the protected-plugin list.** Disabling
  `admin_dashboard`/`orders`/`rbac`/`customers` soft-bricks the platform; the
  tool now refuses them (before even prompting for confirmation), same guard the
  registry and CLI use.
- **OTP issuance is now rate-limited.** `/auth/otp/` was missing from the auth
  rate rules — since issuance sends an email, that was an email-bombing relay.
  Now throttled per IP like login/signup.

Guarded by 6 new regression tests.

---

## v0.22.1 — 2026-07-18

**Storefront visual consistency** (batch B of the UI/UX pass — pure polish).

- **De-duplicated conflicting design tokens.** The display type scale
  (`.display-xl/-l/-m`) and `.eyebrow` were each defined twice with different
  values; consolidated to a single source of truth so headings render
  predictably.
- **The on-sale badge now uses the house red.** The product-card discount ribbon
  was paper-on-grey (invisible) and the PDP sale pill used an off-palette red
  (`#b91c1c`); both now use the brand accent — the one place a card *should* draw
  the eye.
- **Refined product-card hierarchy.** The title is a touch smaller and lighter,
  and the author is set in italic serif so it reads distinctly from the sans
  excerpt instead of blurring together.
- **Empty product listings** now use the theme's proper `.empty-shelf` treatment
  (fleuron + heading + actions) instead of an ad-hoc dashed box.

---

## v0.22.0 — 2026-07-18

**Storefront accessibility & feedback** (batch A of a UI/UX pass, from a
three-track design analysis of the theme).

- **Both slide-out drawers are now proper dialogs.** The mobile navigation and
  the cart drawer gained `role="dialog"`/`aria-modal`, correct `aria-hidden`/
  `aria-expanded` toggling, focus moved in on open and **restored to the trigger
  on close**, a **focus trap**, and Escape-to-close — so keyboard and screen-
  reader users can actually use them and never get lost behind the overlay.
- **Search is a real combobox.** The quick-search input now exposes
  `role="combobox"`, `aria-expanded`, and `aria-activedescendant`, and each
  suggestion is a labelled option with `aria-selected`, so arrowing through
  results is announced.
- **One global feedback toast.** A polite `aria-live` region now surfaces
  post-action notices (cart, coupon, subscribe) and replaces the jarring native
  `alert()` on an add-to-cart failure.
- **Bigger tap targets** — the header icon buttons meet the 44px minimum.
- **Fix:** the order-history page showed the total unformatted (`10.00` instead
  of `$10.00`).

No visual redesign — these are correctness + usability. (Batch B: visual
consistency + polish, next.)

---

## v0.21.3 — 2026-07-18

**Code-quality pass** (consistency + consolidation; no behaviour change). A
four-angle review of the recent releases surfaced repeated patterns worth
unifying:

- **One fail-soft plugin-config accessor.** The "read a plugin's config value,
  never crash the caller" try/except was hand-rolled in six places (a seventh
  that forgot the guard is how a config read takes down checkout). Collapsed to
  `app_registry.config_value(name, key, default)`.
- **One order-email helper.** Three call sites re-derived an order's contact
  email by hand — the exact drift that caused last release's `customer_email`
  bugs. Now a single `core.utils.orders.order_email(order)`.
- **Checkout cart-checks share one loader.** The shipping and digital-item
  checks each re-loaded + re-prefetched the same cart; they now load it once via
  a shared helper, with consistent iteration.
- **Campaign send hoists constant work out of the per-recipient loop** (the body
  `strip_tags` is computed once, not per subscriber), and the loyalty cart widget
  drops a duplicate balance query.

All guarded by the existing test suites (no behaviour change).

---

## v0.21.2 — 2026-07-18

**Deep-debug pass — seven real bugs fixed** (found by auditing production logs +
adversarially reviewing the recent releases):

- **Security (critical): guest cart cache leak.** The GraphQL query cache still
  cached anonymous `cart` queries, which resolve from the session — so one
  guest's cart (items *and* applied gift-card codes) could be served to the next
  guest. Cart/shipping (session-scoped) queries are now never cached; catalog
  queries still are.
- **Win-back emails were dead in production.** The nightly segment rescore fired
  `CUSTOMER_SEGMENT_CHANGED` with the wrong argument shape, so the win-back flow
  (shipped in v0.19.0) never actually ran. Fixed to the documented contract.
- **Campaign double-send race.** A double-clicked "Send" (or a task retry) could
  blast the whole list twice; sending is now claimed atomically so only one run
  proceeds.
- **Gift-card double-issue race.** A double-fired payment could mint duplicate
  real-money gift cards; issuance now locks the order so it can't.
- **"Recently viewed" rail was broken** on the homepage (a template loaded the
  wrong tag library) — it silently rendered nothing on every visit. Fixed.
- **Fraud velocity check was dead** — it queried a non-existent Order field and
  errored every time, and also missed guest-order emails. Fixed to the real
  field.
- **Guest orders sent no email to the print-on-demand vendor** (same wrong-field
  bug). Fixed.

All guarded by new/strengthened regression tests.

---

## v0.21.1 — 2026-07-18

**Faster product listings** (performance). Every product card reads its cover
image via `product.primary_image`; that property used a filtered query that
bypassed the page's prefetch, so a 60-item listing fired dozens of extra
per-card image queries (flagged in the July audit). The property now resolves
covers from the prefetched set in memory, and the listing/collection/author/
search-suggestion queries prefetch images — so the product grid renders in a
constant number of image queries instead of one (or more) per card. No visible
change; pure speed. Guarded by an `assertNumQueries` regression test.

---

## v0.21.0 — 2026-07-18

**EU digital-goods withdrawal waiver at checkout.** Selling downloadable books
(ebooks, audiobooks) in the EU requires the buyer's express consent to
immediate access *and* their acknowledgement that this waives the 14-day right
of withdrawal (Directive 2011/83/EU art. 16(m)) — otherwise a customer can
download the file and still demand a refund. Now:

- When a cart contains any digital/downloadable item, a **required
  acknowledgement checkbox** appears at checkout (both the one-page and
  multi-step flows). The order can't be placed until it's ticked.
- The exact wording is **merchant-editable** (Settings → Checkout & cart) —
  ships with a common default, which you should review with your own counsel.
- The accepted acknowledgement (the exact text shown + a timestamp) is
  **recorded on the order** as the compliance artifact.
- Physical-only carts are never gated.

**Ships disabled by default** — enable it under Settings → Checkout & cart once
you've finalised the wording. The mechanism is in place; no checkbox appears at
checkout until you switch it on.

---

## v0.20.0 — 2026-07-18

**Sales surfaces: sellable gift cards + the receipt-page upsell.**

- **Gift cards are now sellable.** Create a virtual product with the SKU
  `GIFT-CARD` (configurable under Settings → Gift cards) and every paid unit
  auto-issues a real gift card worth its price, emailed to the buyer with the
  code (merchant-editable template). Idempotent against webhook replays —
  one card per unit, never doubles. Books are gift-native; now the shop is too.
- **"You might also like" on the order confirmation page.** The receipt now
  renders the post-order upsell: the merchant-configured pick (Settings →
  Post-checkout upsell), falling back to the newest arrival the customer
  didn't just buy. Renders through the `order_receipt_extra` block slot —
  previously contributed but never rendered by the theme — so any plugin can
  now add receipt-page surfaces, and disabling the upsell plugin removes it.

---

## v0.19.0 — 2026-07-18

**The email marketing engine is live.** Morpheus could capture subscribers and
send transactional email, but campaigns had no send path — the biggest missing
marketing primitive. This release completes it:

- **Send campaigns.** New dashboard page (Marketing → Send campaigns) targets
  any Email Campaign at your confirmed, double-opt-in subscriber list — with a
  **test-send to yourself** first. Sending is queued, idempotent (a re-run or
  double-click never double-mails anyone), counts recipients, and marks the
  campaign sent.
- **Inbox-compliant by construction.** Every bulk send carries the RFC 8058
  one-click-unsubscribe headers Gmail/Yahoo require, plus a visible
  unsubscribe footer; the unsubscribe endpoint now honours the one-click POST.
  The core email sender gained a `headers` passthrough for this.
- **Win-back flow.** When a customer slips into the at-risk RFM segment
  (nightly rescore), confirmed subscribers get a warm "we saved some books for
  you" email — consent-gated (no subscription, no email), max one per address
  per 30 days, with an optional configured coupon code (Newsletter settings).

Owned by the newsletter plugin end-to-end (disable it and the send page,
routes, win-back, and emails all vanish). Covered by 8 new tests including
header assertions and dedupe windows.

**Security fixes** (from the July application audit, verified then patched):

- **GraphQL cache isolation.** The query cache keyed on query+variables only,
  so an authenticated caller's response could be served to other users for up
  to 5 minutes. Authenticated sessions and Bearer-token callers now bypass the
  cache entirely (read and write); anonymous storefront traffic keeps it.
  Regression-guarded by cross-user isolation tests.
- **Bulk customer delete now respects the staff guard.** Single-record delete
  always refused staff/superuser accounts; the bulk action didn't — a sweep
  selection could hard-delete an admin. Bulk delete now skips staff accounts
  with a warning, exactly like the single-record path.

---

## v0.18.0 — 2026-07-18

**Spend your reader points at checkout.** Loyalty points have been earnable
for a while, but there was no way to *spend* them — the discount math existed,
the checkout wiring didn't. This completes the money path:

- **Cart control** — a "You have N reader points (worth $X)" panel in the cart
  lets a signed-in shopper apply points toward their order (capped to their
  balance), or remove them. Self-hides for guests and zero-balance customers.
- **Ledger debit at checkout** — when an order is placed, the redeemed points
  are actually debited from the balance (a single `spend_order` ledger row),
  inside the same atomic block as gift-card redemption. Idempotent: a retried
  checkout never double-spends.
- **Automatic reversal on cancel** — cancel an order that spent points and the
  points come straight back (a shopper is never out points for an order that
  didn't ship). Idempotent against a paid cancel firing both cancel + refund.

The whole flow is disable-safe (the control, routes, debit, and reversal all
vanish if the loyalty plugin is turned off) and covered by 13 tests, including
the real `create_from_cart` and `order.cancel()` paths.

---

## v0.17.1 — 2026-07-18

**Fix: the mood-search landing is now reachable.** In v0.17.0 the natural-language
"describe what you're in the mood for" panel lived on the `/search/` empty state,
but a query-less `/search/` was 302-redirecting straight to `/products/` — so no
one clicking **Search** ever saw it. `/search/` now renders the mood-search
landing; a keyword search (`/search/?q=…`) still bounces to the rich product-list
page as before. Regression-guarded by `storefront/tests/test_search_landing.py`.

---

## v0.17.0 — 2026-07-18

**Book-native quick wins** — first batch from the ideas roadmap (research-backed:
Baymard AOV data, review-conversion studies, book-discovery patterns).

- **"Add €X for free shipping" progress bar in the cart.** When a free-shipping
  threshold is configured, the cart now shows how close the order is with a
  progress bar — the cheapest proven lever for average order value (shoppers add
  items to qualify), and it kills the "unexpected shipping cost" surprise that's
  the #1 cart-abandonment driver. Self-hides when no free-shipping rule is set.
- **The review-request email now links straight to each book's review form.**
  The post-purchase "how was your order?" email (sent ~2 weeks after delivery)
  used to be a generic nudge; it now lists every book on the order with a
  one-click link to write that review. Reviews are the single biggest
  conversion asset for books.
- **Mood search — "just describe what you're in the mood for."** The search
  page now invites natural-language queries ("a short novel that feels big",
  "like Normal People but hopeful") with example prompts, routed through the
  existing AI/semantic search. A genuinely indie-bookshop way to discover, and
  something the big retailers' keyword filters can't do.

*Ops (no code):* recovered from a disk-full production outage — freed 37GB,
deleted the compromised crawl4ai container permanently, and added automated
disk pruning + a disk-space alert so it can't recur silently.

## v0.16.0 — 2026-07-17

**Cancel an order (right of withdrawal)** — Batch 2 of the professionalism
roadmap, EU consumer-law compliance.

- Customers can now **cancel an order themselves before it's dispatched**, from
  the order page in their account — the pre-shipment right of withdrawal that EU
  consumer law requires. A cancelled order that was already paid is **refunded
  in full automatically**, through the same safe, idempotent refund path the
  dashboard uses (the payment provider can't be double-charged); the refund
  confirmation arrives by email as usual.
- The button only appears while the order can still be cancelled — once it has
  shipped, the customer uses "Request a return" instead. The confirmation step
  is a plain expand-to-confirm control (no accidental one-click cancels, and no
  JavaScript required).

**Fixed**

- **A broken chat widget in the storefront's bottom-left corner is gone.** The
  unfinished "AI stylist" assistant was contributing a storefront widget that
  shipped without any styling or behaviour, so it rendered as raw stray text
  ("Aria / Ask me anything…") stacked in the page corner. It's withheld until
  the feature is actually built — the working "Chat with us" widget is
  unaffected.

*Still ahead in Batch 2 (needs your input):* a product-safety panel on book
pages (GPSR — requires appointing an EU Responsible Person), a digital-download
withdrawal-waiver checkbox at checkout, an accessibility (WCAG 2.1 AA) pass, and
real legal copy to replace the seeded placeholders.

## v0.15.5 — 2026-07-17

**Trust & deploy-safety quick wins** — first code batch of the July
professionalism roadmap (see `docs/plans/` research: Baymard, EAA/GDPR, CWV).

- **Branded 404 and 500 pages.** A mistyped or expired URL used to dead-end on
  Django's bare one-line "Not Found"; a crash showed a blank server error. Both
  now land on dot-books-styled pages — the 404 offers search and a way back to
  the shelf, the 500 is fully standalone so it renders even when the app can't.
- **The shop has a favicon.** Every visit requested `/favicon.ico` and got a
  404 (visible in every browser console). A dot-books mark (ink tile, red dot)
  now serves at the conventional path and is week-cached.
- **"Reject all" is as prominent as "Accept all"** in the cookie banner — same
  fill, same size. Regulators (CNIL) fine asymmetric banners; ours no longer
  visually nudges toward consent.
- **Deploys verify themselves.** `/api/readyz` now reports the running version,
  and a new `deploy-smoke` workflow polls production after every push to main
  until it converges on the pushed version and the homepage answers 200 —
  a missed webhook or wedged build queue is now a red X instead of a silent
  stale deploy. GHCR image builds also wait for CI to pass instead of
  publishing `latest` from red commits.
- **Sentry is one env var away.** The error-tracking wiring already shipped;
  `.env.coolify.example` and the operations runbook now document the
  `SENTRY_DSN` switch that turns it on.
- **Operations runbook rewritten** to match the real production topology
  (Coolify, not the aspirational k8s notes) including stuck-deploy-queue
  recovery, rollback, and backup-restore practice.
- Removed the dead synchronous order-email path (`orders/email.py` + its
  Celery wrapper) — production has long sent all order mail through the
  retrying `deliver_email` queue; the order-confirmation test now exercises
  that live path.

*Shop operations shipped alongside (no code):* the footer's Privacy / Terms /
Imprint links now resolve (pages seeded and published), outbound mail is
DKIM-signed (selector published in DNS, joining existing SPF + DMARC), and the
server no longer advertises its stack in response headers.

## v0.15.4 — 2026-07-17

**Storefront hero**

- **The book's shadow is physical now.** Each slide threw its shadow in its own
  direction — slide 4 threw it *upward*, putting the sun underneath the book —
  in its own colour (violet, green, rust), while the whole thing crawled around
  on an endless loop. One fixed light now lights every slide, so the shadow
  always falls the same way, in one neutral ink. Slides still differ, but along
  the axis that stays honest: how high the book floats — a higher float throws
  further, blurs wider and lands fainter, as a real shadow does. The shadow is
  also the book's own silhouette rather than a round smudge beside it.
- **It fades in and settles.** The shadow slides out from under the book as it
  fades, like the book rising into its float — then stops. Reduced-motion
  keeps the shadow, drops the drift.
- **The copy no longer jumps between slides.** Book titles run one to three
  lines and the sale badge only exists on discounted books, so the price and
  buttons landed at a different height on every slide. Every slide now reserves
  the same space, so the staggered fade-in reads as choreography instead of the
  page reflowing under you.

**Fixes found by an adversarial review of this batch**

- **Filtered book lists showed the wrong intro.** `/products/?genre=…`,
  `?topic=…`, `?collection=…` and price filters were treated as unfiltered, so
  a genre's results carried the sitewide "everything we shelve" intro — and
  shipped it as that page's search-result description too.
- **"Write N missing intros" could promise work it would never do.** The button
  counted terms differently from the job it starts: a genre whose books were all
  drafts was advertised as missing an intro that the job then skipped forever,
  so the number never moved however often you clicked. Both now read from one
  definition. The same page also stopped issuing one query per row (~1,500 on
  Topics).
- **Re-clicking the button no longer double-bills.** A run now holds a lock, so
  an impatient second click can't queue an overlapping batch of paid AI calls.
- **A stunted AI answer can't auto-publish**, while the Generate button still
  shows you whatever came back — the guard belongs where nobody is reviewing.

## v0.15.3 — 2026-07-17

- **Fixed: a garbled AI reply could publish itself.** When the model returned
  broken or cut-off JSON, the copy writer fell back to using that raw text as
  the intro — which briefly put a literal `{` on the live Drama genre page. A
  reply that can't be read, or is too short to be an intro, now counts as a
  failed generation: the page keeps its existing copy and the run reports a
  skip, so re-running just picks it up. (A model that answers in plain prose
  instead of JSON is still accepted — that's what the fallback is for.) The one
  affected page has been cleared.

## v0.15.2 — 2026-07-17

- **AI copy generation: the retry now gets time to finish.** v0.15.1 taught the
  gateway to retry when a reasoning model spends its whole token budget
  thinking — but thinking that long also outruns the 20 second network timeout,
  so half the retries traded an empty answer for a timed-out one. The retry now
  carries its own 45 second budget (still inside the 60 second request limit, so
  it returns copy instead of killing the worker). Measured on the live store:
  the genre backfill went from 1-of-5 pages written to writing them properly.

## v0.15.1 — 2026-07-17

- **Fixed: AI features silently produced nothing on reasoning models.** Found
  while running the new bulk copy writer against the live store, which wrote 1
  page and skipped 4. Reasoning models (the configured `deepseek-v4-pro`,
  DeepSeek's reasoner, OpenAI's o-series) spend tokens *thinking* before they
  answer, and that thinking counts against the reply's token budget. Every
  Morpheus AI feature asks for a small budget sized for ordinary models — 400
  to 600 tokens — so the model used the entire allowance reasoning and returned
  a **successful but empty** answer. Nothing errored; the copy just never
  appeared. Any dashboard "Generate" button, product-description writer or SEO
  draft on such a model was affected. The gateway now recognises that exact
  response and retries once with room to finish (measured: ~915 tokens needed
  where 400 was offered).

## v0.15.0 — 2026-07-16

**Every listing page can have an intro now — and the AI can write the backlog.**
An audit of why category/collection/author/genre pages showed no description
found three different causes; this fixes all three.

- **Genres and Topics landing pages can hold intro copy at all.** `/genres/`
  and `/topics/` looked supported but were dead through three layers: the view
  discarded the intro, the model couldn't store one (its choices omitted both
  kinds), and the dashboard hid the "Edit landing page" button for exactly
  those two. All three are open — edit them under **Products → Book
  taxonomies → Edit landing page**, same as Authors or Publishers.
- **The /products/, /vendors/ and /journal/ intros are editable.** These pages
  own no record of their own, so their intro prose — and their search-result
  description — were hardcoded with no way in. They now read a **CMS → Blocks**
  entry (`products_intro`, `vendors_intro`, `journal_intro`); the house copy
  stands in until you write one.
- **New: write missing intros in bulk.** Products → Book taxonomies now offers
  *"Write N missing intros"* per Genres/Topics — it writes the most-stocked
  pages first (the ones shoppers actually land on), runs in the background, and
  never touches copy you wrote yourself. Batched, because each page is one AI
  call; run it again for the next batch.
- Under the hood: the per-page Generate button and the bulk backfill now share
  one prompt, so they write in the same voice.

*Why most pages looked blank:* the plumbing was mostly fine and the copy was
simply never written — 1,526 of 1,527 topics and 36 of 43 genres had no intro.
The bulk writer above is the fix for that part.

## v0.14.9 — 2026-07-16

- **Storefront hero: the per-slide 3D shadows are actually visible now.**
  v0.13.1's "strange shadow behind each featured book" shipped invisible,
  twice over: the blob's dense core sat *behind* the opaque cover (only its
  near-transparent fringe ever reached the page), and the grid-card
  "minimal cover shadow" rule silently out-ranked the hero cover's base
  shadow. Each slide's shadow mass now emerges from behind the book's edge
  into the open left flank of the hero — a different organic shape, tint,
  offset and blur per slide (compact low slump / tall violet drape / sharp
  low pool / floating rust overhang), still drifting and crossfading with
  the slides. Tuned and verified against the live storefront at every
  slide position.

## v0.14.8 — 2026-07-16

UX plan P0 batch — every item is a user-facing bug from the
`dashboard-ux-consistency-2026-07` audit:

- **Creating a product, customer, or coupon no longer fakes success.** The
  three New forms returned HTML to their AJAX submits, so invalid input
  showed "Saved" while nothing was saved. They now return the real
  validation errors, and a successful create navigates straight to the new
  record's edit page (staying on the filled-in form invited an accidental
  duplicate).
- **8 hidden settings panels are visible again.** Agentic Commerce Protocol,
  one-click checkout, post-checkout upsell, and returns portal (now under
  Payments), journal (Sales channels), fraud rules (Developer),
  post-purchase flows (Marketing), and trust signals (General) had declared
  categories that don't exist — no card, no nav entry, dead URL.
- **AI settings page shows every AI plugin's panel.** It previously
  hardcoded brand voice only; AI stylist's settings were unreachable.
- **Deleting a webhook now asks first** (proper confirm dialog with
  consequences, danger-styled button).
- **Gift cards sidebar entry links to the real page** instead of a doubled
  `/apps/gift_cards/gift_cards/` path; Bookings nav entry declared a valid
  sidebar target.
- **Tracking settings dropped two do-nothing fields** (GA4/GTM "mirror"
  inputs that were never read — the real settings live at Tracking).
- **Enforcement so this can't regress:** a new `manage.py check` rule fails
  the build when a settings panel declares an unknown category or a
  dashboard page an unknown nav target (`morpheus.E001`/`E002`), with tests
  pinning the contract.

## v0.14.7 — 2026-07-16

- **Bookvault token is now write-only in Settings.** The stored API token
  was echoed back into the settings form; it now renders masked and a blank
  submit keeps the existing secret (house `format: password` convention —
  found by the UX/settings audit).
- **Dashboard & Settings consistency audit.** A four-track audit (components,
  settings surfaces, navigation, copy/feedback) produced a ranked, phased
  polish plan at `docs/plans/dashboard-ux-consistency-2026-07.md` — P0 bug
  fixes through copy standards, each with an enforcement test so fixes stick.

## v0.14.6 — 2026-07-16

- **Fixed: cart totals API crash during checkout.** The `cartTotals` GraphQL
  query (used by the checkout page's totals refresh) crashed on every call —
  the resolver reached its sibling through `self`, which is empty for root
  queries. Found via a production log sweep during a checkout audit; the
  lookup is now a shared helper and the query executes against the real
  schema in a regression test.

## v0.14.5 — 2026-07-16

- **Fixed: "AI provider error … All AI providers degraded".** Continuing a
  conversation in which Linda had used a tool could crash every strict AI
  provider (DeepSeek et al. reject a `tool` message that doesn't directly
  follow its `tool_calls`): replayed history never carried the tool-call
  ids, and long-conversation compaction could split a tool-call pair at the
  summary boundary. Tool history now replays as assistant-visible text
  (same recall, always valid), and compaction keeps tool-call pairs
  together. Guarded by `core/assistant/tests/test_message_contract.py`.

## v0.14.4 — 2026-07-16

- **Linda's knowledge stays fresh automatically.** Her RAG knowledge index
  now rebuilds itself nightly (4:30am) — previously it had no refresh
  schedule at all, freezing at the last manual rebuild, so books, language
  editions, and descriptions added after a deploy were invisible to her.
  The rebuild is incremental (unchanged content is skipped, removed content
  is pruned). The production index was also refreshed immediately
  (174 → 183 chunks).

## v0.14.3 — 2026-07-16

- **One subscription system.** Two parallel, incompatible `Subscription`
  models had shipped (the billing one in `subscriptions`, and a never-wired
  replenish/curated skeleton in `subscriptions_plus`). Merged: the
  Subscriptions app now owns delivery subscriptions too — a `kind` on every
  subscription (plan / replenish / curated box), box contents
  (`SubscriptionLine`), a shipment schedule, and a pause/skip/swap audit log,
  plus the "Subscribe & save" PDP block and the cadence/swap-window settings.
  The `subscriptions_plus` plugin is deleted. *(Post-deploy one-off: its four
  empty tables can be dropped — `subscriptions_plus_subscription`, `_line`,
  `_shipment`, `_event` — plus their `django_migrations`/`content_types`
  rows; they held zero rows.)*
- **Guest purchases now count in experiments.** Checkout stamps the anonymous
  visitor id onto the order (`Order.metadata['visitor_id']`, new `metadata`
  field), so A/B-test conversions from customers who never log in are finally
  attributed — the loop the merchandising autopilot learns from. Previously
  only signed-in conversions counted.
- **"Bought together" counts every real purchase.** The co-purchase job
  filtered on two order statuses that don't exist and missed
  processing/shipped/delivered orders; it now uses the canonical paid-status
  set, so recommendations learn from every actual sale.

## v0.14.2 — 2026-07-16

- **Mega-menu covers load ~100× lighter.** The Featured-books thumbnails in
  the Authors/Genres/Topics dropdown menus were the last images on the
  storefront still loading raw multi-MB `/media/` PNGs. They now go through
  the responsive-image proxy like the product cards (AVIF/WebP, 200/400px
  renditions sized for the ~120px tiles).

## v0.14.1 — 2026-07-16

Internal hardening release — plugin-boundary debt repayment. No new features,
nothing to reconfigure.

- **Apps now unplug cleanly from the Products screen.** The product list's
  Bookvault column, its "Send to Bookvault" bulk action, and the fulfilment
  panel on the product form are contributed through the plugin bus (new
  `PRODUCT_LIST_COLUMNS` extension point + the existing product-form cards)
  instead of being hard-coded into the dashboard. Disabling the Bookvault app
  now removes every trace of it — and this fixes a lurking crash where the
  whole Products page could error out if the app was disabled while still
  configured.
- **One breadcrumb builder.** Eight apps carried their own copy of the
  dashboard breadcrumb helper; it's now a single SDK function
  (`morpheus.dashboard_trail`). No visual change.
- **Linda's `workflows.run` tool moved into the Workflows app** — owned by the
  app it drives, like the earlier metafields tool move. The core→plugin import
  baseline shrank from 11 to 9 entries.

## v0.14.0 — 2026-07-16

- **Language editions — customers can buy books in their own language.** A
  translated edition is a full product (its own page, own-language copy, and
  its own **print / e-book / audiobook** variants), linked to the original via
  the new **"Translation of"** field on the book card (enter the original's
  slug; linking to a translation resolves to the original automatically).
  Linked editions get:
  - a **"Read it in your language"** switcher on the product page (edition
    chips with native language names — *français*, *deutsch*, …), contributed
    by the book_product plugin so it disappears if the plugin is disabled;
  - **`hreflang` alternate links** between all editions of the work — the SEO
    item deferred since the 2026-07 audit now ships where it's real.
- **Product page — variant badges.** Audiobook variants now show an
  **Audiobook** badge (they wrongly showed "Physical"); physical editions now
  read **Print**. (book_product plugin 0.2.0 → 0.3.0.)

## v0.13.4 — 2026-07-15

**Storefront design deep-dive — bugs found on the live site, fixed at the root.**

- **Card excerpts no longer show raw code.** Product cards across the home
  rails, author pages and facet pages displayed literal `&lt;p&gt;` /
  `&#x27;` fragments. Three-layer fix: the `first_sentence` filter now
  normalises stored copy to plain text (unescape entities twice + strip
  markup), the card template avoids the `{% firstof … as %}` double-escape,
  and 13 catalog rows storing pre-escaped HTML in `short_description` were
  cleaned in place.
- **Card covers load ~30× lighter.** Cards fed by GraphQL dicts (home rails,
  hero shelf) rendered the raw `/media/` originals — multi-megabyte PNGs
  (Moby-Dick: 2.9 MB) that painted as blank cream boxes while downloading.
  They now go through the same AVIF/WebP responsive proxy as everything else
  (~65 KB at grid size).
- **Add-to-cart buttons align** across a card row regardless of title/excerpt
  length (card body flexes, actions pin to the bottom).
- **Shelf pages standardized** — categories, collections, genres, topics,
  authors, publishers, series and tags now share one hero pattern: breadcrumb,
  kind eyebrow (Category / Genre / Author / Tag / …), display title with the
  accent dot, and the **dashboard-editable description** as the lede. Filtered
  shelf views (`/products/?author=…`, `?publisher=…`) now show the same
  editable copy as the term's own landing page instead of generic filler.
  Every kind was already editable in the dashboard (Categories, Collections,
  Book taxonomies, Tag descriptions) — the storefront just never showed some
  of it.
- **Home "Browse the shelves" fixed** — it linked top-level *categories* to
  `/genre/…` URLs (wrong page) and showed a single lonely chip; it now renders
  the curated genre index (same source as the mega-menu) and hides below 3
  entries.

## v0.13.3 — 2026-07-15

- **Footer rebuilt.** Removed the duplicate **Imprint / Imprints** link and split
  the overloaded "The press" column into clean **Explore** and **Sell** columns
  (Shop · Explore · Sell · Help). Legal links (Privacy, Terms, Imprint, Cookie
  preferences) moved out of the nav columns into the **bottom bar** where they
  belong — contributed via a new `footer_legal` slot (still disable-safe: turning
  off GDPR removes them). This also fixes the `Imprint`/`Imprints` collision.
- **Product page — "Recommended for you" aligns left.** It no longer indents/
  centres inside the details column: contributed PDP blocks now sit flush-left
  with the rest of the column.
- **Product page — "Recently viewed" is now a carousel of up to 20.** The
  recently-viewed rail switched from a fixed grid of 8 to a horizontal,
  scroll-snap **carousel** remembering the visitor's last **20** books.

## v0.13.2 — 2026-07-15

- **Fix — audiobook sample player never appeared on the storefront.** The PDP
  passes `product` as a GraphQL dict, but the `audiobook_for` tag filtered the
  variant FK by that dict — which raised and was silently swallowed, so the
  "🎧 Listen to a sample" block rendered nothing even for a ready audiobook. The
  tag now resolves the id from either a dict or a model.
- **Audiobook editions are their own variant type.** An audiobook edition is no
  longer created as a generic **Digital** variant — it's now `variant_type =
  'audiobook'`, so it reads as an audiobook everywhere (dashboard, agent tools,
  API). It still behaves as a downloadable, no-shipping edition: checkout skips
  inventory reservation and the download is delivered exactly as for digital
  variants. (Metadata-only migration; existing digital audiobook variants keep
  working — re-save or run the backfill to re-type them.)

## v0.13.1 — 2026-07-15

- **Storefront — book shadows.** The hero slider now casts a **different strange
  3D shadow behind each slide** — every featured cover gets its own organic
  blob shape, tint, offset and drift, so the shadow visibly morphs as the slider
  advances (crossfades with the active slide; disabled under
  `prefers-reduced-motion`). Book covers in the grids now carry a **minimal**
  resting shadow that grows **slightly** on hover, replacing the heavier lift.

## v0.13.0 — 2026-07-15

- **Linda gets a knowledge base (RAG, phase 1).** Linda can now retrieve
  **unstructured** knowledge — the platform docs (Architecture, Plugin
  Development, Release Notes, API, Quick Start) and any plugin-contributed
  sources — and cite it in-chat, complementing her existing live tool-calls
  (structured data like orders/inventory stays on exact tool-calls; RAG only
  adds what she otherwise can't see). Architecture per ADR 0017: the retriever
  **seam lives in core** (`core/assistant/knowledge.py`) and the ai_assistant
  plugin registers the actual retriever in its `ready()` — so core imports no
  plugin, and disabling ai_assistant cleanly removes the knowledge block from
  the prompt. Plugins contribute their own documents through the new
  `KNOWLEDGE_SOURCES` filter (same pattern as `BRAIN_SIGNALS`). Build/refresh the
  index with `python manage.py rebuild_knowledge`. Embeddings are stored as JSON
  (Python cosine) at current scale; a pgvector index is the planned phase 2
  (`docs/plans/rag-knowledge-base.md`).

## v0.12.7 — 2026-07-15

- **Fix — book pages with no category no longer 500.** The PDP eyebrow used
  `{{ genre.name|default:product.category.name|default:… }}`; Django resolves
  every `|default:` argument eagerly, so `product.category.name` was evaluated
  even when a genre existed — and any book with **no category** (`category` is
  `None`) crashed with `VariableDoesNotExist`. Rewritten with `{% firstof %}`,
  which resolves each candidate with `ignore_failures=True` and tolerates a
  `None` category. (Only `giants-bread` was affected today, but it was a latent
  crash for every category-less book.)
- **Storefront grid — capped at 5 across + roomier edges.** The book grid
  (`.grid-books`, all listing pages) no longer expands to 6/7 columns on very
  wide screens — it holds at **5 per row** from 1280px up, so covers stay a
  legible size. Page gutters widen on large desktops (3.25rem ≥1280px, 4.5rem
  ≥1600px) for more breathing room at the edges; mobile/tablet unchanged.
- **Footer — capped width, no empty gap.** The footer columns and sign-off no
  longer stretch edge-to-edge on wide screens; content is capped at 1400px and
  centered. The newsletter confirmation line no longer reserves a blank gap
  under the Subscribe form when empty (its `aria-live` announcement still fires
  on success).
- **Dashboard — micro-animation polish.** Sub-nav **tabs** now grow their
  underline from the left (faint on hover, full on active) instead of snapping;
  the **confirm dialog** backdrop fades in with the card's pop; **KPI stat
  tiles** deepen their shadow on hover so they feel alive. All interaction-only
  (no new page-load animations) and neutralised under `prefers-reduced-motion`.

## v0.12.6 — 2026-07-14

### Product page: cleaner recommendations + full-height cover

- **Dynamic product blocks can now hide titles** (new "Show title" toggle in
  Merchandising, alongside "Show price"). Turn both off for a clean
  image-only recommendation grid.
- **Product cover shows in full.** The main image on the product page now fits
  the whole cover at full height instead of cropping it to fill.

---

## v0.12.5 — 2026-07-13

### Accessibility: wordmark link name matches its visible text

The header logo link advertised the accessible name "Home" while showing the
"dot books" wordmark, so voice-control users saying "click dot books" couldn't
activate it (Lighthouse `label-content-name-mismatch`). Its accessible name is
now the visible wordmark — the storefront PDP now passes Lighthouse at 100 for
Accessibility, Best Practices, and SEO.

---

## v0.12.4 — 2026-07-13

### SEO: real return policy in product structured data + sitemap cleanup

- **Return policy now appears in Product structured data.** Google's 2026
  merchant listings expect a return policy; product markup now carries the
  store's actual return window (read from the Returns plugin's configured
  window — never a fabricated value, and it disappears if that plugin is
  disabled). Previously it was omitted unless a separate SEO field was set.
- **Image sitemap trimmed to what Google still uses.** Dropped the
  `<image:caption>` and `<image:title>` tags Google deprecated (only
  `<image:loc>` carries meaning now).

---

## v0.12.3 — 2026-07-13

### Dashboard sidebar: submenus stay open across navigation

Opening a sidebar submenu no longer collapses when you move to a page in a
different section. The section (and hardcoded parents like Orders/Products) you
were browsing stays expanded as you navigate; collapsing one still sticks until
you reopen it.

---

## v0.12.2 — 2026-07-13

### Fix: Subscriptions dashboard page returned a 500

The **Subscriptions** dashboard page (`/dashboard/apps/subscriptions/`) crashed
with a server error: the view sorted subscriptions by a `created_at` field the
model doesn't have. Now sorted by `started_at` (the subscription's actual
creation timestamp). No data change.

---

## v0.12.1 — 2026-07-13

### Verified external references on book pages (SEO)

New `apply_external_links` tool adds a "Sources and references" section to book
descriptions, linking out to authoritative sources — Open Library, WorldCat, and
(when confirmed to exist) the author's Wikipedia page. Every link is built from
identifiers we already store or verified live before it's written, so there are
no broken/invented outbound links. Available to the dashboard AI as
`seo.apply_external_links` (approval-gated) and preserved across description
regenerations.

---

## v0.12.0 — 2026-07-13

### Storefront hero: full-height, auto-fitting titles, a floating book

The home hero now fills the viewport, and each featured title **auto-fits** —
long or short book names both settle into a tidy, professional block instead of
overflowing or shrinking to nothing. A soft 3D shadow drifts slowly behind the
cover so the book reads as floating (respects reduced-motion).

### Book form: searchable Genre & Topic pickers

In the dashboard product form, **Genres** and **Topics** are now searchable
multi-select dropdowns — type to filter, tick several — instead of long checkbox
walls.

### SEO fixes

- **Filtered listing pages now get a real title.** Tag, author, publisher, and
  search result pages were all titled "All books"; they now reflect the actual
  filter (and so do the page's structured-data name, breadcrumb, and social
  preview). Tag pages also use their editorial copy as the meta description.
- **Pagination no longer hides deep products.** Page 2+ of a listing used to
  canonicalise back to page 1 (which can de-index later products); each page now
  self-canonicalises, per current Google guidance.

### DeepSeek AI provider

Selecting **DeepSeek** in Settings → AI now works. The provider was offered in
the picker but had no driver wired up, so it errored with "Unknown AI provider";
it's now a first-class OpenAI-compatible provider (deepseek-chat /
deepseek-reasoner).

---

## v0.11.1 — 2026-07-13

### Fix: tag pages returned a 500 on production

The v0.11.0 tag landing pages (`/products/?tag=…`) crashed with a server error
on the live site. Root cause: products use a UUID primary key, but the tag
system (taggit) was wired through its default table whose object-id column is an
integer — so every tag lookup asked Postgres to compare a UUID against an
integer and failed. (Local SQLite is loosely typed and silently accepted it, so
tests passed while production broke — the classic "SQLite hid a Postgres bug".)

Tags now route through a UUID-typed join, so tag pages load and products can
actually be tagged. No action needed; existing data is unaffected.

---

## v0.11.0 — 2026-07-13

### Tag pages get a proper title + description

Every browse taxonomy — categories, collections, genres, topics — already showed
an editorial description below its title. **Tags** were the exception: a tag page
(`/products/?tag=<tag>`) had only a generic header. Now each tag can have its own
attractive title + description, written under **Products → Tag descriptions** in
the dashboard and shown below the title on the tag page. Tag links also resolve
more reliably (matched by slug or name).

## v0.10.0 — 2026-07-12

### Storefront polish + a round of fulfilment fixes

**Storefront.** The homepage no longer opens with a "Recommended for you" block
above the hero — the editor's-picks hero leads the page again. The "New &
notable" and "Staff picks" rows are now horizontal **carousel sliders** (swipe on
touch, arrow buttons on desktop) instead of tall grids.

**Order fulfilment (fixes).**

- **Manual "mark paid" now actually delivers.** Marking an order paid from the
  dashboard (for COD, bank transfer, or any out-of-band payment) used to only
  flip a flag — it never ran the fulfilment steps, so digital downloads weren't
  sent, loyalty points weren't awarded, and the payment-confirmed email never
  went out. Now it completes the order properly, once.
- **Bulk cancel works.** Cancelling several orders at once was silently doing
  nothing (and still reporting success); it now cancels them and releases their
  stock.
- **No more duplicate download emails** if an order's payment is confirmed twice.
- **Fixed runaway abandoned-cart processing** that was re-notifying and re-running
  recovery on every stale cart every half hour.

**Under the hood.** Consolidated duplicated internal helpers (conversions-API
payload builders, dashboard breadcrumbs) — no behaviour change.

## v0.9.0 — 2026-07-12

### Your shop now protects money, data, and shoppers' rights

A platform-wide correctness and compliance pass. The headline items are things
that could quietly lose money or data before this release.

**Money is safe at checkout and in refunds.**

- **No more overselling.** Two shoppers can no longer both buy the last copy.
  Stock is now reserved inside the order transaction with a hard gate — a
  short-stock order is refused and rolled back instead of being created and
  charged.
- **Refunds actually move money.** Refunds issued from the returns portal or by
  the AI assistant used to email the customer "refunded" while nothing happened
  at the payment provider. They now route through the real gateway, exactly like
  the dashboard refund button, and only send the "refunded" email once the money
  has genuinely moved.
- **No over-refunds.** A refund can never exceed what was actually paid, on any
  path (returns, assistant, or dashboard).
- **Gift cards can't be given away free.** If a gift card fails to apply at
  checkout (expired, disabled, already spent), the order is refused rather than
  charging the discounted total and eating the card.
- **Coupon limits hold under load.** A limit-one coupon can no longer be used
  twice by two simultaneous checkouts.
- Refund amounts now use the correct minor-unit conversion for every currency
  (yen, dinar, …), and each refund has its own idempotency key.

**Security.** Closed two stored-cross-site-scripting holes: product rich text is
now sanitised on save, and structured-data (SEO) output is properly escaped, so
a malicious product name or description can't run scripts on shoppers.

**GDPR / privacy (new `gdpr` module).** A self-service privacy hub in the account
area: shoppers can **download all their data** and **delete their account**, and
the storefront footer now carries **Privacy, Terms, and cookie-preference**
links (seeded legal pages included). Every request is logged for your records.
Cookie consent is now honoured correctly end-to-end — "Accept all" actually
enables analytics and personalisation (three mismatched consent signals were
unified into one). Turn the whole surface on or off under Settings → General.

**Order emails & account.** Order-confirmation emails are no longer sent two or
three times, and are sent reliably in the background with retries instead of
holding up checkout. Order status now shows correctly on the account pages
(it was blank).

**Operations.** Database backups are fixed: the image now ships `pg_dump`,
backups are written to a persistent volume that survives redeploys, and a failed
backup is now loud (logged + surfaced) instead of silently reporting success.
An internal event table that grew forever on every page view is now bounded.

## v0.8.1 — 2026-07-12

### Linda fails gracefully — and her actions are on the record

- **No more raw error dumps in chat.** When every AI provider is down, Linda
  now says what's wrong and what to do ("The active AI provider has no API
  key configured — open Settings → AI…") instead of printing
  `[All AI providers degraded …]` with a stack trace. The failure also
  reports the *configured* provider's real error — previously an
  unconfigured fallback's noise masked the actual cause.
- **Fallback only uses providers you've configured.** Providers without an
  API key no longer join the failover chain (each one used to burn a full
  timeout before failing).
- **Everything the AI writes is auditable.** Linda's write-tool calls,
  background Workers' actions, and their real outputs now land in the audit
  log — previously chat transcripts were the only record.
- **Sandbox locked down.** Linda's script sandbox is read-only for real:
  three tools that could quietly write or delete rows from inside scripts
  are now correctly gated. The legacy `/api/mcp/tools/*` endpoint (which
  accepted unauthenticated requests) now requires a staff session.
- **Settings tell the truth.** Two switches that were connected to nothing
  ("Agent purchases require approval", "Memory confidence decay") have been
  removed until the code behind them exists.

### The self-improvement loop actually heals now

- **Fixed an inert pipeline.** The engine's analyzer and its healers used
  two different naming schemes, so every approved fix ended in "no healer
  found" — the loop scanned, planned, and then did nothing. SEO gaps now
  route to the alt-text and meta-description healers, zero-result searches
  to the synonym healer, dead links to the redirect healer.
- **The safety boundary reaches your commits.** A new pre-commit gate blocks
  hardcoded secrets, raw destructive SQL, and `os.system` from ever being
  committed — and `extra_protected_paths` in settings now genuinely extends
  the AI-write protection boundary.

## v0.8.0 — 2026-07-11

### The storefront feels alive — microanimations everywhere

- **Covers morph into the product page.** Click any book on the shelf and its
  cover glides into place as the product page opens (cross-document view
  transitions), instead of a hard cut.
- **The brand period stamps itself.** Every big heading ends in the red
  dot-books period — it now presses into the page as the heading scrolls into
  view, like a type slug hitting paper.
- **The page responds as you read.** Product grids cascade in with a gentle
  stagger, a 2px red *reading ribbon* under the top bar tracks your progress
  down the page, and the top bar lifts and goes translucent once you scroll.
- **Adding to cart finally confirms.** The button flips to **“✓ Added”** while
  the cover flies to the bag, the drawer springs open with items cascading in,
  and the subtotal pops when its value changes.
- **Dozens of small touches** — prices tick when you switch editions, FAQ
  answers unfold, footer links nudge, ghost buttons invert to ink, search
  results and the mobile menu cascade in. Everything honours
  *prefers-reduced-motion* and works without JavaScript.

### The storefront feels printed — visual craft + real content

- **Paper with tooth.** The warm background now carries a faint print-stock
  grain; covers get a **spine crease and edge light** so books read as
  physical objects.
- **Missing covers become title pages.** Products without an image render a
  set title page — hairline frame, the title in Fraunces, the red period
  beneath — instead of an apologetic “No image yet”.
- **Bookish typography.** Drop caps open the product description and journal
  entries, prices are set in the serif, every section eyebrow carries a short
  red tick, and the footer signs off with a colophon.
- **Real content on the home page.** The journal teaser now shows your actual
  latest journal entries (with correct links and dates), and a new **“Browse
  the shelves”** genre index renders your top-level categories as a
  contents page.

## v0.7.0 — 2026-07-11

### A real account page

- **Settings → Your account** is now editable. Set your **first and last name,
  phone, and company** — saving your name means the top-right menu finally
  shows it instead of your email. The page also shows your account details, a
  **two-factor authentication** shortcut, and **your recent activity**.

### Unsaved-changes save bar

- Editing a product (or other forms) now shows a sticky **"Unsaved changes —
  Save / Discard"** bar, and warns before you navigate away with unsaved edits.
  **⌘S / Ctrl+S** saves. Previously the bar only worked on a full page load;
  now it works when you open a form from the sidebar too.

### Skip the setup checklist

- The **"Set up your store"** first-run checklist now has a **Skip** button, so
  stores that don't need it can hide it for good (you can still reach each step
  from Settings).

### Sidebar polish

- The left menu now has **uniform row heights and spacing**, a **consistent
  hover highlight and micro-animation across every item** (top-level, sections,
  and sub-items alike), and tighter **icon-to-label alignment**.

---

## v0.6.0 — 2026-07-11

### Pick your AI model from a permanent dropdown

- On the **Settings → AI** page, clicking **Fetch models** for a provider now
  **saves that model list**, so the "Pick from fetched models" dropdown is
  filled in every time you open the page — on any browser or device, not just
  the one you fetched from. Your currently-selected model is pre-highlighted.
- Previously the list was only remembered in the current browser and expired
  after a week; now it's stored with the provider, permanently.

---

## v0.5.2 — 2026-07-11

### Tidier left navigation

- Hovering an item in the left menu now looks the same everywhere. Sub-menu
  links (e.g. Categories, Collections under Products) used to only change
  text colour on hover while top-level items got a highlight — now every row
  gets the same subtle highlight.
- Even, consistent spacing between all navigation rows, and matching row
  heights so the hover highlight is uniform top to bottom.

---

## v0.5.1 — 2026-07-11

### Linda's tool-calling fixed (was failing on Anthropic)

- A provider mismatch made every AI action that used a tool fail with a
  cryptic *"All AI providers degraded"* error when the active provider was
  Claude (Anthropic) — and likely other strict providers. Internal tool
  names contained dots (`orders.update_status`), which those providers
  reject. Tool names are now sent in a provider-safe form, so Linda can run
  order updates, catalog edits, and every other tool again. If Linda felt
  "offline" despite a configured key, this was why.

### A calmer, sharper dashboard

- The dashboard now loads its intended typeface (Inter) everywhere — it was
  silently falling back to the system font, so text is crisper and more
  consistent across every page.
- KPI labels and table headers switched from ALL-CAPS to sentence case, and
  numeric columns align with even, tabular figures — easier to scan.
- One consistent focus outline on inputs, one accent colour across tabs,
  badges, and callouts (previously two slightly different blues), and several
  spots that ignored dark mode (status dots, "update available" tags, image
  "cover" labels) now theme correctly.

---

## v0.5.0 — 2026-07-10

### Search that spans the whole platform

- **Cmd/Ctrl + K** now opens a wide search across all of Morpheus OS. It finds
  **every dashboard page** (pulled live from the plugin registry, so new pages
  are searchable the moment they ship), plus live matches across **orders**
  (by number or customer email), **products** (name or SKU), **customers**,
  **categories**, **collections**, and **content pages** — grouped into tidy
  sections.
- Every search always offers a **"Search the shop for …"** action that jumps
  straight to the storefront results.

### A cleaner dashboard header

- Removed the redundant "Ask Linda" button from the header — Linda is always a
  keystroke away from the command bar.
- The account cluster (settings, notifications, your menu) now sits flush to
  the right edge.

### Easier AI provider setup

- Each AI provider now shows a **one-line description** in the "Add AI" picker
  so it's clear what each one is for (which are OpenAI-compatible, which run
  locally, relative cost/strengths).
- The **default model** field offers **curated model suggestions** as a
  dropdown, so you can pick a sensible model instantly — before you've even
  pasted a key. **DeepSeek** and **Hermes** are fully selectable.

### Reliability & security hardening (core)

A pass over the platform kernel fixed a batch of verified defects, each covered
by a new automated test:

- **Staff two-factor now fails *closed*.** If the second-factor check ever
  errored mid-sign-in, an enrolled staffer could previously slip through on the
  first factor alone — that gap is closed.
- **AI review panels are genuinely independent again** (a degraded provider no
  longer silently collapses several reviewers into one opinion).
- **Order status changes from the assistant** now follow the proper order
  lifecycle (and log each transition) instead of failing.
- Fixes to embeddings/semantic-search accuracy, AI provider failover, the
  DeepSeek/Hermes "configured" indicator, merchant email overrides, and the
  Packy provider endpoint.

---

## v0.4.4 — 2026-07-10

### A friendlier account menu

- The top-right account menu now shows **your name** instead of your email
  address (it falls back to email if you haven't set a name).
- Added **About Morpheus OS** and **Version & updates** shortcuts right in
  that menu, with the version you're running shown at a glance — one click
  to the full, explained changelog.

## v0.4.3 — 2026-07-10

### Consistent icons in the ad-channel dashboards

- The Google, Meta, TikTok, Pinterest, Microsoft, Snapchat and Reddit
  dashboards now use the same crisp icon set as the rest of the admin
  instead of emoji, so status markers render consistently everywhere.

## v0.4.2 — 2026-07-10

### Security hardening, order emails that actually send, and cleaner breadcrumbs

**Security**
- Closed four access holes: draft-order pages (including converting a draft
  into a real order), the promotions dashboard, a payment-intent lookup, and
  the agent GraphQL endpoint were reachable more broadly than intended —
  all now properly staff-/owner-scoped. Newsletter signup and support chat
  got rate limits.

**Order notifications that were silently broken**
- The **"your order shipped"** and **order-cancelled** emails, the
  **stock-reservation release on cancel**, and the **refund confirmation /
  affiliate clawback** all had templates and handlers but were never actually
  triggered — the underlying events weren't firing. They fire now, so those
  emails and side-effects work for the first time. (Reminder: there's still
  no dedicated "shipped with tracking" email — tracked as a follow-up.)

**Dashboard breadcrumbs**
- Breadcrumbs now follow where a page sits in the sidebar (e.g.
  "Dashboard › Multivendor › Vendors") instead of exposing internal routing
  ("Dashboard › Apps › Marketplace › Vendors").

**Under the hood**
- Restored the security-lint CI gate, fixed a flaky test, pinned a
  previously-transitive dependency, removed three unused ones, and
  de-branded a few generic-layer defaults so the platform reads neutrally
  for non-dot-books operators. Full suite 2,016 tests green.

## v0.4.1 — 2026-07-10

### Shipping rates now actually show at checkout, plus a deep decoupling pass

- **Fixed: configured shipping rates never appeared at checkout.** A broken
  internal call meant every checkout silently fell back to free "Standard
  delivery" regardless of the zones and rates you set up. Your configured
  rates (including live carrier quotes) now show; stores without matching
  zones keep the free-standard fallback.
- **Cleaner module boundaries across the platform** (invisible today,
  faster and safer changes tomorrow): checkout's payment picker, search
  ranking, "you might also like", per-visitor product ordering, the GDPR
  data export/erasure, and the login cart hand-off all flow through the
  platform event bus — so disabling a module now genuinely removes its
  behaviour everywhere.
- **One feed engine for all ad channels** — Google, Meta, Pinterest,
  Snapchat, TikTok and Microsoft product feeds now share a single
  resolver (verified byte-identical output), so feed fixes land once,
  for every channel.
- 28 new tests; full suite 2,008 green.

## v0.4.0 — 2026-07-10

### PayPal, a merchandising brain for every shelf, and a platform-wide quality pass

**Payments**

- **PayPal** — shoppers can now pay with PayPal at checkout. Enable it in
  Settings → Payments with your client ID + secret; checkout redirects to
  PayPal for approval and returns to the order confirmation. Refunds issued
  from the dashboard flow back through PayPal automatically, and webhooks
  keep order status in sync.
- **Apple Pay readiness** — the storefront now serves the Apple Pay domain
  verification file automatically, so enabling Apple Pay in Stripe "just
  works" with no file uploads.

**Dynamic merchandising (the Dynamics app, rebuilt)**

- **Take control of any shelf** — Dynamics can now control every product
  placeholder in the store (home hero, "New & notable", staff picks,
  product-list ordering, category & collection pages, page-builder
  sections) — not just its own carousels. One click per surface in
  Dashboard → Dynamics; disable the plugin and every surface reverts to
  the theme default.
- **Smart strategy** — a transparent AI blend of purchase probability
  (from your own analytics), 7-day trend, what the shopper is browsing
  right now, and freshness — with a guaranteed exploration slot so new
  products always get seen.
- **"Why is this product here?"** — every block has a live preview showing
  each product's score broken into bars (probability / trend / session /
  recency) plus Pinned and Exploring badges, and autopilot blocks can be
  previewed as any visitor segment.
- The announcement strip above the home hero is gone — the hero breathes.

**Quality & trust (platform-wide audit)**

- **Secrets are now write-only everywhere** — 14 settings fields (AI
  provider keys, Stripe secrets, Turnstile, ElevenLabs) no longer echo
  stored values back into the settings form.
- **Dashboard forms tell the truth** — invalid saves over AJAX (variants,
  coupons, customers, addresses, password) now surface the validation
  errors instead of a false "Saved".
- **Accessibility** — the home hero carousel dots meet WCAG 2.2 touch-target
  size and the shop filters are screen-reader labelled; the axe gate is
  green again.
- Under the hood: the full test suite (1,990 tests) and every CI gate is
  green; money amounts from carriers/GraphQL are precision-safe; duplicated
  helpers consolidated; 9 dead templates removed; the remaining
  architecture debt is mapped in `docs/plans/boundary-debt-2026-07.md`.

## v0.3.0 — 2026-07-10

### The analytics & intelligence wave — see what your store already knows

- **NPS dashboard** (Post-purchase → NPS) — the surveys you were already
  collecting finally add up: overall NPS with promoter/passive/detractor mix,
  response rate, a 12-week trend, per-product scores, and a recent-detractors
  feed so you can follow up while it still matters.
- **Subscription analytics** — committed MRR, recognized-MRR trend from paid
  invoices, churn rate, the trial→paid funnel, and a per-plan breakdown.
- **Customer segments (RFM)** — every customer is scored nightly on recency,
  frequency and monetary value and placed in a named segment (champions, loyal,
  at-risk, lost, new, potential). Segment changes fire an event your workflows
  can react to — e.g. a win-back campaign when someone slips to *at-risk*.
- **Marketing attribution & ROAS** — order revenue is split across the
  channels that touched the customer's journey under five attribution models
  (last-touch, first-touch, linear, time-decay, position-based), and combined
  with ad spend pulled from your connected Meta and Google accounts into a
  per-channel ROAS view.
- **Funnel drop-offs** — the conversion funnel now shows exactly where people
  leave (step-to-step drop-off table) and how this period compares to the last.
- **Overstock detection** — the stockout forecaster now also flags slow-moving
  and dead stock (90+ days of cover), lists it on the forecast page, and fires
  an event that can trigger a markdown or promo workflow.

### New app: Feature adoption
- An install-health score (0–100) on your dashboard home, plus an adoption
  matrix showing which of your installed apps are actually used (7/30/90 days)
  and which haven't been touched in 90 days — deprecation candidates. Tracking
  is aggregate-only: no per-event rows, no personal data.

### New app: Live commerce
- Schedule **live shopping events**: an embedded stream (YouTube Live or any
  HLS embed) with pinned, buyable products. Your storefront gets `/live/` and
  a per-event page that flips to a replay when you add a recording; the home
  page teases the next event automatically. Sales from an event are attributed
  through the new attribution pipeline.

## v0.2.28 — 2026-07-08

### New: an About page for your platform
- **Settings → About Morpheus** explains what Morpheus is, its three surfaces
  (storefront, dashboard, and Linda), and lists **every app installed on your
  store** — read live from the plugin registry, each with its version and on/off
  state. One clear map of everything running.

### A smoother, more consistent dashboard
- **Breadcrumbs are fixed** across the whole dashboard — pages that used to show
  the trail twice now show it once, and several edit screens gained proper page
  titles.
- **Dark-mode fixes** — the self-improvement and cohort-retention pages no longer
  render with light panels in dark mode; several tables and status badges moved to
  the standard styling.
- **Micro-animations** — dashboard cards and tiles ease in, tabs give hover
  feedback, and success moments get a subtle pop. All motion respects your
  operating system's "reduce motion" setting.
- Fixed a crash on the New / Edit workflow page.

### Storefront
- **Full-width layout** — the browse pages (home, shop, categories, search, and
  product pages) now stretch to fill the screen, and the book grid adds more
  columns on wide displays instead of enlarging the covers. Checkout and cart stay
  comfortably bounded for readability.
- Removed an empty **"Pairs with this"** section that could appear on product
  pages with nothing listed under it.

## v0.2.27 — 2026-07-03

### Linda learns (self-learning Release 1)
- **Memory recall is now semantic and question-aware.** Linda ranks her
  remembered facts against what you're asking *right now* — "where do my
  parcels leave from" surfaces "warehouse is in Berlin" even though they share
  no words. (Previously recall was recency-only, and the memory block was
  injected twice per turn — fixed, halving the token overhead.)
- **Linda now learns from her background Workers.** When a delegated job
  finishes, a short reflection pass judges the outcome, saves up to two
  durable lessons to her memory, and records the verdict on any learned skill
  the job used. A skill that keeps failing retires itself — and Linda
  remembers why, so she can tell you.
- **Tool gaps are tracked.** When a Worker clearly lacked a capability, the
  gap is remembered (`tool_gap.*`) — groundwork for Linda proposing her own
  new tools (propose-only, owner-approved) in an upcoming release.

### Linda's morning briefing (self-learning Release 2, opt-in)
- **Linda now works before you do.** Turn on Settings → General → *Linda's
  daily briefing* and every morning (06:00 UTC) a read-only agent reviews
  your last 24 hours — sales, errors, stock, reviews — and posts a short
  briefing on the dashboard home with up to three suggested actions. Each
  action is an "ask Linda" button that pre-fills the chat; nothing is ever
  executed without you. Distinct from Linda's Pulse (rule-based alert
  cards): the briefing is an open-ended, tool-grounded review.

### Linda writes her own tools — you hold the pen (self-learning Release 3)
- **Proposals queue.** Linda → Proposals (superuser only) lists every tool
  Linda drafted for herself: the source, the static safety scan, and the
  multi-model consensus verdicts side by side, with Approve / Reject / Run
  consensus review. Nothing executes and nothing touches the repo from
  drafting; approving records your decision, and code is only written — to
  a git branch, never main — when `MORPHEUS_SELF_UPDATE_ENABLED` is also
  set. Every decision is audited.
- **The flywheel.** Weekly, Linda turns capability gaps her Workers hit
  twice or more into drafted proposals in that queue — the platform now
  notices what it's missing and proposes the fix itself.
- **Evals harness.** `manage.py run_assistant_evals` scores Linda against
  20 golden tasks (tool grounding, write-gate discipline, no invented
  numbers), so every assistant change is measured against a baseline.

---

## v0.2.26 — 2026-07-02

### Privacy
- **GDPR/ePrivacy is now a single switch.** Settings → General → *GDPR / ePrivacy
  features* turns the compliance surfaces on or off in one place. When off (for
  stores outside GDPR jurisdiction — US-only, B2B), the cookie-consent banner is
  suppressed and the self-service data-export / account-erasure pages are
  disabled. Default **on**, so existing stores are unchanged.

---

## v0.2.25 — 2026-07-02

### Agent governance (enterprise Phase 1 — ADR 0027)
- **Protected agent tools now require explicit approval.** Tools that make
  sensitive writes (refunds, pricing, roles, translations…) can no longer be
  executed over the MCP admin API just because a token has the right *scope* —
  the merchant must grant that specific tool to that specific token under
  **Settings → Developer → MCP tokens → Approved protected tools**. Ungranted
  calls are refused. *(Tightening: an existing token that could previously fire
  a protected write now needs the tool ticked once.)*
- **Every agent action is audited.** Each executed MCP tool call, and every
  refusal, now writes to the core audit trail (who / what / arguments / result /
  duration) — the automated write surface is no longer invisible.
- **Per-token rate limits.** Each token has a tool-call budget per minute
  (default 120, adjustable), so a runaway or hostile agent can't exhaust the
  platform.
- **Agent order attribution now works.** When a verified shopping agent places
  an order, its id is recorded on the order (`order.metadata.agent_id`) — the
  manifest advertised this, but it was never actually wired until now.

---

## v0.2.24 — 2026-07-02

### Storefront
- **Letterpress decode, refined.** Hero titles and descriptions now animate as
  individual letters: each character "searches" in muted accent ink, then locks
  into place with a tiny settle pop — like type slugs snapping into a composing
  stick. Words wrap as units, so lines never break mid-word during the effect.
- **The hero headline is dynamic too** — it decodes once on page load. The old
  explainer paragraph under it (which described the widget rather than the
  books) is removed for a cleaner, more confident opening.
- **Friendlier micro-details.** Primary buttons lift gently on hover, and text
  selection uses the house ink-on-paper colors. All motion still honors
  `prefers-reduced-motion`.

---

## v0.2.23 — 2026-07-02

### Reliability & supply chain (enterprise Phase 0)
- **20 plugins' tests now actually run in CI.** They were pytest-style suites the
  Django test runner silently reported as "Ran 0 tests" — checkout_experience,
  subscriptions_plus, returns_portal, referrals and 16 more. A new CI step runs
  them (all 30 pass), and its glob auto-covers future plugins so the
  silently-never-run class can't recur.
- **Dependency CVE gate is now enforcing.** `pip-audit` was report-only; triaged
  clean (zero known CVEs), so any finding now blocks the merge.
- **Hash-pinned lockfile.** Dependencies floated on `>=` ranges; CI now installs
  from `requirements.lock.txt` (universal, `--require-hashes`), so CI tests the
  exact versions that would ship.
- **Webhook deliveries are idempotent.** A broker redelivery (worker
  crash/timeout after the POST) re-ran the delivery and double-POSTed the
  receiver; an already-delivered row is now skipped.

## v0.2.22 — 2026-07-02

### Storefront
- **Hero titles + descriptions "decode" on each slide.** As the home hero
  rotates through featured books, each book's title and description animate
  letter-by-letter — every character rapidly cycles through glyphs then locks
  into place (a "finding the right letter" reveal), including on first load.
  Framework-free (matches the vanilla dot_books theme), respects
  `prefers-reduced-motion` (settles instantly), is layout-contained (no shift),
  and never exposes the transient scramble to screen readers.

---

## v0.2.21 — 2026-07-02

### Observability (error logging is now one core system — ADR 0025)
- **All errors land in one place.** Celery task failures, REST + GraphQL API
  errors, and captured log records were being written to a *separate, simpler*
  `ErrorEvent` table in the observability plugin — invisible to the core error
  dashboard, the fingerprint dedup, and the self-improvement loop. They now all
  record into the core `core/errors` system, so every error is fingerprinted,
  deduped, request-correlated, and visible in one dashboard.
- **Three core→plugin boundary violations removed** (`core/brain/log_handler.py`,
  the Celery handler, and the assistant's `logs.*` tools no longer import a
  plugin for errors — boundary baseline 24 → 22). API errors now capture the
  real request (path/user/request_id) too.
- **Linda's log tools** (`logs.recent_errors`, `logs.search`) now read the
  unified core error log instead of the frozen plugin table, and surface the
  richer fields (exception class, level).
- New `core.errors.record_message()` for callers that only have a formatted
  string (no live exception). The plugin's `record_error` is now a thin
  forwarding shim into core. (Retiring the plugin's parallel table is a
  follow-up data migration.)

---

## v0.2.20 — 2026-07-02

### Reliability (enterprise-readiness Phase 1)
- **Domain events are delivered again.** The transactional-outbox publisher
  (`process_outbox`) existed but was scheduled on no Celery beat, so events
  written to the outbox accumulated undelivered and the at-least-once guarantee
  was silently broken. It now runs every minute.
- **Bounded retry on publish failure.** A transient NATS failure now keeps the
  event `PENDING` and retries on the next drain (new `attempts` counter),
  dead-lettering to `FAILED` only after 5 attempts — previously the first
  failure stranded the event permanently.

### CI hardening
- `manage.py check --deploy` is now an **enforcing** gate at ERROR level
  (was a no-op `--fail-level WARNING || true`).
- `mypy` (already configured, never run) now produces a **non-blocking baseline
  report** over the `core/` kernel in CI.

---

## v0.2.19 — 2026-07-01

### Dashboard UI
- **Help "?" tooltips now actually work.** The `context-help` component had no
  styling, so field help text rendered inline (cluttering the page). It's now a
  small **?** that reveals its text in a tidy tooltip on **hover, keyboard
  focus, or click/tap** — applied everywhere the "?" already appears (settings,
  products, orders, home, AI providers…).
- **Wider, standardised page width.** The dashboard content area was capped at
  1280px and most pages re-capped themselves *narrower* still (settings at
  896px, order detail at 1024px), leaving big empty margins. The global cap is
  now 1536px (`max-w-screen-2xl`) and the working pages (home, lists, settings,
  analytics, product/order detail) drop their own caps to fill it — one
  consistent width. Focused single-action forms (refund, fulfil, address, new
  order) intentionally stay narrow for readability.

---

## v0.2.18 — 2026-07-01

### Plugins / modularity (ADR 0023)
- **Disabling a plugin now reliably removes its dashboard/storefront surfaces.**
  Fixed a class of bug where a disabled plugin's contributed cards, KPIs, and
  feed items could keep rendering: the hook bus now skips any handler owned by a
  disabled plugin (previously `deactivate()` left `ready()`-wired hooks in
  place, so they kept firing). This makes **every** `register_hook`-based
  contribution disable-safe at once.
- **Book Product's "Book details" card** on the product editor was hard-wired
  into the dashboard (so it showed even when book_product was disabled). It now
  contributes through the `PRODUCT_FORM_CARDS` / `PRODUCT_FORM_SAVED` hooks like
  every other product-form card, so it appears only while the plugin is enabled.

---

## v0.2.17 — 2026-07-01

### Assistant
- **Linda's per-page helper is now dismissible per page.** The card's control is
  a **✕** that hides Linda *on that specific page* — it stays gone there on
  reload, but still appears on pages you haven't dismissed (replacing the old
  global Hide/Show toggle). Dismissing a page also skips its AI call entirely.
  The master on/off switch remains **Settings → General → AI-assisted tips &
  help** (`ai_page_help`).

---

## v0.2.16 — 2026-07-01

### Localization
- **Multi-language storefront URLs (opt-in).** The storefront can now serve each
  language on its own URL: the **core language** (Settings → General) stays at
  the root (`/product`), every other enabled language gets a prefix (`/fr/…`,
  `/sr/…`), with `reverse()` keeping the prefix as visitors browse. A **language
  switcher** appears in the footer once more than one language is enabled.
  Enable languages per environment with `MORPHEUS_LANGUAGES="en,fr,sr"` (default
  is the core language alone — no change until you opt in). Dashboard + API stay
  unprefixed. Per-language `hreflang` is the next step.

---

## v0.2.15 — 2026-07-01

### Localization
- **Translations are now a programmable API** — external translators and
  translation tools can read/write translations over **MCP and GraphQL**, not
  just the dashboard. New scopes `i18n.read` / `i18n.write` gate the access.
  - MCP tools: `i18n.languages`, `i18n.get_translations`, `i18n.set_translation`
    (any object, addressed by `content_type` + `object_id`).
  - GraphQL: `enabledLanguages`, `translations(...)` queries + a
    `setTranslation(...)` mutation. The same bearer token works from either.

---

## v0.2.14 — 2026-07-01

### SEO
- **Category & collection pages now advertise a price range** in their
  structured data (schema.org `AggregateOffer` — e.g. "from $5–$30, 240 items").
  Google and AI Overviews reward this on listing pages, improving how
  categories surface in rich results and AI answers. Builds on the existing
  `CollectionPage`/`ItemList` JSON-LD; a reusable `aggregate_offer()` helper is
  available for variant ProductGroups next.

---

## v0.2.13 — 2026-06-30

### Updates
- **Crash-safe one-click update.** The **Settings → Updates** page now always
  shows an **Update now** button when a version is available. Applying is
  hardened against bad updates: it **backs up**, then **boot-probes the new
  code in a fresh process before migrating** (so a non-bootable update reverts
  with the database untouched), and **refuses updates that change dependencies**
  (those need an image rebuild — avoids the "imports a package that isn't
  installed" crash). Any failure auto-rolls-back to the prior version.

---

## v0.2.12 — 2026-06-30

### Updates
- **Automatic "update available" check.** Morpheus now checks the upstream repo
  once a day and, when a newer version is available, surfaces an **Update
  available** item in the dashboard activity feed linking to **Settings →
  Updates** — so you know to update without manually checking. The check is
  cached (no per-page network cost) and fails silently if git/network is
  unavailable. Applying updates stays opt-in (`MORPHEUS_SELF_UPDATE_ENABLED`)
  and CLI/dashboard-driven as before.

---

## v0.2.11 — 2026-06-30

### AI providers
- **AI providers panel is now a connection manager.** Instead of one long form
  listing every possible provider, the panel shows **only the providers you've
  connected**. An **"Add AI"** button opens a picker of the remaining provider
  templates; connect one and it joins the list (and leaves the picker). Each
  connected provider can be **disconnected** — clearing its key and, if it was
  the active provider, reassigning the active one automatically.
- **DeepSeek is now a supported provider** (OpenAI-compatible; `deepseek-chat` /
  `deepseek-reasoner`). Connect it under Settings → AI providers.
- **Fixed: selecting apikey.fun reported "No AI provider selected."** apikey.fun
  was offered in settings but had no provider implementation; it now resolves
  and runs like any other provider.

### Dashboard
- **Icon set reverted to Remix Icon** for a consistent line-weight look across
  the dashboard.
- **Per-page Linda helper** — when *AI-assisted tips & help* is enabled
  (Settings), Linda explains each dashboard page and advises what to do next.

### Performance
- The active storefront channel is now resolved once per request, removing a
  duplicate lookup that ran on every page.

---

## v0.2.10 — 2026-06-28

### Morpheus Brain
- **New "Advisory" tab — a long-form AI briefing on your whole site.** Beyond the
  short prioritized recommendation list, the Brain now writes a comprehensive,
  readable advisory in prose: what's healthy, what needs attention, and the
  concrete improvements, patches and changes to make next — grounded in the live
  platform signals (errors, code quality, SEO/content, storefront performance,
  plugin health). It regenerates automatically once a day and on demand via
  **Regenerate briefing**, and degrades cleanly to a prompt when no AI provider
  is configured.

### Dashboard
- **Seamless navigation.** Moving between dashboard pages no longer flashes —
  the sidebar now does an in-place content swap (with a quick, intentional
  cross-fade) instead of a full reload, and a double-animation flicker on every
  page change was removed. Respects "reduce motion".

### Storefront
- **Nicer browse tiles.** The Genres / Topics / Authors index tiles got a visual
  pass — clearer hover, an affordance arrow, designed placeholders, focus rings.

### Fixes & hardening
- AI "Ask Linda" buttons now HTML-escape their values (defense-in-depth); a
  dashboard settings-load failure is now logged instead of silently masked; the
  nav cart-count is resolved in one query instead of two; and a book-product save
  error now surfaces in logs instead of being dropped under a false "Saved".

### Developer
- **Architecture guard-rails.** CI now blocks any *new* wrong-direction
  `core/ → plugins.installed` import (baseline-and-ratchet, so the debt can only
  shrink) and runs the plugin disable-test as its own gate.

## v0.2.9 — 2026-06-28

### Fixes
- **Restored the staff dashboard.** A recent change used the `get_guided_ux_mode`
  template tag in the dashboard base template without loading its library, which
  could 500 every dashboard page. Now loads `morph_dashboard`.
- **Added missing migrations** for the analytics-tracking, guided-UX, and
  dynamic-products grid models that had shipped without them (additive only —
  new columns/tables), so those features work in production and the migration
  gate is green again.
- **AI provider API keys are now write-only in settings.** The provider key shows
  as `********` and a blank/unchanged submit preserves the stored key instead of
  overwriting it — previously, saving AI settings without re-typing the key would
  have wiped it.

## v0.2.8 — 2026-06-25

### Security
- **Staff SSO (SAML 2.0 + OIDC), OFF by default.** New `staff_sso` plugin lets
  staff sign in through your identity provider (Okta, Entra/Azure AD, Google
  Workspace) via **OIDC** or **SAML**, configured at **Settings → Developer →
  Staff SSO** (issuer/client or IdP metadata, plus an email-domain allowlist and
  optional group claim). First sign-in just-in-time provisions the staff account;
  a "Sign in with SSO" button appears on the staff login page once configured.
  Crucially, **SSO does not bypass MFA** — an enrolled staffer is still required
  to pass their authenticator code, whether they came in by email-OTP, OIDC, or
  SAML. SAML assertions must be signed. Email-OTP stays as the break-glass path;
  disabling the plugin reverts sign-in to email-OTP exactly.
- **Fixed: dashboard settings panels echoed stored secrets in clear text.** The
  shared settings renderer ignored password fields, so saved secrets (API keys,
  the new SSO client secret, etc.) were rendered into the page as readable values.
  Secret fields are now **write-only** — masked, never pre-filled, and a blank
  submit preserves the stored value. Applies to every plugin's settings panel.

### Storefront
- **Admin "Edit" button on the storefront.** When you're signed in as staff, the
  top admin bar now shows an **Edit** link that deep-links to the dashboard editor
  for whatever you're viewing — product, **category** (a new category edit page),
  **collection**, **genre**, **topic**, or **CMS page**. Customers see nothing.

> **Operator note:** this release adds two native Python dependencies
> (`pyjwt[crypto]` for OIDC, `python3-saml`/`xmlsec` for SAML). They ship as
> prebuilt wheels, but the deploy image must reinstall `requirements.txt` on this
> release. Both SSO providers are inert until an IdP is configured.

---

## v0.2.7 — 2026-06-24

### Security
- **Staff two-factor authentication (MFA).** New `staff_mfa` plugin adds a TOTP
  second factor (authenticator apps — Google Authenticator, 1Password, Authy)
  on top of the existing email sign-in code for staff accounts. Self-service
  enrollment lives at **Settings → Two-factor authentication** (scan a QR,
  confirm a code, save one-time recovery codes). Lost your device? A recovery
  code gets you in; an admin can run `python manage.py reset_mfa <email>` as a
  break-glass (audited). **Enrolled** staff are always challenged at sign-in.
  Enforcement for *un*enrolled staff is **opt-in**: turn on **Require MFA for all
  staff** in **Settings → Developer → Staff two-factor** to prompt them to enroll
  at sign-in (a first-admin grace prevents locking the org out before anyone has
  enrolled; hard per-page gating lands in a follow-up). Email-OTP stays factor
  one and is unchanged; disabling the plugin reverts sign-in to single-factor
  exactly. Customers are unaffected.

### Agentic commerce
- **ACP (Agentic Commerce Protocol) — Phase 1, OFF by default.** New
  `agentic_checkout` plugin lets AI shopping agents discover products and build a
  checkout session against the platform — a discovery manifest at
  `/.well-known/acp.json`, an ACP product feed, and the `checkout_sessions`
  create/read/update/cancel endpoints (Bearer-scoped via `acp.checkout`), backed
  by the existing cart. Conformant to the real ACP `2026-04-17` spec. The payment
  path (Stripe Shared Payment Token) is **Phase 2** and intentionally returns
  "unsupported" until a merchant enrols — so nothing charges yet. Ships disabled;
  enable from Dashboard → Apps.

### Plugins
- **Abandoned-cart recovery is now one consent-checked drip — and the
  double-send is fixed.** Previously *two* recovery emails went out per abandoned
  cart (a core handler and a marketing task both fired). Consolidated into a
  single multi-step sequence owned by the `cart_abandonment` plugin: configurable
  send delays (default 1h / 24h / 72h), merchant-editable templates
  (**Settings → Notifications**), a marketing-consent check, and a guard that
  stops once the cart converts. Disabling the plugin now removes recovery email
  entirely.

### Fixes
- **Loyalty points no longer accrue to guest checkouts** (the guard compared
  against the wrong default, so guest orders could mint points with no account to
  hold them).
- **Digital downloads can't exceed their limit under a race** — the
  download-count claim is now atomic, closing a window where a rapid double-click
  could grant an extra download.
- **Webhooks dispatch only after the transaction commits** (and are suppressed on
  rollback), so a subscriber never sees an event for a change that didn't land.

### Developer
- **Supply-chain scanning:** weekly Dependabot PRs (grouped) plus a `pip-audit`
  CVE check in CI (advisory).

---

## v0.2.6 — 2026-06-21

### Plugins
- **Linda now reports the real product count.** Her `products.search` tool
  returned `count = page size` (capped at 20–50), so she'd say "there are ~40
  books" for an 859-product catalogue. It now returns `total` (the true number
  of matching products) alongside the sample, and a new **`products.count`** tool
  answers "how many products/books" exactly. Linda's prompt points at it.
- Retired the PDP **"Pairs with this / Goes well together"** recommendation block
  (cropped book covers; only rendered for the few products with co-purchase
  data). The recommendation service stays available for reuse.

---

## v0.2.5 — 2026-06-21

### Core
- **Morpheus Brain now actually sees application errors.** A fail-soft, loop-safe
  logging handler routes ERROR-level app logs into the error pipeline
  (`ErrorEvent` → error_log collector → `SiSignal`), so the Brain's **Errors tab**
  and AI analysis reflect real exceptions — completing the "analyze error logs"
  capability (previously those logs only hit the console).
- **Brain correctness fixes:** merchant insights are now fed to the AI digest
  (they were gathered + shown but never sent to the model); a transient AI-provider
  failure no longer pins a stale error banner for 24h (only successful analyses are
  cached); and the signal snapshot is cached ~90s (was ~18 DB queries on every page
  load), refreshed on demand when you click *Refresh analysis*.

---

## v0.2.4 — 2026-06-21

### Core
- **Fixed: CSP violation flood (~2,500/day).** The storefront Content-Security-
  Policy (report-only) didn't allow `cdn.ampproject.org`, which the webstories
  plugin's `<amp-story-player>` PDP embed loads (amp-story-player + amp-loader +
  v0). Added it to `script-src`/`style-src`, silencing the reports. (Report-only,
  so nothing was broken — just noise the self-improvement engine kept flagging.)
- **Fixed: false plugin-validation error on every boot.** `validate()` checked a
  plugin's `requires` only against other plugin names, so a `core.*` dependency
  (e.g. `ai_stylist` → `core.audit`) wrongly logged "not installed" even though
  the core app is always present. `core.*` deps now resolve against
  `INSTALLED_APPS`; the `ai_stylist`/`core.audit` boot error is gone.

---

## v0.2.3 — 2026-06-21

### Plugins
- **Fixed:** the *Version & updates* page rendered blank in production — it
  depended on a markdown library that isn't installed there. Replaced with a
  small built-in renderer (no external dependency), so the release notes now
  show. (If this page was empty for you, that's why.)
- Settings nav: **Morpheus Brain** and **Version & updates** are now pinned
  right under **General** instead of buried at the bottom of the settings list.

---

## v0.2.2 — 2026-06-21

### Core
- Plugin contract gains `enabled_by_default` — a plugin can ship
  **installed-but-OFF**, opting in from Dashboard → Apps (default stays on, so
  existing plugins are unchanged).

### Plugins
- **Booking marketplace** (new, **off by default**): a multivendor *services*
  marketplace alongside the product one. Vendors offer time-slot
  `BookableService`s with weekly availability; customers book a slot at
  `/bookings/`. Manage at Dashboard → Bookings. Enable it from Dashboard → Apps.

---

## v0.2.1 — 2026-06-21

### Storefront
- Author page: the author image now spans the full content width instead of a
  cramped 160px thumbnail.

---

## v0.2.0 — 2026-06-20

### Core
- **Morpheus Brain** is now a **core capability** (`core/brain/`), not an app —
  always on (the surface plugin is protected from disable). It continuously
  reads the platform's own signals (code-quality + error-log findings from the
  self-improvement immune system, plugin health, SEO/content audits, storefront
  Core Web Vitals) and uses your **configured AI provider** to synthesize a
  prioritized list of fixes, improvements, and feature ideas. Refreshes on a
  6-hour beat and on demand; degrades cleanly when no AI is configured.
- **More comprehensive error/warning logging** — `django.request`,
  `django.security`, `django.db.backends`, `celery`, and Python `warnings` now
  flow through the log stream the error-log collector + Brain read.

### Plugins
- **Morpheus Brain** surface (Settings → Morpheus Brain): tabbed console for the
  above (Overview, Plugins, Code, Errors, Content & SEO, Storefront,
  Improvements) with a one-click **Refresh analysis**.

---

## v0.1.0 — 2026-06-20

The current foundation release. Highlights since the platform came together:

### SEO & structured data (rich results)
- **One complete, valid Product** rich result per product page — offer with
  price, availability, shipping, return policy, `itemCondition`, and
  `priceValidUntil`, plus absolute `image`, `brand`, and review stars
  (`aggregateRating` + `review`) when reviews exist.
- **Google Book structured data** — Work → Edition → ReadAction, with `sameAs`
  (Open Library) + OCLC identifier so public-domain titles are reconcilable
  without fabricated ISBNs.
- **VideoObject** for product videos, and an enriched **Organization** graph
  (contact point + postal address) for the brand knowledge panel.
- **Rich-snippets editor** gained Book + enriched Article types.
- Fixed the AMP Web Story canonical error (stories are now standalone /
  self-canonical).

### Catalog & books
- **Identifier fields** (ISBN-13 / OCLC / Open Library work ID) on the product
  edit form, plus a bulk `backfill_book_identifiers` command that reconciles the
  catalog against Open Library with conservative title+author matching.

### Storefront
- Editorial homepage hero, bigger grid titles with first-sentence excerpts.

### Platform
- **Version & updates** page in Settings (this page), backed by this document.
- **Morpheus Brain** (Settings → Morpheus Brain) — a tabbed intelligence console
  that aggregates plugin health, code analysis & self-improvement, content &
  SEO, storefront Core Web Vitals, and improvement recommendations, read-only
  from the platform's own engines.
- **Book identifiers** — ISBN-13 / OCLC / Open Library fields on the product
  form, plus the `backfill_book_identifiers` bulk reconciliation command.

_Earlier engineering history (PR-level) lives in [`CHANGELOG.md`](../CHANGELOG.md)._
