"""Small forms open over the page they belong to (Morph.modal, v0.208.0)."""

from __future__ import annotations

import re
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import TestCase

APPS = Path(__file__).resolve().parents[2]
_LINK = re.compile(r'<a\b[^>]*?\bdata-modal="#([\w-]+)"[^>]*>')


class ModalTargetTests(TestCase):
    def test_a_link_to_part_of_its_page_names_a_part_the_page_has(self):
        found = 0
        for path in APPS.glob('*/templates/**/*.html'):
            text = path.read_text()
            for target in set(_LINK.findall(text)):
                found += 1
                self.assertIn(f'id="{target}"', text, f'{path.name}: #{target}')
        self.assertGreater(found, 8)


class ModalFrameTests(TestCase):
    def test_every_part_the_script_reaches_for_is_in_the_frame(self):
        script = (APPS / 'admin_dashboard/static/admin_dashboard/modal.js').read_text()
        for name in set(re.findall(r"\$\('([\w-]+)'\)", script)):
            with self.subTest(part=name):
                made = re.search(rf"data-modal-{name}(?![\w-])[^']*['\" ]|tool\('{name}'", script)
                self.assertTrue(made)

    def test_a_save_that_is_not_repeated_says_so(self):
        for template, target in (
            ('seo/templates/seo/redirects.html', 'redirect-import'),
            ('inventory/templates/inventory/dashboard/warehouses.html', 'transfer'),
        ):
            self.assertIn(f'data-modal="#{target}" data-modal-once', (APPS / template).read_text())


class ModalPageTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_superuser(
            username='m', email='m@example.test', password='x'
        )
        self.client.force_login(user)

    def _body(self, url):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200, url)
        return response.content.decode()

    def test_an_add_form_is_put_away_until_asked_for(self):
        for page, add, target in (
            ('/dashboard/shipping/zones/', 'zone', 'zone-form'),
            ('/dashboard/shipping/zones/', 'rate', 'rate-form'),
            ('/dashboard/tax/regions/', 'category', 'category-form'),
            ('/dashboard/tax/regions/', 'region', 'region-form'),
            ('/dashboard/tax/regions/', 'rate', 'rate-form'),
            ('/dashboard/inventory/warehouses/', 'warehouse', 'warehouse-form'),
            ('/dashboard/seo/redirects/', 'rule', 'redirect-form'),
            ('/dashboard/seo/redirects/', 'csv', 'redirect-import'),
            ('/dashboard/seo/keywords/', '1', 'keyword-form'),
            ('/dashboard/subscriptions/', '1', 'plan-form'),
            ('/dashboard/newsletter/popups/', '1', 'popup-new'),
        ):
            tag = re.compile(rf'<\w+[^>]*\bid="{target}"[^>]*>')
            with self.subTest(page=page, target=target):
                body = self._body(page)
                self.assertIn(f'data-modal="#{target}"', body)
                self.assertRegex(tag.search(body)[0], r'\shidden>')
                shown = tag.search(self._body(f'{page}?add={add}'))[0]
                self.assertNotRegex(shown, r'\shidden>')

    def test_the_lists_open_their_forms_over_themselves(self):
        for page in (
            '/dashboard/orders/',
            '/dashboard/categories/',
            '/dashboard/collections/',
            '/dashboard/gift-cards/',
            '/dashboard/webhooks/',
            '/dashboard/metafields/',
            '/dashboard/marketing/coupons/',
            '/dashboard/promotions/',
            '/dashboard/markets/',
            '/dashboard/workflows/',
            '/dashboard/apps/cms/menus/',
        ):
            with self.subTest(page=page):
                links = re.findall(r'<a\b[^>]*\bdata-modal\b[^>]*>', self._body(page))
                self.assertTrue(links)
                for link in links:
                    form = self._body(re.search(r'href="([^"]+)"', link)[1])
                    self.assertIn('id="main-content"', form)
                    self.assertRegex(form, r'(?i)<form[^>]*method="post"')

    def test_messages_are_readable_without_running_the_page(self):
        body = self.client.post(
            '/dashboard/shipping/zones/',
            {'kind': 'zone', 'action': 'create', 'name': 'North', 'countries': 'US'},
            follow=True,
        ).content.decode()
        self.assertRegex(body, r'<template data-flash data-level="success">[^<]*North')
