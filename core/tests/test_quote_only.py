"""One question, asked in one place: is this product sold by quote? (v0.228.0)"""

from django.template import Context, Template
from django.test import SimpleTestCase

from core.hooks import MorpheusEvents, hook_registry
from core.quote_only import SoldByQuote, by_quote, in_use

PK = '11111111-1111-1111-1111-111111111111'


class _Product:
    pk = PK
    name = 'Chamber'


class ByQuoteTests(SimpleTestCase):
    def _answer(self, fn, event=MorpheusEvents.PRODUCT_SOLD_BY_QUOTE):
        saved = list(hook_registry._handlers.get(event, []))
        self.addCleanup(hook_registry._handlers.__setitem__, event, saved)
        hook_registry.register(event, fn)

    def test_no_answer_is_not_by_quote(self):
        self.assertFalse(by_quote(_Product()))

    def test_every_shape_of_product_is_recognised(self):
        self._answer(lambda value, product_id='', **kw: value or product_id == PK)
        for shape in (_Product(), {'id': PK}, {'_id': PK}, PK):
            with self.subTest(shape=shape):
                self.assertTrue(by_quote(shape))
        self.assertFalse(by_quote({'id': 'other'}))
        self.assertFalse(by_quote(None))

    def test_a_failing_answer_is_not_by_quote(self):
        def boom(value, **kw):
            raise RuntimeError('boom')

        self._answer(boom)
        self.assertFalse(by_quote(_Product()))

    def test_the_tag(self):
        self._answer(lambda value, product_id='', **kw: product_id == PK)
        out = Template(
            '{% load morph %}{% sold_by_quote p as q %}{% if q %}yes{% else %}no{% endif %}'
        ).render(Context({'p': {'id': PK}}))
        self.assertEqual(out, 'yes')

    def test_whether_the_store_sells_anything_by_quote(self):
        tag = Template(
            '{% load morph %}{% sells_by_quote as q %}{% if q %}yes{% else %}no{% endif %}'
        )
        self.assertFalse(in_use())
        self.assertEqual(tag.render(Context()), 'no')
        answer = {'all': False, 'ids': []}
        self._answer(lambda value, **kw: answer, MorpheusEvents.PRODUCTS_SOLD_BY_QUOTE)
        self.assertFalse(in_use())
        answer['ids'] = [PK]
        self.assertTrue(in_use())
        answer.update(all=True, ids=[])
        self.assertEqual(tag.render(Context()), 'yes')

    def test_the_refusal_names_the_product(self):
        self.assertIn('Chamber', str(SoldByQuote('Chamber')))
