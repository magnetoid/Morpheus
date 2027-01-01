"""The dashboard's look: one main action in near-black, a dark bar over a grey page with
white cards (v0.254.0), readable sizes, one head and one toolbar pattern for the lists,
and a home page that puts what waits beside how the store is doing (v0.246.0).

The owner's words were "small and grey": 14px text, borders nobody could see and
four equal buttons in every page head. These guards hold what replaced them.
"""

# ruff: noqa: PLC0415
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.test import SimpleTestCase, TestCase
from djmoney.money import Money

from plugins.installed.admin_dashboard.tests._shell import shell_source
from plugins.installed.admin_dashboard.views_split._shared import DateRange

_STATIC = Path(__file__).resolve().parents[1] / 'static/admin_dashboard'


def _tokens() -> dict[str, tuple[str, str]]:
    """Every colour token as (light, dark)."""
    found = re.findall(
        r'(--[a-z0-9-]+):\s*light-dark\((#[0-9a-fA-F]{3,6}),\s*(#[0-9a-fA-F]{3,6})\)',
        shell_source(),
    )
    return {name: (light, dark) for name, light, dark in found}


def _luminance(colour: str) -> float:
    colour = colour.lstrip('#')
    if len(colour) == 3:  # noqa: PLR2004 — the short form of a hex colour
        colour = ''.join(c * 2 for c in colour)
    parts = [int(colour[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [p / 12.92 if p <= 0.03928 else ((p + 0.055) / 1.055) ** 2.4 for p in parts]  # noqa: PLR2004
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast(a: str, b: str) -> float:
    la, lb = _luminance(a), _luminance(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


#: (what is drawn, what it is drawn on, the least contrast it needs).
_TEXT = 4.5
_EDGE = 3.0
_PAIRS = (
    ('--text', '--surface', _TEXT),
    ('--text', '--bg', _TEXT),
    ('--text', '--sidebar-bg', _TEXT),
    ('--text-muted', '--surface', _TEXT),
    ('--text-muted', '--surface-2', _TEXT),
    ('--text-muted', '--sidebar-bg', _TEXT),
    ('--text-subtle', '--surface', _TEXT),
    ('--text-subtle', '--bg', _TEXT),
    ('--primary-fg', '--primary', _TEXT),
    ('--brand-fg', '--brand', _TEXT),
    ('--brand', '--surface', _TEXT),
    ('--brand', '--brand-soft', _TEXT),
    ('--brand', '--nav-active-bg', _TEXT),
    ('--accent', '--surface', _TEXT),
    ('--accent', '--bg', _TEXT),
    ('--text-muted', '--bg', _TEXT),
    ('--danger', '--bg', _TEXT),
    ('--warn', '--bg', _TEXT),
    ('--success', '--success-bg', _TEXT),
    ('--warn', '--warn-bg', _TEXT),
    ('--danger', '--danger-bg', _TEXT),
    ('--danger', '--surface', _TEXT),
    ('--border-strong', '--surface', _EDGE),
    ('--chart-bar', '--surface', _EDGE),
)


class ColourTests(SimpleTestCase):
    def test_text_and_edges_can_be_read_in_both_modes(self):
        tokens = _tokens()
        for front, back, least in _PAIRS:
            self.assertIn(front, tokens)
            self.assertIn(back, tokens)
            for mode in (0, 1):
                got = _contrast(tokens[front][mode], tokens[back][mode])
                self.assertGreaterEqual(
                    got, least, f'{front} on {back}, {"light" if mode == 0 else "dark"}: {got:.2f}'
                )

    def test_the_main_action_is_near_black_and_a_link_is_not(self):
        # One filled button a page; a link inside text has a colour of its own.
        tokens = _tokens()
        for mode in (0, 1):
            self.assertEqual(tokens['--primary'][mode], tokens['--brand'][mode])
            self.assertNotEqual(tokens['--accent'][mode], tokens['--text'][mode])

    def test_a_card_stands_out_from_the_page(self):
        # White on grey in light mode, a step lighter in dark, and an edge in both.
        tokens = _tokens()
        for mode in (0, 1):
            self.assertNotEqual(tokens['--bg'][mode], tokens['--surface'][mode])
        self.assertRegex(shell_source(), r'\.card \{[^}]*border: 1px solid var\(--border\)')


class TopBarTests(TestCase):
    """The bar runs over the whole window, dark in both modes."""

    def setUp(self):
        self.client.force_login(
            get_user_model().objects.create_user(
                username='top', email='top@x.test', password='x', is_staff=True, is_superuser=True
            )
        )

    def test_the_name_and_the_tools_share_the_bar(self):
        html = self.client.get('/dashboard/').content.decode()
        bar = re.search(r'<header class="topbar .*?</header>', html, flags=re.S).group(0)
        self.assertIn('class="topbar__brand', bar)
        self.assertIn('id="sidebar-toggle"', bar)
        self.assertIn('id="palette-open"', bar)
        # On a phone the drawer carries the name, so the bar's own is for wide screens.
        css = shell_source()
        self.assertIn('.topbar__brand { display: none;', css)
        self.assertIn('.topbar__brand { display: flex; width:', css)

    def test_the_bar_is_dark_and_its_menus_are_not(self):
        css = shell_source()
        # Every token in the bar reads its dark value; a menu opened from it follows the page.
        self.assertRegex(css, r'\.topbar \{[^}]*color-scheme: dark')
        self.assertIn('.topbar .dropdown-menu { color-scheme: light dark;', css)
        self.assertIn(
            ':root[data-theme="light"] .topbar .dropdown-menu { color-scheme: light;', css
        )
        self.assertIn(':root[data-theme="dark"] .topbar .dropdown-menu { color-scheme: dark;', css)

    def test_the_menu_starts_under_the_bar(self):
        css = shell_source()
        self.assertRegex(css, r'#sidebar \{ position: sticky; top: var\(--dash-topbar-h\);')
        self.assertIn('height: calc(100dvh - var(--dash-topbar-h))', css)


class SizeTests(SimpleTestCase):
    def test_the_whole_panel_is_sized_from_one_line(self):
        css = shell_source()
        self.assertRegex(css, r'html \{ font-size: 100%; --air: [\d.]+; \}')
        # Nothing in the shell sizes body text in pixels again.
        self.assertNotRegex(css, r'body \{[^}]*font-size:\s*\d+px')

    def test_one_number_sets_the_space_between_things(self):
        # The shell's own parts and every app's Tailwind classes read the same `--air`, so
        # a card in one app never sits closer than a card in the next.
        css = shell_source()
        for rule in (
            r'\.card-padded \{ padding: calc\([\d.]+rem \* var\(--air\)\)',
            r'\.home-grid \{[^}]*gap: calc\(1rem \* var\(--air\)\)',
            r'table\.morph-table td \{ padding:calc\([\d.]+rem \* var\(--air\)\)',
        ):
            with self.subTest(rule=rule):
                self.assertRegex(css, rule)
        built = finders.find('admin_dashboard/tailwind.css')
        utilities = Path(built).read_text(encoding='utf-8')
        self.assertIn('.gap-4{gap:calc(1rem*var(--air, 1))}', utilities)
        self.assertIn('.p-4{padding:calc(1rem*var(--air, 1))}', utilities)
        # A label stays with its field.
        self.assertIn('.mb-1{margin-bottom:.25rem}', utilities)

    def test_no_type_in_the_shell_is_too_small_to_read(self):
        sizes = [float(x) for x in re.findall(r'font-size:\s*(\d*\.\d+)rem', shell_source())]
        self.assertGreater(len(sizes), 40)
        self.assertEqual([x for x in sizes if x < 0.72], [])

    def test_a_field_does_not_zoom_the_page_on_a_phone(self):
        # iOS zooms into a field whose text is under 16px. The element in the
        # selector outweighs a text-xs or text-sm on the same field: Tailwind's
        # utilities load last and win a tie with the shell's own sheet.
        self.assertRegex(
            shell_source(),
            r'@media \(max-width: 639px\) \{ :is\(input, select, textarea\)\.input \{ font-size: 16px;',
        )

    def test_the_phone_rules_share_one_breakpoint(self):
        # 640px is where Tailwind's sm: begins; a phone rule that also held at
        # exactly 640 applied together with the desktop utilities.
        self.assertNotIn('max-width: 640px', shell_source())


class FocusTests(SimpleTestCase):
    """A new edge drawn as a box-shadow must not replace the focus ring, which is
    a box-shadow too (the shell's one :focus-visible rule sets outline: none)."""

    def test_the_page_you_are_on_keeps_its_focus_ring_in_the_menu(self):
        # The row's edge is drawn by its ::before (which a page change slides to the next
        # section), so nothing on the link itself competes with the shell's ring.
        css = shell_source()
        own = re.search(r'\.nav-link\.active \{([^}]*)\}', css).group(1)
        self.assertNotIn('box-shadow', own)
        self.assertNotIn('outline', own)
        self.assertRegex(css, r'\.nav-link\.active::before \{[^}]*box-shadow')

    def test_a_button_in_the_top_bar_keeps_its_focus_ring(self):
        # `.topbar > .btn` weighs as much as the shell's focus rule and comes after it, so a
        # box-shadow there took the ring away. `:where()` weighs nothing.
        css = shell_source()
        self.assertIn(':where(.topbar, .topbar > [data-dropdown]) > .btn {', css)
        heavy = [line for line in css.splitlines() if line.strip().startswith('.topbar')]
        self.assertGreater(len(heavy), 4)
        self.assertEqual([line for line in heavy if 'box-shadow' in line], [])

    def test_a_section_tabs_ring_is_drawn_inside_the_row_that_clips(self):
        css = shell_source()
        self.assertIn('.hub-tabs__row.is-fitted { overflow: hidden; }', css)
        self.assertRegex(css, r'\.hub-tab:focus-visible \{ box-shadow: inset ')


class SectionTabTests(TestCase):
    def setUp(self):
        self.client.force_login(
            get_user_model().objects.create_user(
                username='look', email='look@x.test', password='x', is_staff=True, is_superuser=True
            )
        )

    def test_tabs_that_do_not_fit_have_a_more_menu_to_go_to(self):
        html = self.client.get('/dashboard/marketing/').content.decode()
        row = re.search(r'<div class="hub-tabs__row">.*?</nav>', html, flags=re.S).group(0)
        order = [int(i) for i in re.findall(r'class="hub-tab[^"]*"|data-i="(\d+)"', row) if i]
        self.assertEqual(order, list(range(len(order))))
        self.assertGreater(len(order), 3)
        # The shared menu controller opens it (Morph.menus), so it is a data-dropdown.
        self.assertRegex(row, r'<div class="hub-tabs__more" data-dropdown hidden>')
        script = (_STATIC / 'dashboard.js').read_text(encoding='utf-8')
        self.assertIn('Morph.tabs', script)
        # A page opened from the menu, or restored by Back, is fitted too.
        self.assertGreaterEqual(script.count('Morph.tabs.init();'), 2)
        self.assertIn('row._morphTabs', script)
        # Without popovers the menu could not open: those browsers keep the scrolling row.
        self.assertIn('if (!Morph.menus.supported) return;', script)
        self.assertIn('supported: supported', script)
        # A row that already fits is left alone, so a focused tab keeps the focus.
        self.assertIn('focused.focus({ preventScroll: true })', script)


class DateRangeTests(SimpleTestCase):
    def _range(self, first: date, last: date) -> DateRange:
        tz = ZoneInfo('UTC')
        start = datetime.combine(first, datetime.min.time(), tzinfo=tz)
        end = datetime.combine(last + timedelta(days=1), datetime.min.time(), tzinfo=tz)
        return DateRange(start, end, start, start, '', '', (last - first).days + 1)

    def test_the_days_read_as_a_person_writes_them(self):
        year = datetime.now(ZoneInfo('UTC')).year
        self.assertEqual(self._range(date(year, 3, 9), date(year, 3, 9)).span, '9 Mar')
        self.assertEqual(self._range(date(year, 3, 3), date(year, 3, 9)).span, '3–9 Mar')
        self.assertEqual(self._range(date(year, 2, 27), date(year, 3, 9)).span, '27 Feb – 9 Mar')
        self.assertEqual(
            self._range(date(2000, 1, 1), date(year, 3, 9)).span, f'1 Jan 2000 – 9 Mar {year}'
        )
        self.assertEqual(self._range(date(2020, 3, 3), date(2020, 3, 9)).span, '3–9 Mar 2020')

    def test_what_a_change_is_measured_against(self):
        self.assertEqual(self._range(date(2026, 3, 9), date(2026, 3, 9)).before, 'the day before')
        self.assertEqual(
            self._range(date(2026, 3, 3), date(2026, 3, 9)).before, 'the 7 days before'
        )

    def test_today_so_far_is_set_against_as_many_hours(self):
        # "Today" compares the hours since midnight with as many before it.
        tz = ZoneInfo('UTC')
        start = datetime(2026, 3, 9, tzinfo=tz)
        day = DateRange(start, start + timedelta(hours=5), start, start, 'today', 'Today', 1)
        self.assertEqual(day.before, 'the 5 hours before')
        self.assertEqual(
            DateRange(start, start + timedelta(minutes=20), start, start, 'today', '', 1).before,
            'the hour before',
        )


class HomeLayoutTests(TestCase):
    def setUp(self):
        self.client.force_login(
            get_user_model().objects.create_user(
                username='home', email='home@x.test', password='x', is_staff=True, is_superuser=True
            )
        )

    def _order(self, **fields):
        from plugins.installed.catalog.models import Product
        from plugins.installed.orders.models import Order, OrderItem

        n = Product.objects.count()
        product = Product.objects.create(
            name='Lamp', slug=f'lamp-{n}', sku=f'LAMP-{n}', price=Money(10, 'USD')
        )
        order = Order.objects.create(
            email='b@x.test',
            subtotal=Money(Decimal('10'), 'USD'),
            total=Money(Decimal('10'), 'USD'),
        )
        Order.objects.filter(pk=order.pk).update(**fields)
        OrderItem.objects.create(
            order=order,
            product=product,
            product_name='Lamp',
            quantity=1,
            unit_price=Money(10, 'USD'),
            total_price=Money(10, 'USD'),
        )
        return order

    def test_what_waits_is_beside_how_it_is_going(self):
        from django.utils import timezone

        self._order(payment_status='paid', status='confirmed')
        self._order(
            payment_status='paid',
            status='delivered',
            placed_at=timezone.now() - timedelta(days=9),
        )
        html = self.client.get('/dashboard/').content.decode()
        grid = html[html.index('class="home-grid"') :]
        self.assertLess(grid.index('id="home-today"'), grid.index('id="home-numbers"'))
        # The first number leads, with the chosen days drawn under it.
        self.assertRegex(grid, r'id="home-numbers"[^>]*>Total sales<')
        self.assertIn('class="home-sales__figure"', grid)
        self.assertIn('class="home-bars"', grid)
        self.assertIn('on the 7 days before', grid)
        # The other numbers follow as links to their reports.
        rest = grid[grid.index('class="home-sales__rest"') :]
        self.assertIn('<span>Orders</span>', rest)
        self.assertIn('<span>Average order</span>', rest)

    def test_the_days_main_job_has_a_button(self):
        self._order(payment_status='paid', status='confirmed')
        html = self.client.get('/dashboard/').content.decode()
        row = re.search(r'<a [^>]*data-today="orders\.to_ship".*?</a>', html, flags=re.S).group(0)
        self.assertIn('href="/dashboard/orders/?todo=to_ship"', row)
        self.assertIn('class="home-today__count" data-tone="warn">1<', row)
        self.assertIn('Order to ship', row)
        self.assertRegex(row, r'<span class="btn btn-primary">Ship orders</span>')
        # One filled button among the rows: every other one only opens its list.
        rows = html[html.index('<ul class="home-today">') : html.index('id="home-numbers"')]
        self.assertEqual(rows.count('btn-primary'), 1)

    def test_the_title_carries_the_stores_day(self):
        with patch('core.utils.site.store_today', return_value=date(2026, 12, 27)):
            html = self.client.get('/dashboard/').content.decode()
        self.assertIn('<p class="page-head__sub">Sunday, 27 December</p>', html)

    def test_someone_who_may_not_read_orders_is_told_nothing_about_sales(self):
        from core import authz

        allowed = lambda capability: capability != 'orders.read'  # noqa: E731
        with (
            patch.object(authz, 'viewer', return_value=allowed),
            patch(
                'plugins.installed.admin_dashboard.views_split.home.viewer', return_value=allowed
            ),
        ):
            html = self.client.get('/dashboard/').content.decode()
        self.assertNotIn('Nothing sold in these days.', html)
        self.assertNotIn('class="home-bars"', html)

    def test_a_single_day_is_its_figure_without_a_chart(self):
        self._order(payment_status='paid', status='confirmed')
        html = self.client.get('/dashboard/?preset=today').content.decode()
        self.assertIn('class="home-sales__figure"', html)
        self.assertNotIn('class="home-bars"', html)
        self.assertNotIn('Nothing sold in these days.', html)

    def test_days_that_sold_nothing_say_so(self):
        html = self.client.get('/dashboard/').content.decode()
        self.assertIn('Nothing sold in these days.', html)
        self.assertNotIn('class="home-bars"', html)


class ListHeadTests(TestCase):
    """Products, Orders and Customers: one main action, the rest under More."""

    def setUp(self):
        self.client.force_login(
            get_user_model().objects.create_user(
                username='lists',
                email='lists@x.test',
                password='x',
                is_staff=True,
                is_superuser=True,
            )
        )

    def _head(self, path: str) -> str:
        """The page's head: from its title to the list's own toolbar."""
        html = self.client.get(path).content.decode()
        return html[html.index('<div class="page-head">') : html.index('<div class="list-bar">')]

    def test_products(self):
        from plugins.registry import app_registry

        head = self._head('/dashboard/products/')
        self.assertEqual(head.count('btn-primary'), 1)
        self.assertRegex(head, r'href="/dashboard/products/new/" class="btn btn-primary"')
        self.assertIn('Improve with AI', head)
        self.assertEqual('Import' in head, app_registry.is_active('importers'))
        self.assertIn('data-dropdown-toggle', head)

    def test_an_app_that_is_off_leaves_the_more_menu(self):
        from plugins.installed.admin_dashboard.views_split import products
        from plugins.registry import app_registry

        with patch.object(app_registry, 'is_active', return_value=False):
            labels = [a['label'] for a in products._list_head(None)['head_more']]
        self.assertEqual(labels, ['Improve with AI'])

    def test_orders(self):
        head = self._head('/dashboard/orders/?status=pending')
        self.assertEqual(head.count('btn-primary'), 1)
        self.assertRegex(head, r'class="btn btn-primary" data-modal data-modal-follow')
        # Export carries the list's own filter.
        self.assertIn('/export/?status=pending', head)

    def test_a_single_other_action_stays_a_button(self):
        from plugins.registry import app_registry

        head = self._head('/dashboard/customers/')
        self.assertEqual(head.count('btn-primary'), 1)
        self.assertNotIn('data-dropdown-toggle', head)
        self.assertEqual('Export' in head, app_registry.is_active('importers'))


class ListToolbarTests(TestCase):
    def setUp(self):
        self.client.force_login(
            get_user_model().objects.create_user(
                username='bar', email='bar@x.test', password='x', is_staff=True, is_superuser=True
            )
        )

    def _product(self, **fields):
        from plugins.installed.catalog.models import Product

        n = Product.objects.count()
        return Product.objects.create(
            **{
                'name': f'Lamp {n}',
                'slug': f'lamp-{n}',
                'sku': f'LAMP-{n}',
                'price': Money(10 + n, 'USD'),
                'status': 'active',
                **fields,
            }
        )

    def test_the_lists_tools_sit_on_the_list(self):
        self._product()
        for path, label in (
            ('/dashboard/products/', 'Search products by name or SKU'),
            ('/dashboard/orders/', 'Search orders by number or email'),
            ('/dashboard/customers/', 'Search customers by email or name'),
        ):
            html = self.client.get(path).content.decode()
            bar = re.search(r'<div class="list-bar">.*?</form>', html, flags=re.S).group(0)
            self.assertIn('class="tab-list', bar, path)
            # A search field with no visible label names itself.
            self.assertIn(f'aria-label="{label}"', bar, path)
            # Enter searches; the button beside the field said the same thing twice.
            self.assertNotIn('>Search</button>', html, path)
            # The bar is the first thing in the list's card.
            self.assertRegex(
                html, r'<div class="card overflow-hidden">\s*(\{#.*?#\}\s*)?<div class="list-bar">'
            )

    def test_a_new_browser_starts_with_few_columns(self):
        self._product()
        html = self.client.get('/dashboard/products/').content.decode()
        menu = re.search(r'data-column-chooser.*?</div>\s*</div>', html, flags=re.S).group(0)
        shown = re.findall(r'value="([^"]+)" data-default', menu)
        self.assertEqual(shown, ['category', 'stock'])
        self.assertIn("hasAttribute('data-default')", html)

    def test_the_sku_is_on_the_products_own_line(self):
        product = self._product(short_description='<p>A warm light.</p>')
        html = self.client.get('/dashboard/products/').content.decode()
        self.assertIn(f'{product.sku} · A warm light.</div>', html)

    def test_the_order_menu_keeps_the_lists_filter(self):
        self._product()
        html = self.client.get(
            '/dashboard/products/?status=active&sort=price&dir=desc'
        ).content.decode()
        self.assertIn('aria-label="Sort: Price, high to low"', html)
        self.assertIn('href="?status=active&amp;sort=name&amp;dir=asc"', html)
        self.assertRegex(
            html, r'href="\?status=active&amp;sort=price&amp;dir=desc"[^>]*aria-current'
        )

    def test_a_row_shows_edit_and_keeps_the_rest_in_its_menu(self):
        product = self._product()
        html = self.client.get('/dashboard/products/').content.decode()
        row = next(r for r in re.findall(r'<tr\b.*?</tr>', html, flags=re.S) if product.sku in r)
        cell = row[row.rindex('<td class="text-right" data-dropdown') :]
        before_menu, menu = cell.split('class="dropdown-menu"')
        self.assertIn('aria-label="Edit"', before_menu)
        self.assertNotIn('Delete', before_menu)
        self.assertIn('Archive', menu)
        self.assertIn('Delete', menu)
        # Deleting still asks first.
        self.assertRegex(menu, r'data-confirm="Delete [^"]+"')

    def test_another_apps_number_is_one_line_above_the_list(self):
        self._product(description='', short_description='')
        html = self.client.get('/dashboard/products/').content.decode()
        note = re.search(r'<a [^>]*data-card="core:Content audit".*?</a>', html, flags=re.S).group(
            0
        )
        self.assertIn('class="dash-note"', note)
        # A link that is also a list item is announced as neither.
        self.assertNotIn('role=', note)
        self.assertRegex(note, r'<b data-tone="warn">1</b> products missing copy or a category')
        self.assertIn('Open audit', note)
        # The full cards belong to a section's overview, not above a list.
        self.assertNotIn('class="card dash-card"', html)

    def test_a_card_with_nothing_to_report_stays_off_a_list(self):
        from plugins.installed.catalog.models import Category

        self._product(
            description='<p>Long.</p>',
            short_description='Short.',
            category=Category.objects.create(name='Lamps', slug='lamps'),
        )
        html = self.client.get('/dashboard/products/').content.decode()
        self.assertNotIn('data-card="core:Content audit"', html)


class LindaButtonTests(TestCase):
    def test_the_floating_button_is_a_portrait_with_a_name_for_screen_readers(self):
        from django.template.loader import render_to_string

        html = render_to_string('assistant/_floating_widget.html')
        button = re.search(
            r'<button id="morph-assistant-toggle".*?</button>', html, flags=re.S
        ).group(0)
        self.assertIn('aria-label="Open Linda"', button)
        # The pill with her name covered the last column of every list.
        self.assertNotRegex(button, r'>\s*Linda\s*</button>')
        self.assertIn('border-radius: 50%', button)
        # The room under every page for the button (it never sits on a last row).
        self.assertIn(
            'body:has(#morph-assistant) #main-content { padding-bottom: 5.5rem; }', shell_source()
        )
