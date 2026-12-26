"""GraphQL's pre-checks (v0.238.6) apply to every way a query arrives, follow
fragments, and cap how many fields one request may ask for."""

from __future__ import annotations

import time

from django.test import Client, TestCase, override_settings
from graphql import GraphQLError

from api.graphql_view import MorpheusGraphQLView

check = MorpheusGraphQLView._validate_complexity


def _nested(depth: int) -> str:
    return '{ products ' + '{ category ' * depth + '{ id }' + ' }' * depth + ' }'


class FragmentTests(TestCase):
    def test_depth_is_counted_through_a_fragment(self):
        # Six levels in the query and six in the fragment: neither is too deep alone.
        outer = '{ categories ' + '{ parent ' * 5 + '{ ...Deep }' + ' }' * 5 + ' }'
        inner = '{ parent ' * 6 + '{ id }' + ' }' * 6
        query = f'query {outer} fragment Deep on CategoryType {inner}'
        with self.assertRaises(GraphQLError):
            check({'query': query})

    def test_introspection_inside_a_fragment_is_refused(self):
        query = 'query { ...S } fragment S on Query { __schema { types { name } } }'
        with override_settings(DEBUG=False), self.assertRaises(GraphQLError):
            check({'query': query})

    def test_a_fragment_that_names_itself_is_refused_not_followed_forever(self):
        query = 'query { ...A } fragment A on Query { products { id } ...A }'
        with self.assertRaises(GraphQLError):
            check({'query': query})

    def test_fragments_that_fan_out_are_refused_quickly(self):
        # Each fragment spreads the next one twice and the last names one that
        # does not exist: no field, no depth, and 2**30 visits if followed.
        chain = ' '.join(f'fragment F{n} on Query {{ ...F{n + 1} ...F{n + 1} }}' for n in range(30))
        started = time.monotonic()
        with self.assertRaises(GraphQLError):
            check({'query': 'query { ...F0 } ' + chain})
        self.assertLess(time.monotonic() - started, 2)

    def test_an_ordinary_fragment_passes(self):
        check({'query': 'query { products { ...P } } fragment P on ProductType { id name }'})


class FieldCountTests(TestCase):
    def test_too_many_fields_are_refused(self):
        fields = ' '.join(['id'] * 60)
        with override_settings(GRAPHQL_MAX_FIELDS=50), self.assertRaises(GraphQLError):
            check({'query': f'{{ products {{ {fields} }} }}'})

    def test_a_fragment_spread_many_times_counts_each_time(self):
        spreads = ' '.join(['...P'] * 30)
        query = f'{{ products {{ {spreads} }} }} fragment P on ProductType {{ id name slug }}'
        with override_settings(GRAPHQL_MAX_FIELDS=50), self.assertRaises(GraphQLError):
            check({'query': query})


@override_settings(DEBUG=False)
class EveryDoorTests(TestCase):
    def test_a_get_query_is_checked(self):
        response = Client().get('/graphql/', {'query': '{ __schema { types { name } } }'})
        self.assertEqual(response.status_code, 400)
        self.assertIn('introspection', response.content.decode().lower())

    def test_a_get_query_too_deep_is_refused(self):
        response = Client().get('/graphql/', {'query': _nested(14)})
        self.assertEqual(response.status_code, 400)
        self.assertIn('depth', response.content.decode().lower())

    def test_a_multipart_query_is_checked(self):
        response = Client().post(
            '/graphql/',
            {'operations': '{"query": "{ __schema { types { name } } }"}', 'map': '{}'},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('introspection', response.content.decode().lower())

    def test_a_list_of_queries_is_checked(self):
        response = Client().post(
            '/graphql/',
            data='[{"query": "{ __schema { types { name } } }"}]',
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)
