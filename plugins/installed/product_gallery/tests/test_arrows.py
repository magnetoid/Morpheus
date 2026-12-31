"""The gallery's arrows move the gallery and nothing else.

Each step called ``slide.scrollIntoView({inline: 'center', block: 'nearest'})``,
which scrolls every scrollable ancestor of the slide, the window included. Once
a shopper had scrolled down a little, so the top of a tall portrait picture was
off screen, each arrow click also scrolled the page (39 px in a 1024x768 window,
more on a phone), the arrow moved out from under the pointer, and the next click
missed it or landed on the picture. The step now scrolls the track alone.
What a press does in a browser is in ``test_browser_arrows``.
"""

from __future__ import annotations

import pathlib

from django.conf import settings
from django.test import SimpleTestCase

_TEMPLATE = (
    pathlib.Path(settings.BASE_DIR)
    / 'plugins'
    / 'installed'
    / 'product_gallery'
    / 'templates'
    / 'product_gallery'
    / '_pdp_hero_slider.html'
)


class ArrowStepTests(SimpleTestCase):
    def setUp(self):
        source = _TEMPLATE.read_text()
        self.script = source[source.index('<script>') : source.index('</script>')]

    def test_a_step_never_scrolls_the_page(self):
        self.assertNotIn('scrollIntoView', self.script)

    def test_a_step_scrolls_the_track_to_the_slide(self):
        self.assertIn('scroll(track, place(i), beside)', self.script)
        self.assertIn('el.scrollTo({ left, behavior:', self.script)
