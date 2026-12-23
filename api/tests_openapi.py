"""The REST API describes itself, and its lists page by cursor as well as by number.

Until v0.235.0 an integrator read `api/rest.py` to learn the REST API: there was
no schema. `/api/schema/` now serves the OpenAPI document drf-spectacular builds
from the viewsets, so it cannot drift from them. A list keeps its `?page=` pages
(clients use them), and `?cursor=` walks it without counting the table, like the
GraphQL catalogue's `productsConnection`.
"""

from __future__ import annotations

import json
from decimal import Decimal
from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from djmoney.money import Money

from plugins.installed.catalog.models import Product


def _products(n):
    for i in range(n):
        Product.objects.create(
            name=f'Item {i:02d}',
            slug=f'item-{i:02d}',
            sku=f'SKU-{i:02d}',
            price=Money(Decimal('5.00'), 'EUR'),
            product_type='simple',
            status='active',
        )


class SchemaTests(TestCase):
    def test_the_schema_lists_every_rest_endpoint(self):
        response = self.client.get('/api/schema/', HTTP_ACCEPT='application/vnd.oai.openapi+json')
        self.assertEqual(response.status_code, 200)
        schema = response.json()
        self.assertTrue(schema['openapi'].startswith('3.'))
        for path in ('/v1/products/', '/v1/categories/', '/v1/orders/', '/v1/products/{id}/'):
            self.assertIn(path, schema['paths'])
        self.assertNotIn('/graphql/', schema['paths'])

    def test_it_names_the_store_release_and_the_api_key(self):
        from django.conf import settings

        schema = self.client.get(
            '/api/schema/', HTTP_ACCEPT='application/vnd.oai.openapi+json'
        ).json()
        self.assertEqual(schema['info']['version'], settings.MORPHEUS_VERSION)
        self.assertEqual(
            schema['components']['securitySchemes']['apiKey'],
            {'type': 'http', 'scheme': 'bearer'},
        )

    def test_a_list_documents_both_ways_to_page(self):
        schema = self.client.get(
            '/api/schema/', HTTP_ACCEPT='application/vnd.oai.openapi+json'
        ).json()
        names = {p['name'] for p in schema['paths']['/v1/products/']['get']['parameters']}
        self.assertLessEqual({'page', 'cursor', 'page_size'}, names)

    def test_the_schema_builds_without_a_warning(self):
        out = StringIO()
        call_command('spectacular', '--validate', '--fail-on-warn', stdout=out, stderr=out)


class CursorPagingTests(TestCase):
    def setUp(self):
        _products(7)

    def test_page_numbers_still_answer_as_before(self):
        body = self.client.get('/v1/products/?page_size=5&page=2').json()
        self.assertEqual(body['count'], 7)
        self.assertEqual(len(body['results']), 2)

    def test_a_cursor_walks_every_product_once(self):
        seen = []
        url = '/v1/products/?cursor=&page_size=3&ordering=name'
        while url:
            body = self.client.get(url).json()
            self.assertNotIn('count', body)
            seen += [r['slug'] for r in body['results']]
            url = body['next']
        self.assertEqual(seen, [f'item-{i:02d}' for i in range(7)])

    def test_a_cursor_walks_by_price_both_ways(self):
        for i, product in enumerate(Product.objects.order_by('slug')):
            product.price = Money(Decimal(10 + i), 'EUR')
            product.save()
        for ordering, expected in (
            ('price', [f'item-{i:02d}' for i in range(7)]),
            ('-price', [f'item-{i:02d}' for i in reversed(range(7))]),
        ):
            seen, url = [], f'/v1/products/?cursor=&page_size=2&ordering={ordering}'
            while url:
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200, url)
                seen += [r['slug'] for r in response.json()['results']]
                url = response.json()['next']
            self.assertEqual(seen, expected, ordering)

    def test_an_unreadable_cursor_is_refused(self):
        self.assertEqual(self.client.get('/v1/products/?cursor=abc').status_code, 404)


class StabilityGateTests(TestCase):
    """`scripts/check_api_stability.py` holds the REST API to the same rule as GraphQL."""

    def _schema(self, *, field='name', param_required=False):
        return {
            'paths': {
                '/v1/things/': {
                    'get': {
                        'parameters': [
                            {'name': 'q', 'in': 'query', 'required': param_required},
                        ],
                    },
                },
            },
            'components': {
                'schemas': {
                    'Thing': {'properties': {field: {'type': 'string'}, 'id': {'type': 'integer'}}}
                }
            },
        }

    def _compare(self, before, after):
        from scripts import check_api_stability as gate

        return gate.compare({'rest': gate.rest_surface(before)}, {'rest': gate.rest_surface(after)})

    def test_a_field_that_goes_is_a_removal(self):
        removals, _ = self._compare(self._schema(), self._schema(field='title'))
        self.assertIn('rest: Thing.name: string', removals)

    def test_a_query_parameter_old_calls_do_not_send_is_a_removal(self):
        removals, _ = self._compare(self._schema(), self._schema(param_required=True))
        self.assertTrue(any('?q REQUIRED' in r for r in removals), removals)

    def test_what_a_list_holds_is_part_of_the_surface(self):
        before = self._schema()
        before['components']['schemas']['Page'] = {
            'properties': {
                'results': {'type': 'array', 'items': {'$ref': '#/components/schemas/Thing'}}
            }
        }
        after = json.loads(json.dumps(before))
        after['components']['schemas']['Page']['properties']['results']['items'] = {
            '$ref': '#/components/schemas/Other'
        }
        removals, _ = self._compare(before, after)
        self.assertIn('rest: Page.results: array[Thing]', removals)

    def test_the_live_surface_lists_the_endpoints(self):
        from scripts import check_api_stability as gate

        surface = gate._rest()
        self.assertIn('GET /v1/products/', surface)
        self.assertIn('GET /v1/products/ ?cursor', surface)
