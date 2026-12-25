"""The review-request email's link (v0.238.5): it named the form's POST-only
address, which answered a click with "method not allowed" after a sign-in."""

from __future__ import annotations

from django.test import TestCase
from django.urls import reverse

from plugins.installed.catalog.models import Product


class ReviewLinkTests(TestCase):
    def test_a_click_lands_on_the_products_reviews(self):
        product = Product.objects.create(
            name='Lamp', slug='rl-lamp', sku='RL-1', status='active', price=10
        )
        response = self.client.get(reverse('reviews:add', kwargs={'product_id': product.pk}))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], '/products/rl-lamp/#reviews')

    def test_an_unknown_product_goes_to_the_shop(self):
        import uuid

        response = self.client.get(reverse('reviews:add', kwargs={'product_id': uuid.uuid4()}))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], '/products/')
