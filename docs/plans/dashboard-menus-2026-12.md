# Dashboard menus that never overlap, and a lightly polished sidebar (2026-12)

Owner, 2026-12-04: "i just need slightly to be better designed, some of menus are overlaping".
Approved: the overlap fixes plus a light sidebar polish; no redesign.

## What was found (local dashboard, desktop 1100–1440 px and a 375 px phone)

- Five dropdowns, four pieces of code: the account menu (`base.html`, its own toggle on
  `style.display`), the generic `[data-dropdown]` binder in `base.html` (bell, row actions, order
  actions, date range; bound once at page load), a second binder in `dashboard.js` that rebinds after
  an htmx swap (does not close the others, adds a document listener per bind), `bell.js`, and the
  products list's Columns menu (a `<details>`). Each toggle stops the click, so opening one menu
  leaves every other open: notifications, the account menu and Columns were on screen together.
- Columns never closes on an outside click or Escape; no dropdown closes on Escape.
- A menu near the bottom runs off the window; Linda's floating button (z-index 60) sits above menus
  (z-index 50) and over the last rows and row actions of every list.
- The account menu wraps "Version & updates" onto two lines.
- Phone: the drawer's close button peeks in at the left edge while the drawer is shut.
- Collapsed sidebar: icons carry no visible name.

## Approaches

1. Overlap fixes only. Smallest; leaves the sidebar's look as it is.
2. **Overlap fixes + light sidebar polish (chosen).** What the owner asked for: "slightly" better.
3. A redesign (new layout, flyouts, search in the sidebar). More than was asked.

## Design

- **One menu controller** in `dashboard.js` (`Morph.menus`) for every menu: `[data-dropdown]`
  (toggle `[data-dropdown-toggle]`, panel `.dropdown-menu`). The account menu, Columns on the products
  list and Install in the Apps catalogue (the last two were `<details>`) moved onto the same attributes.
  - Each panel becomes a popover (`popover="auto"`): one open at a time; an outside click, Escape and
    an htmx navigation close it, and it sits in the top layer. `aria-expanded` follows.
  - Menus in content an htmx navigation swaps in are bound from `document` (htmx hands over the old,
    detached element).
  - Placed inside the window: a panel that would cross the bottom edge opens upward, one that would
    cross the right or left edge is shifted in, and one taller than the room is capped and scrolls.
  - The two old binders and the account menu's own toggle go; `bell.js` keeps loading its list when
    the menu opens, but opening and closing are the controller's.
- **Layers:** menus above Linda's button; the page body gets bottom room so the button never covers
  the last row.
- **Account menu** wide enough for its longest line.
- **Sidebar polish** (CSS in `base.html`, one token list, both modes):
  - a section's pages hang off a thin guide line, a little more spacing between rows;
  - the current page gets the active colour and a marker on the guide line;
  - the header keeps the mark, "Morpheus" and the release-stage pill; the version chip goes (it is in
    the account menu);
  - collapsed: each icon shows its name on hover and keyboard focus.
- **Phone:** the drawer is its full 18rem, so the close button stays inside it and never shows while
  it is shut; it sits above its backdrop (Tailwind's `z-50` had put it under, so a tap on a link closed
  it); Linda's button hides while it is open.

## Not in this change

Speed (the repeated store-settings reads, the full shell on each boosted click): measured, left for
a later change. Flyout sub-menus in the collapsed sidebar.

## Checks

- A test that every dashboard template's menu uses the shared attributes (no `onclick` toggles, no
  second binder), extending `admin_dashboard/tests/`.
- In the browser, light and dark, at 1440, 1100 and 375 px: open each menu after another, Escape,
  outside click, after an in-app navigation, near the bottom edge; the drawer; the collapsed rail.
