"""bleach's email linkifying can be made to hang on a crafted text (GHSA-g75f-g53v-794x).

No fixed release exists, so CI skips the advisory. That is right only while no code switches
the option on, which this test watches.
"""

from __future__ import annotations

import ast
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

_FOLDERS = ('api', 'core', 'morph', 'morpheus', 'plugins', 'scripts', 'themes')


def email_linkifying(source: str) -> list[int]:
    """The lines that pass `parse_email` as anything but a plain False."""
    return [
        node.value.lineno
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.keyword)
        and node.arg == 'parse_email'
        and not (isinstance(node.value, ast.Constant) and node.value.value is False)
    ]


class BleachEmailLinkifyTests(SimpleTestCase):
    def test_the_scan_sees_the_option(self):
        self.assertEqual(email_linkifying('bleach.linkify(t, parse_email=True)'), [1])
        self.assertEqual(email_linkifying('Linker(parse_email=flag)'), [1])
        self.assertEqual(email_linkifying('bleach.linkify(t, parse_email=False)'), [])

    def test_no_code_links_email_addresses_with_bleach(self):
        found = []
        for folder in _FOLDERS:
            for path in (Path(settings.BASE_DIR) / folder).rglob('*.py'):
                text = path.read_text(encoding='utf-8')
                if 'parse_email' in text and path != Path(__file__):
                    found += [f'{path}:{line}' for line in email_linkifying(text)]
        self.assertEqual(
            found, [], 'bleach parse_email can hang on a crafted text (GHSA-g75f-g53v-794x)'
        )
