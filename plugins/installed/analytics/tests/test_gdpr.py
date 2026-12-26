"""What an erasure leaves of a person's visits, and what an export hands them."""

from django.contrib.auth import get_user_model
from django.test import TestCase

from plugins.installed.analytics.gdpr import on_customer_anonymise, on_customer_export
from plugins.installed.analytics.models import AnalyticsEvent, AnalyticsSession


class AnalyticsErasureTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='ann', email='ann@shop.test', password='x-not-a-real-one'
        )
        self.session = AnalyticsSession.objects.create(
            cookie_id='c-ann', customer=self.user, landing_url='/search/?q=ann+berg'
        )
        # Seen before sign-in: the visit is hers, the event names nobody.
        self.early = AnalyticsEvent.objects.create(
            name='search', session=self.session, url='/search/?q=ann+berg', search_query='ann berg'
        )
        self.later = AnalyticsEvent.objects.create(
            name='page',
            session=self.session,
            customer=self.user,
            url='/products/?email=ann@shop.test',
        )
        other = AnalyticsSession.objects.create(cookie_id='c-other')
        self.others = AnalyticsEvent.objects.create(
            name='search', session=other, url='/search/?q=lamp', search_query='lamp'
        )

    def test_the_export_holds_what_she_did_before_signing_in(self):
        events = on_customer_export({}, customer=self.user)['activity.json']['events']
        self.assertEqual({e['name'] for e in events}, {'search', 'page'})
        self.assertEqual(len(events), 2)

    def test_erasure_reaches_her_visit_from_before_sign_in(self):
        on_customer_anonymise(customer=self.user)
        self.early.refresh_from_db()
        self.assertEqual(self.early.search_query, '')
        self.assertEqual(self.early.url, '/search/')

    def test_erasure_drops_the_query_string_of_each_address(self):
        on_customer_anonymise(customer=self.user)
        self.later.refresh_from_db()
        self.session.refresh_from_db()
        self.assertEqual(self.later.url, '/products/')
        self.assertIsNone(self.later.customer)
        self.assertEqual(self.session.landing_url, '/search/')

    def test_another_visitor_keeps_theirs(self):
        on_customer_anonymise(customer=self.user)
        self.others.refresh_from_db()
        self.assertEqual(self.others.search_query, 'lamp')
        self.assertEqual(self.others.url, '/search/?q=lamp')
