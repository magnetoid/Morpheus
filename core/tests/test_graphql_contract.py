"""The GraphQL schema is part of the API stability gate (v0.219.0)."""

from __future__ import annotations

from django.test import SimpleTestCase
from graphql import build_schema

from scripts import check_api_stability as gate


def _diff(before, after):
    return gate.compare(
        {'graphql': gate.graphql_surface(build_schema(before))},
        {'graphql': gate.graphql_surface(build_schema(after))},
    )


class GraphqlContractTests(SimpleTestCase):
    BASE = 'type Query { a(x: Int): String } enum E { ONE TWO } input I { n: Int }'

    def test_adding_is_allowed(self):
        removals, additions = _diff(
            self.BASE,
            'type Query { a(x: Int, y: Int): String  b: Int } enum E { ONE TWO THREE } '
            'input I { n: Int m: Int }',
        )
        self.assertEqual(removals, [])
        self.assertTrue(additions)

    def test_what_breaks_a_client_is_a_removal(self):
        for after in (
            'type Query { b: Int } enum E { ONE TWO } input I { n: Int }',
            'type Query { a(x: Int): Int } enum E { ONE TWO } input I { n: Int }',
            'type Query { a: String } enum E { ONE TWO } input I { n: Int }',
            'type Query { a(x: Int): String } enum E { ONE } input I { n: Int }',
            # a new argument or input field every old call lacks
            'type Query { a(x: Int, y: Int!): String } enum E { ONE TWO } input I { n: Int }',
            'type Query { a(x: Int): String } enum E { ONE TWO } input I { n: Int m: Int! }',
        ):
            self.assertTrue(_diff(self.BASE, after)[0], after)

    def test_a_new_field_may_need_arguments(self):
        self.assertEqual(_diff(self.BASE, self.BASE.replace('a(x', 'c(z: Int!): Int a(x'))[0], [])

    def test_the_baseline_holds_the_real_schema(self):
        import json

        baseline = json.loads(gate.DEFAULT_BASELINE.read_text())
        self.assertIn('Mutation.completeOrder', ' '.join(baseline.get('graphql', [])))

    def test_every_query_in_the_headless_guide_is_valid(self):
        import re

        from graphql import parse, validate

        from api.schema import get_schema

        guide = (gate.DEFAULT_BASELINE.parent / 'HEADLESS.md').read_text()
        queries = re.findall(r'```graphql\n(.*?)```', guide, re.S)
        self.assertGreaterEqual(len(queries), 4)
        for query in queries:
            self.assertEqual(validate(get_schema()._schema, parse(query)), [], query)

    def test_every_event_the_guides_name_exists(self):
        import re

        from core.hooks import MorpheusEvents

        real = {v for k, v in vars(MorpheusEvents).items() if k.isupper() and isinstance(v, str)}
        names = re.compile(
            r'[`"]((?:order|product|customer|payment|fulfillment|return|cart)\.[a-z_]+)[`"]'
        )
        for guide in ('HEADLESS.md', 'WEBHOOK_RECIPES.md'):
            text = (gate.DEFAULT_BASELINE.parent / guide).read_text()
            listed = set(names.findall(text)) - {'order.id'}
            self.assertEqual(listed - real, set(), guide)
