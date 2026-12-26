"""Every theme's one-page checkout carries what the shared checkout script needs
(v0.239.0): the regions it refreshes, the total above the button, and the script
with the page's nonce."""

from __future__ import annotations

from pathlib import Path

from django.test import SimpleTestCase

LIBRARY = Path(__file__).resolve().parent / 'library'
THEMES = sorted(p.name for p in LIBRARY.iterdir() if (p / 'theme.py').exists())


class CheckoutRegionsTests(SimpleTestCase):
    def _source(self, theme):
        return (LIBRARY / theme / 'templates/storefront/checkout_one_page.html').read_text()

    def test_every_theme_marks_the_regions_the_script_refreshes(self):
        for theme in THEMES:
            source = self._source(theme)
            with self.subTest(theme=theme):
                self.assertIn('data-checkout-form', source)
                self.assertIn('data-error-fields="{{ error_fields }}"', source)
                for region in ('rates', 'totals', 'total-line'):
                    self.assertEqual(source.count(f'data-checkout-region="{region}"'), 1, region)

    def test_the_total_stands_above_the_button(self):
        for theme in THEMES:
            source = self._source(theme)
            with self.subTest(theme=theme):
                self.assertLess(
                    source.index('data-checkout-region="total-line"'),
                    source.index('<button type="submit" class="btn btn-primary"'),
                )

    def test_the_script_is_loaded_with_the_pages_nonce(self):
        for theme in THEMES:
            with self.subTest(theme=theme):
                self.assertIn(
                    '<script nonce="{{ csp_nonce }}" src="{% static \'storefront/checkout.js\' %}" defer></script>',
                    self._source(theme),
                )
