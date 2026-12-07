"""The Real-time page shows text that anyone can post to the open beacon, as text (v0.205.1)."""

from __future__ import annotations

from django.template.loader import get_template
from django.test import SimpleTestCase


class RealtimePageTests(SimpleTestCase):
    def test_the_live_feed_is_never_written_as_html(self):
        # An event's name, address, product and search come from an anonymous POST.
        # Written into innerHTML, a visitor's `<img onerror=…>` ran as the staff member.
        with open(get_template('analytics/realtime.html').origin.name) as f:
            source = f.read()
        for sink in ('innerHTML', 'outerHTML', 'insertAdjacentHTML', 'document.write'):
            self.assertNotIn(sink, source)
