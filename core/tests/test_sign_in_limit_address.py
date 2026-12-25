"""allauth limits sign-in attempts per address (v0.238.6). Behind the proxies
every visitor shares one peer address, so it must count the visitor's own."""

from __future__ import annotations

from django.test import RequestFactory, SimpleTestCase

from core.auth.adapters import AccountAdapter


class SignInLimitAddressTests(SimpleTestCase):
    def test_the_limit_counts_the_visitor_not_the_proxy(self):
        request = RequestFactory().post(
            '/auth/login/', REMOTE_ADDR='10.0.1.5', HTTP_CF_CONNECTING_IP='203.0.113.9'
        )
        self.assertEqual(AccountAdapter().get_client_ip(request), '203.0.113.9')

    def test_two_visitors_behind_one_proxy_are_two_addresses(self):
        adapter = AccountAdapter()
        seen = {
            adapter.get_client_ip(
                RequestFactory().post(
                    '/auth/login/', REMOTE_ADDR='10.0.1.5', HTTP_X_FORWARDED_FOR=address
                )
            )
            for address in ('203.0.113.1', '203.0.113.2')
        }
        self.assertEqual(len(seen), 2)

    def test_a_header_that_is_no_address_falls_back_to_the_peer(self):
        request = RequestFactory().post(
            '/auth/login/', REMOTE_ADDR='10.0.1.5', HTTP_CF_CONNECTING_IP='not an address'
        )
        self.assertEqual(AccountAdapter().get_client_ip(request), '10.0.1.5')
