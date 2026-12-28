"""A price changed on its row, the New menu, and the home page's newer panels (v0.250.0)."""

# ruff: noqa: PLC0415
from __future__ import annotations

import re
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.utils import timezone
from djmoney.money import Money

from plugins.installed.catalog.models import PriceHistory, Product, ProductVariant
from plugins.registry import app_registry

STATIC = Path(__file__).resolve().parent.parent / 'static' / 'admin_dashboard'


def _staff(client):
    user = get_user_model().objects.create_user(
        username='owner', email='owner@example.test', password='x', is_staff=True
    )
    client.force_login(user)
    return user


def _switch_off(case, name):
    app_registry._active.discard(name)
    case.addCleanup(app_registry._active.add, name)


class QuickPriceTests(TestCase):
    def setUp(self):
        _staff(self.client)
        self.mug = Product.objects.create(
            name='Mug', slug='mug', sku='MUG-1', status='active', price=Money('12.00', 'EUR')
        )

    def _post(self, value, was='12.00', product=None):
        product = product or self.mug
        return self.client.post(
            f'/dashboard/products/{product.pk}/price/', {'value': value, 'was': was}
        )

    def _row(self, product) -> str:
        body = self.client.get('/dashboard/products/').content.decode()
        (row,) = [r for r in re.findall(r'<tr\b.*?</tr>', body, flags=re.S) if product.sku in r]
        return row

    def test_the_row_carries_what_the_editor_needs(self):
        row = self._row(self.mug)
        self.assertIn(f'data-quick="/dashboard/products/{self.mug.pk}/price/"', row)
        self.assertIn('data-quick-value="12.00"', row)
        self.assertIn('data-quick-name="Price of Mug"', row)

    def test_a_typed_price_is_saved_in_the_currency_it_had(self):
        for typed, saved in (('15', '15.00'), ('15,5', '15.50'), ('1 250.25', '1250.25')):
            self.mug.refresh_from_db()
            answer = self._post(typed, was=str(self.mug.price.amount))
            self.assertEqual(answer.status_code, 200, answer.content)
            self.assertEqual(answer.json()['value'], saved)
            self.mug.refresh_from_db()
            self.assertEqual(self.mug.price, Money(saved, 'EUR'))
        # Every change is a row of its price history, as from the product's page.
        self.assertGreaterEqual(PriceHistory.objects.filter(product=self.mug).count(), 3)

    def test_what_is_no_price_is_refused(self):
        for typed in ('', 'free', '-3', '1.250,00', '3.999'):
            self.assertEqual(self._post(typed).status_code, 400, typed)
        self.mug.refresh_from_db()
        self.assertEqual(self.mug.price, Money('12.00', 'EUR'))

    def test_a_price_that_moved_meanwhile_is_not_overwritten(self):
        answer = self._post('9', was='11.00')
        self.assertEqual(answer.status_code, 409)
        self.assertEqual(answer.json()['value'], '12.00')
        self.mug.refresh_from_db()
        self.assertEqual(self.mug.price, Money('12.00', 'EUR'))

    def test_the_others_hear_of_it_once_the_new_price_is_kept(self):
        """A cache cleared inside the transaction may fill again with the old price."""
        from django.db import connection

        from core.hooks import MorpheusEvents, hook_registry

        kept = list(hook_registry._handlers[MorpheusEvents.PRODUCT_UPDATED])
        self.addCleanup(hook_registry._handlers.__setitem__, MorpheusEvents.PRODUCT_UPDATED, kept)
        told = []
        hook_registry.register(
            MorpheusEvents.PRODUCT_UPDATED,
            lambda product, **kw: told.append(
                (product.price.amount, len(connection.savepoint_ids))
            ),
        )
        depth = len(connection.savepoint_ids)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self._post('15').status_code, 200)
        self.assertEqual(told[-1], (Decimal('15.00'), depth))
        self.assertGreater(len(told), 1)

    def test_what_is_priced_per_edition_is_changed_on_its_own_page(self):
        shirt = Product.objects.create(
            name='Shirt',
            slug='shirt',
            sku='SHIRT',
            status='active',
            product_type='variable',
            price=Money(0, 'EUR'),
        )
        ProductVariant.objects.create(
            product=shirt, name='M', sku='SHIRT-M', price=Money('20.00', 'EUR')
        )
        row = self._row(shirt)
        self.assertNotIn('data-quick-column="price"', row)
        self.assertIn('20.00', row)  # what it costs from, not the 0 the product stores
        self.assertEqual(self._post('5', was='0.00', product=shirt).status_code, 400)

    def test_only_a_post_by_staff_changes_it(self):
        url = f'/dashboard/products/{self.mug.pk}/price/'
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertIn(Client().post(url, {'value': '1', 'was': '12.00'}).status_code, (302, 403))
        self.mug.refresh_from_db()
        self.assertEqual(self.mug.price, Money('12.00', 'EUR'))


class NewMenuTests(TestCase):
    def setUp(self):
        _staff(self.client)

    def _menu(self) -> str:
        body = self.client.get('/dashboard/').content.decode()
        found = re.search(r'id="create-menu".*?</div>\s*</div>', body, flags=re.S)
        return found.group(0) if found else ''

    def test_each_entry_opens_a_page_that_answers(self):
        urls = re.findall(r'href="([^"]+)"', self._menu())
        self.assertIn('/dashboard/products/new/', urls)
        self.assertIn('/dashboard/orders/new/', urls)
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_an_entry_leaves_with_its_app(self):
        self.assertIn('Discount code', self._menu())
        _switch_off(self, 'marketing')
        self.assertNotIn('Discount code', self._menu())


class HomePanelTests(TestCase):
    def setUp(self):
        _staff(self.client)
        self.lamp = Product.objects.create(
            name='Lamp', slug='lamp', sku='LAMP', price=Money('30.00', 'EUR')
        )

    def order(self, *lines, **extra):
        from plugins.installed.orders.models import Order, OrderItem

        total = sum(Decimal(price) * n for _p, n, price in lines)
        order = Order.objects.create(
            email='b@x.test',
            subtotal=Money(total, 'EUR'),
            total=Money(total, 'EUR'),
            **{'status': 'processing', 'payment_status': 'paid', **extra},
        )
        for product, n, price in lines:
            OrderItem.objects.create(
                order=order,
                product=product if isinstance(product, Product) else None,
                product_name=getattr(product, 'name', product),
                quantity=n,
                unit_price=Money(price, 'EUR'),
                total_price=Money(Decimal(price) * n, 'EUR'),
            )
        return order

    def test_an_order_says_what_is_in_it_and_ships_from_here(self):
        order = self.order((self.lamp, 2, '30.00'), ('Rug', 1, '10.00'))
        sent = self.order((self.lamp, 1, '30.00'), status='delivered')
        body = self.client.get('/dashboard/').content.decode()
        self.assertIn('2 × Lamp and 1 more', body)
        self.assertIn(f'/dashboard/orders/{order.order_number}/fulfill/', body)
        self.assertNotIn(f'/dashboard/orders/{sent.order_number}/fulfill/', body)

    def test_best_sellers_count_what_was_sold(self):
        from plugins.installed.orders.reports import best_sellers

        self.order((self.lamp, 2, '30.00'), ('Rug', 3, '40.00'))
        self.order((self.lamp, 1, '30.00'))
        # Left unpaid at checkout, and cancelled: neither is a sale.
        self.order((self.lamp, 50, '30.00'), payment_status='unpaid', status='pending')
        self.order((self.lamp, 50, '30.00'), status='cancelled')
        rows = best_sellers()
        self.assertEqual(
            [(r['name'], r['units'], r['revenue']) for r in rows],
            [('Rug', 3, Decimal('120.00')), ('Lamp', 3, Decimal('90.00'))],
        )
        self.assertEqual(rows[0]['currency'], 'EUR')
        self.assertIsNone(rows[0]['product_id'])
        body = self.client.get('/dashboard/').content.decode()
        self.assertIn('id="home-best"', body)
        self.assertIn(f'href="/dashboard/products/{self.lamp.pk}/"', body)

    def test_a_renamed_product_is_one_row(self):
        from plugins.installed.orders.reports import best_sellers

        self.order((self.lamp, 1, '30.00'))
        self.lamp.name = 'Desk lamp'  # sorts before the old one
        self.lamp.save()
        self.order((self.lamp, 1, '30.00'))
        self.assertEqual([(r['name'], r['units']) for r in best_sellers()], [('Desk lamp', 2)])

    def test_a_free_download_counts_by_units_and_a_gift_does_not(self):
        from plugins.installed.orders.reports import best_sellers

        guide = Product.objects.create(
            name='Guide', slug='guide', sku='GUIDE', product_type='digital', price=Money(0, 'EUR')
        )
        self.order((guide, 4, '0.00'))
        self.order((self.lamp, 1, '30.00'))
        pen = Product.objects.create(name='Pen', slug='pen', sku='PEN', price=Money(2, 'EUR'))
        gift = {'gift_lines': [{'product_id': str(pen.pk), 'name': 'Pen', 'promotion': 'x'}]}
        # The buyer took two guides for nothing; only the pen was the promotion's.
        self.order((self.lamp, 1, '30.00'), (guide, 2, '0.00'), (pen, 1, '0.00'), metadata=gift)
        self.assertEqual(
            [(r['name'], r['units']) for r in best_sellers(by='units')], [('Guide', 6), ('Lamp', 2)]
        )
        self.assertEqual([r['name'] for r in best_sellers()], ['Lamp'])

    def test_a_role_is_shown_no_link_it_may_not_open(self):
        from unittest.mock import patch

        order = self.order((self.lamp, 2, '30.00'))
        reads = {'system.read', 'orders.read', 'catalog.read', 'analytics.read'}
        with (
            patch('core.authz.enforcement_mode', return_value='enforce'),
            patch('core.authz.has_capability', side_effect=lambda user, c, **k: c in reads),
        ):
            body = self.client.get('/dashboard/').content.decode()
        self.assertIn('id="home-best"', body)
        self.assertNotIn(f'href="/dashboard/products/{self.lamp.pk}/"', body)
        self.assertNotIn(f'/dashboard/orders/{order.order_number}/fulfill/', body)

    def test_visits_say_where_they_came_from(self):
        from core.utils.site import store_today
        from plugins.installed.analytics.models import AnalyticsVisit

        def visit(n, source, channel, day):
            now = timezone.now()
            for i in range(n):
                AnalyticsVisit.objects.create(
                    day=day,
                    visitor=f'{source}{day}{i}',
                    started_at=now,
                    last_seen_at=now,
                    source=source,
                    channel=channel,
                )

        visit(3, 'google', 'organic', store_today())
        visit(1, '', 'direct', store_today())
        visit(9, 'bing', 'organic', store_today() - timedelta(days=400))
        body = self.client.get('/dashboard/').content.decode()
        panel = body[body.index('id="home-sources"') :].split('</section>')[0]
        self.assertIn('google', panel)
        self.assertIn('width:75.0%', panel)
        self.assertNotIn('bing', panel)

    def test_a_panel_leaves_with_its_app_and_an_empty_store_has_none(self):
        body = self.client.get('/dashboard/').content.decode()
        self.assertNotIn('id="home-best"', body)
        self.assertNotIn('id="home-sources"', body)
        self.order((self.lamp, 1, '30.00'))
        _switch_off(self, 'orders')
        self.assertNotIn('id="home-best"', self.client.get('/dashboard/').content.decode())


class MovementContractTests(TestCase):
    """What a screenshot cannot show."""

    def test_only_one_thing_on_a_page_carries_a_transition_name(self):
        """Two elements of one name make the browser drop the whole page transition."""
        css = (STATIC / 'motion.css').read_text() + (STATIC / 'shell.css').read_text()
        names = re.findall(r'view-transition-name:\s*([\w-]+);', css)
        self.assertEqual(sorted(names), sorted(set(names)))
        # The tabs moved into More repeat the row's classes: only the row's own is named.
        self.assertIn('.hub-tabs__row > .hub-tab.is-active::after { view-transition-name', css)

    def test_the_restored_page_holds_no_half_open_box(self):
        """htmx keeps the page's markup for the Back button."""
        for name in ('quick-edit.js', 'dashboard.js'):
            self.assertIn('htmx:beforeHistorySave', (STATIC / name).read_text(), name)

    def test_no_page_change_moves_when_the_reader_asks_for_less_movement(self):
        """`*` does not reach the browser's own pseudo-elements for a page change."""
        css = (STATIC / 'shell.css').read_text()
        self.assertRegex(css, r'::view-transition-group\(\*\)[^{]*\{ animation: none !important')

    def test_figures_stand_still_when_the_reader_asks_for_less_movement(self):
        js = (STATIC / 'dashboard.js').read_text()
        roll = js[js.index('Morph.roll = ') :][:900]
        self.assertIn('prefers-reduced-motion: reduce', roll)
