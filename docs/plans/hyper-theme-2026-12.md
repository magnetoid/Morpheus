# Hyper theme (v0.229.0) — build plan

Release 2 of `quote-requests-and-hyper-theme-2026-12.md`. A storefront for a shop that sells
hyperbaric chambers by quote (hyper.aispona.com).

## Decisions

- **Start from Irving Survival**, the general-goods theme (60 templates, fewest book words). Copy
  it to `themes/library/hyper/`, keep its shared pages (account, cart, checkout, legal, journal)
  with Hyper's colours through the same CSS variable names, and rewrite what makes Hyper: `base.html`
  (header, footer, tokens), `home.html`, `product_list.html`, `_product_card.html`,
  `product_detail.html`, `about.html`, `contact.html`. Irving's own partials (calculator, readiness
  check, tool cards, book mega menus) are dropped.
- **Type:** the system sans stack (`ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto,
  "Helvetica Neue", Arial`), so the theme calls no font host and downloads nothing. Tabular figures
  for numbers.
- **Colours:** navy ink `#0B1B33`, white, cool grey surface `#F2F5F9`, one oxygen blue `#1F6FEB`
  (text on white `#1558C0`), rules `#D9E0EA`.
- **Specifications belong to the metafields app**, not the theme: `metafields/specs.py` reads a
  product's `specs` namespace in the order the rows were added (label = the row's description, else
  its key in words). The app contributes a "Specifications" table on `pdp_above_long_description`
  (every theme gets it while a product has specs) and answers `PRODUCT_CARD_META` with the first
  two as `specs`, which Hyper's card prints. Weight and size are added by the merchant as specs.
- **Theme settings** (each read by a template): `hero_headline`, `hero_subline`, `hero_image_url`,
  `fact_1_value`/`fact_1_label` … `fact_4_*` (an empty value hides the fact), `whatsapp_number`
  (empty hides it). Defaults say nothing about health.
- **No health claims** anywhere in the theme's copy: no "heal", "cure", "treat", "therapy for",
  "recovery from", "oxygen therapy benefits", "FDA". The copy speaks of chambers, pressure, use
  and buying.

## Tests

- Add `hyper` to every hard-coded theme list in the existing guards (checkout, payment-page CSP,
  breadcrumb, default variant, delivery estimate, withdrawal, return claims, receipt, pay link,
  sold-by-quote cards, brand images, category long description).
- `themes/test_hyper_theme.py`: no health-claim phrase and no book word in its templates; no
  external host in any `src`/`href` the theme writes; home, product list and product page render;
  a product sold by quote shows "Price on request" and the quote form; the facts band hides an empty
  fact; the WhatsApp link appears only when set.
- `metafields/tests/test_specs.py`: table in added order, labels, empty = no block, card meta first two,
  app off = nothing.

## Not in this release

Activating `hyper` on hyper.aispona.com, its products, photos, logo and pages (the owner's yes and
the merchant's content).
