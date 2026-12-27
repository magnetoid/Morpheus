"""A page reads its dynamic blocks once, not once per slot (v0.243.1)."""

# ruff: noqa: PLC0415
from __future__ import annotations

from django.db import connection
from django.template import Context
from django.test import RequestFactory, TestCase
from django.test.utils import CaptureQueriesContext

from core.errors.context import current_request


class BlocksOncePerRequestTests(TestCase):
    def _reads(self, ctx):
        return [
            q for q in ctx.captured_queries if 'FROM "dynamic_products_dynamicblock"' in q['sql']
        ]

    def _ask(self, slots):
        from plugins.installed.dynamics.templatetags.dynamics import dynamic_blocks_for

        with CaptureQueriesContext(connection) as ctx:
            for slot in slots:
                dynamic_blocks_for(Context({}), slot)
        return len(self._reads(ctx))

    def test_four_slots_of_one_request_read_the_blocks_once(self):
        token = current_request.set(RequestFactory().get('/'))
        self.addCleanup(current_request.reset, token)
        slots = ['home_after_rails', 'pdp_below_gallery', 'cart_below', 'home_above_grid']
        self.assertEqual(self._ask(slots), 1)

    def test_outside_a_request_each_slot_reads(self):
        self.assertEqual(self._ask(['home_after_rails', 'cart_below']), 2)

    def test_a_slot_gets_only_its_own_enabled_blocks_in_order(self):
        from plugins.installed.dynamics.models import DynamicBlock
        from plugins.installed.dynamics.services import enabled_blocks

        def make(name, slot, order, enabled=True):
            return DynamicBlock.objects.create(
                name=name,
                slot=slot,
                strategy='new_arrivals',
                limit=4,
                sort_order=order,
                enabled=enabled,
            )

        second = make('Second', 'cart_below', 2)
        first = make('First', 'cart_below', 1)
        make('Off', 'cart_below', 0, enabled=False)
        make('Elsewhere', 'home_after_rails', 0)
        token = current_request.set(RequestFactory().get('/'))
        self.addCleanup(current_request.reset, token)
        self.assertEqual(enabled_blocks(slot='cart_below'), [first, second])
