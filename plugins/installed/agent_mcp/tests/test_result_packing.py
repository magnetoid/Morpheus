"""How a store answer is written for the model: same facts, fewer tokens (v0.224.0)."""

from __future__ import annotations

import json

from django.test import SimpleTestCase

from plugins.installed.agent_mcp.linda_turn import _result, pack


def _text(output):
    return _result(output, is_error=False)['content'][0]['text']


class ResultPackingTests(SimpleTestCase):
    def test_letters_go_as_they_are(self):
        # Escaped, one Cyrillic letter was six characters, doubled again by the engine.
        text = _text({'name': 'Књига čćžšđ'})
        self.assertIn('Књига čćžšđ', text)
        self.assertNotIn('\\u', text)

    def test_a_list_names_its_fields_once(self):
        rows = [{'sku': f'S{i}', 'price': '10.00', 'stock': i} for i in range(3)]
        packed = json.loads(_text({'products': rows, 'total': 3}))
        self.assertEqual(
            packed,
            {
                'products': {
                    'columns': ['sku', 'price', 'stock'],
                    'rows': [['S0', '10.00', 0], ['S1', '10.00', 1], ['S2', '10.00', 2]],
                },
                'total': 3,
            },
        )

    def test_lists_inside_rows_are_packed_too(self):
        line = {'qty': 1, 'name': 'x'}
        packed = pack([{'n': i, 'lines': [line] * 3} for i in range(3)])
        self.assertEqual(packed['rows'][0][1], {'columns': ['qty', 'name'], 'rows': [[1, 'x']] * 3})

    def test_rows_that_differ_keep_their_names(self):
        # A missing field is not an empty one, so nothing is filled in.
        rows = [{'a': 1}, {'a': 2, 'b': None}, {'a': 3}]
        self.assertEqual(pack(rows), rows)

    def test_short_and_plain_lists_are_left_alone(self):
        for value in ([{'a': 1}, {'a': 2}], [1, 2, 3], [], [{}, {}, {}], 'text', None):
            self.assertEqual(pack(value), value)

    def test_the_same_fields_in_another_order_are_one_table(self):
        self.assertEqual(
            pack([{'a': 1, 'b': 2}, {'b': 4, 'a': 3}, {'a': 5, 'b': 6}]),
            {'columns': ['a', 'b'], 'rows': [[1, 2], [3, 4], [5, 6]]},
        )

    def test_fifty_products_take_under_half_the_room(self):
        rows = [
            {'id': f'0d87722e-a4de-49f6-a23e-{i:012}', 'name': f'Књига {i}', 'sku': f'S{i}',
             'slug': f'p{i}', 'status': 'active', 'price': '10.00', 'currency': 'EUR',
             'category': '', 'vendor': '', 'product_type': 'simple'}
            for i in range(50)
        ]  # fmt: skip
        self.assertLess(len(_text({'products': rows})), len(json.dumps({'products': rows})) / 2)
