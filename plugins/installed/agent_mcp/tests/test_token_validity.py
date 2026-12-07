"""Only a token that resolved marks its request as an API client (v0.205.0)."""

from __future__ import annotations

from unittest import mock

from django.test import RequestFactory, TestCase

from plugins.installed.agent_mcp.auth import apply_bearer_user

VIEWS = 'plugins.installed.agent_mcp.views._api_keys'


class TokenValidityTests(TestCase):
    def test_only_a_known_token_is_valid(self):
        for known, expected in (([], False), (['abc'], True)):
            request = RequestFactory().post('/graphql/', HTTP_AUTHORIZATION='Bearer abc')
            with mock.patch(VIEWS, return_value=known):
                self.assertIs(apply_bearer_user(request), expected)
            self.assertIs(request._morph_token_valid, expected)
