# Dashboard reorganisation: fewer menu sections, a home page for today's work, a clearer look (Dec 2026)

## Context

The owner looked at the dashboard and said its structure and interface design are not good and must
be reorganised (2026-12-27). Asked what bothers most, the answers were: **too many items in the
menu**, **the home page**, and **the look: small and grey**. Chosen direction: a menu **by job, 6–7
sections** with sub-pages shown only as tabs on the page, and a **new visual layer** over the same
code structure (not a rebuild of the shell).

What I saw on the live dashboard (Hyper) and in the code:

- The sidebar holds 12 sections and 90+ fold-out links (Sales channels 16, Linda 10, Marketing 8).
  The same links repeat as the tab strip above every page, and lists add status tabs under that.
- Home opens with "Ask Linda", eight equal tiles, an AI-keys warning and an "AI & agents" panel.
  Nothing says what needs doing today; tiles link nowhere; sales and visits are counted over
  different days (UTC "today", not the store's).
- Body text is 14px, most labels 12–13px, borders at 1.26:1 contrast, one card style for
  everything, four equal buttons in a page head. Nothing on a page reads as the main thing.

A six-angle code review (checked a second time) confirmed about thirty more defects in daily use
(order flow, lists, phone, alerts). They are listed at the end as later releases; this plan builds
the three things the owner chose first.

Supersedes the earlier roadmap in this file (R1–R16 are live; R17–R22 stay in
`docs/plans/completion-roadmap-2026-12.md`).

## Release 1 — the menu by job (v0.244.0)

**Seven sections plus Settings.** Linda leaves the menu (her button and the top-bar entry stay).

| New section | Holds (today's sections) | Second-level groups on the page |
|---|---|---|
| Home | home | none |
| Orders | orders | Orders · Drafts & quotes · Returns |
| Products | products, vendors | Catalogue · Inventory · Price lists · Vendors |
| Customers | customers, crm | People · Inbox & chat · Leads & pipeline |
| Marketing | marketing, channels, seo, affiliates | Discounts · Campaigns · Sales channels · SEO · Affiliates |
| Content | content | none |
| Analytics | analytics | Sales · Traffic · Reports |

How, in `plugins/installed/admin_dashboard/navigation.py`:

- `SECTIONS` shrinks to the seven. A new `SECTION_MERGES = {'crm': ('customers', 'Inbox & chat'),
  'channels': ('marketing', 'Sales channels'), 'seo': ('marketing', 'SEO'),
  'affiliates': ('marketing', 'Affiliates'), 'vendors': ('products', 'Vendors')}` is applied in
  `tabs()` where a `Tab` is built from a `DashboardPage` (line ~336–358): the tab takes the new
  section and, when it names no group of its own, the merge's group. `main_section_key()` resolves
  through it, so **no app changes its `DashboardPage(section=…)`** and an out-of-tree app keeps working.
- `build()` stops filling `children` (`sidebar_children` is deleted with its template loop in
  `base.html`): the sidebar is seven links and Settings. `tab_strip()` already returns two levels
  (`strip`, `subtabs`); the first level becomes the groups above, the second the pages of the
  open group. A section with one group shows one row.
- The `ai` section stays a section for routing and tabs (Linda's pages keep their strip) but gets
  `listed=False`, a new `NavSection` field the sidebar loop reads.
- Badges: the section badge already sums its tabs' badges; a group shows its own sum.
- Breadcrumbs (`context_processors.page_trail`) read the same `Location`, so they follow.
- Linda's `dashboard.navigate`-style tools and Cmd+K read `tabs()`; nothing else to change.

Tests: update `tests/test_navigation.py`, `test_structure.py`, `test_breadcrumbs.py`; new
`test_menu_by_job.py` (seven links, no fold-outs, every page of a merged section reachable in two
clicks, an app that is off removes its group, a merged section's old URL still locates). Help
guides link by marker, so they need no edit; `release_notes/tests/test_help_*` must stay green.

## Release 2 — a home page for today's work (v0.245.0)

Order on the page: **Today** → four numbers → sales chart and recent orders → setup checklist
(until done) → Linda's panels, folded.

- **New hook `DASHBOARD_TODAY`** (`core/hooks.py`), collected in `views_split/home.py` like
  `DASHBOARD_KPIS`. An item is `{key, label, count, url, tone, capability}`; an item with count 0
  is not shown. Owners answer with `self.register_hook` (so a switched-off app's row leaves):
  orders (to ship, unpaid past the deadline, paid after cancel), returns_portal (returns and
  withdrawals waiting), crm (unread mail, open chats), quote_requests (new requests), inventory
  (out of stock, low stock), reviews (waiting for approval), webhooks_ui and core.emails (failed
  deliveries), shipping (unconfirmed labels). Each `url` is the filtered list.
- Lists learn the filters those links need: `orders_list` gets `?fulfilment=unshipped` and
  `?payment=…` (today it reads only `status`, `awaiting_payment`, `q`); Stock already has Low / Out.
- Tiles: four (Sales, Orders, Average order, Visits), each a link to its report, all counted on
  the store's clock through `orders.reports` and `analytics.services.day_bounds` (today
  `_shared.py:164` uses the UTC date). "Average order" gets the comparison Analytics already
  computes. Active products, AI referrals and Install health move to their own pages.
- The AI-keys banner becomes a setup step (`DASHBOARD_SETUP_STEPS`, ai_assistant's subscriber);
  payments, shipping rates, tax, store details and logo get steps from their owners (D12).
- "Ask Linda", "AI & agents" and Pulse go below, in one folded card; unread insights are loaded
  with a LIMIT (today every unread row is read to show nine).
- Linda: `store.today` (read, `system.read`) returns the same items, so the tool and the page
  cannot disagree.

Tests: extend `tests/test_home_modular.py`; new `test_home_today.py` (each owner's handler called
directly with rows; a zero count hides; every `url` answers 200 and lists what was counted; an
app off removes its row; store-clock boundaries).

## Release 3 — the look (v0.246.0)

One visual layer, in the files that already hold it: `static/admin_dashboard/shell-tokens.css`,
`shell.css`, the token list in `templates/admin_dashboard/base.html`, `motion.css`. No per-page
restyling; the Tailwind build is re-run only if a class is added.

- **Size.** Root 14px → 15px (everything is in rem, so the whole panel scales); inputs and
  buttons 36px high with 16px text on phones (iOS zooms below that); table rows 44px.
- **Hierarchy.** Page title 1.5rem / 650, section headings 1rem / 600, one text colour for
  secondary text that passes 4.5:1 on both surfaces (`--text-subtle` is 4.12:1 on `--bg`),
  field borders at 3:1 (`--border-strong`).
- **Page head pattern.** One partial, `admin_dashboard/_page_head.html`: title, one-line
  description, **one** primary button, the rest in a "More" menu (`data-dropdown`). Applied first
  to Orders, Products, Customers, Home and the settings pages; other pages keep working unchanged.
- **Surfaces.** Page background a step darker than cards, cards with a 1px border and no shadow,
  the primary action in the store's accent colour (a new `--accent` pair, default the current
  near-black so nothing changes until chosen), status pills with fixed tones.
- **Sidebar.** 232px, 40px rows, a filled active row, section icons at 18px.
- Both modes come from the one `light-dark()` list (`tests/test_theme_contract.py`).

Before code: two static mock-ups of Home and the Products list (old beside new) for the owner to
pick from, shown in the browser. The release builds the chosen one.

Tests: `test_theme_contract.py`, `test_page_width.py`, `test_tailwind_build.py`, a contrast test
that computes the token pairs, and the browser checkout job is untouched (storefront only).

## Later releases, from the confirmed findings (owner picks the order)

- **Orders in fewer clicks:** a "To ship" queue with bulk fulfil, one button from paid to parcel,
  refund dialog pre-filled with what is refundable, customer link and previous/next on the order page.
- **One list component** (search, filters, sort, pages, bulk over all matches, saved views, the
  list remembers where you were); migrate Orders, Products, Customers, then app pages (D2, D3).
- **Phone:** stacked rows for the three main lists, tap targets, drawer and focus fixes.
- **Messages and alerts:** bell kinds for failures a merchant must act on, a daily summary email
  without AI, plain error texts.
- **Inbox and chat:** live refresh, last message in the list, the customer's orders beside the thread.
- **Stock:** inline edit by difference, counts on tabs, editable reorder level.

## Files

- `plugins/installed/admin_dashboard/navigation.py`, `templates/admin_dashboard/base.html`,
  `templates/admin_dashboard/home.html`, `views_split/home.py`, `views_split/_shared.py`,
  `views_split/orders.py`, new `templates/admin_dashboard/_page_head.html`,
  `static/admin_dashboard/shell-tokens.css`, `shell.css`.
- `core/hooks.py` (`DASHBOARD_TODAY`), one small `dashboard.py`/`app.py` handler in each owning app.
- `CLAUDE.md` (the "one taxonomy" convention changes: seven sections, no fold-outs, two tab
  levels), each touched app's `help.md`, `docs/RELEASE_NOTES.md` via `manage.py release`.

## Verification

- Each release: new tests fail first; then admin_dashboard, core, release_notes and every touched
  app locally; full suite in CI. `ruff`, `manage.py check`, the four ratchet scripts,
  `release --check`, templates compiled with `get_template()`.
- Seen in the browser on a local server (`preview_start`) with seeded data: every section, a
  merged section's groups, a phone width, light and dark; screenshots shared before the PR.
- A PR per release; merge only on the owner's yes; then all seven stores, and a look at the live
  Hyper dashboard.
