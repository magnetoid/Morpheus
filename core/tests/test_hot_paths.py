"""Work a warm request used to repeat (v0.243.1).

Each test counts the thing that was repeated: a query, a cache round trip, a
serialisation. The behaviour around it is covered where it always was.
"""

# ruff: noqa: PLC0415
from __future__ import annotations

from unittest import mock

from django.core.cache import cache
from django.db import connection, transaction
from django.http import HttpResponse
from django.test import RequestFactory, TestCase, TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext

from core.errors.context import current_request


def _in_request(case, path='/'):
    request = RequestFactory().get(path)
    token = current_request.set(request)
    case.addCleanup(current_request.reset, token)
    return request


class FireSerialisesOnlyForAReaderTests(TestCase):
    def setUp(self):
        cache.delete('core:has_active_webhooks')
        self.addCleanup(cache.delete, 'core:has_active_webhooks')

    def test_no_endpoint_and_no_outbox_means_no_serialisation(self):
        from core.hooks import hook_registry

        with (
            mock.patch.dict('os.environ', {'NATS_URL': ''}),
            mock.patch.object(hook_registry, '_serialize_payload') as serialise,
        ):
            hook_registry.fire('hot.path.event', thing=1)
        serialise.assert_not_called()

    def test_an_endpoint_for_another_event_means_no_serialisation(self):
        from core.hooks import hook_registry
        from core.models import WebhookEndpoint

        WebhookEndpoint.objects.create(
            name='t',
            url='https://example.com/h',
            secret='s',
            events=['other.event'],
            is_active=True,
        )
        with (
            mock.patch.dict('os.environ', {'NATS_URL': ''}),
            mock.patch.object(hook_registry, '_serialize_payload') as serialise,
        ):
            hook_registry.fire('hot.path.event', thing=1)
        serialise.assert_not_called()

    def test_a_subscribed_endpoint_still_gets_the_payload(self):
        from core.hooks import hook_registry
        from core.models import WebhookEndpoint

        WebhookEndpoint.objects.create(
            name='t', url='https://example.com/h', secret='s', events=['*'], is_active=True
        )
        with (
            mock.patch.object(hook_registry, '_deliver_one') as deliver,
            self.captureOnCommitCallbacks(execute=True),
        ):
            hook_registry.fire('hot.path.event', thing=1)
        self.assertEqual(deliver.call_args.args[1:], ('hot.path.event', {'thing': 1}))

    def test_an_unserialisable_payload_is_logged_when_somebody_would_read_it(self):
        from core.hooks import hook_registry
        from core.models import WebhookEndpoint

        WebhookEndpoint.objects.create(
            name='t', url='https://example.com/h', secret='s', events=['*'], is_active=True
        )
        with (
            mock.patch.object(hook_registry, '_serialize_payload', side_effect=TypeError('no')),
            mock.patch.object(hook_registry, '_deliver_one') as deliver,
            self.assertLogs('morpheus.hooks', level='ERROR'),
            self.captureOnCommitCallbacks(execute=True),
        ):
            hook_registry.fire('hot.path.event', thing=object())
        deliver.assert_not_called()


@override_settings(MORPHEUS_RATELIMIT_ENABLED=True, MORPHEUS_RATELIMIT_PER_MINUTE=3)
class RateLimitOneRoundTripTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def _call(self, mw):
        request = RequestFactory().get('/some/page/', REMOTE_ADDR='203.0.113.9')
        return mw(request)

    def test_a_counted_request_reads_the_counter_once(self):
        from core.ratelimit import RateLimitMiddleware

        mw = RateLimitMiddleware(lambda r: HttpResponse('ok'))
        self._call(mw)  # creates the counter
        with (
            mock.patch.object(cache, 'get', wraps=cache.get) as get,
            mock.patch.object(cache, 'incr', wraps=cache.incr) as incr,
        ):
            self.assertEqual(self._call(mw).status_code, 200)
        self.assertEqual((get.call_count, incr.call_count), (0, 1))

    def test_the_limit_is_still_exact(self):
        from core.ratelimit import RateLimitMiddleware

        mw = RateLimitMiddleware(lambda r: HttpResponse('ok'))
        codes = [self._call(mw).status_code for _ in range(5)]
        self.assertEqual(codes, [200, 200, 200, 429, 429])


class ConfigReadOutsideATransactionTests(TransactionTestCase):
    def _statements(self, plugin):
        plugin.invalidate_config_cache()
        with CaptureQueriesContext(connection) as ctx:
            plugin.get_config()
        return [q['sql'].split()[0].upper() for q in ctx.captured_queries]

    def test_a_bare_read_opens_no_transaction(self):
        from plugins.registry import app_registry

        self.assertEqual(self._statements(app_registry.get('catalog')), ['SELECT'])

    def test_inside_a_transaction_the_read_keeps_its_savepoint(self):
        from plugins.registry import app_registry

        with transaction.atomic():
            statements = self._statements(app_registry.get('catalog'))
        self.assertEqual(statements[0], 'SAVEPOINT')
        self.assertIn('SELECT', statements)

    def test_a_theme_reads_the_same_way(self):
        from themes.registry import theme_registry

        theme = theme_registry.active
        theme._config_cache = None
        with CaptureQueriesContext(connection) as ctx:
            theme.get_config()
        self.assertEqual([q['sql'].split()[0].upper() for q in ctx.captured_queries], ['SELECT'])


class OneReadPerRequestTests(TestCase):
    def test_store_identity_reads_the_settings_row_once(self):
        from core import brand
        from core.models import StoreSettings
        from core.utils import site

        StoreSettings.objects.create(store_name='Shop', contact_email='a@example.test')
        _in_request(self)
        with CaptureQueriesContext(connection) as ctx:
            site.store_name()
            site.store_name()
            site.store_logo_url()
            brand.brand()
        rows = [q for q in ctx.captured_queries if 'core_storesettings' in q['sql']]
        self.assertLessEqual(len(rows), 1)

    def test_the_gdpr_switch_costs_no_cache_read_in_a_request(self):
        from core.context_processors import _gdpr_enabled
        from core.models import StoreSettings

        StoreSettings.objects.create(store_name='Shop', gdpr_enabled=False)
        _in_request(self)
        with mock.patch.object(cache, 'get', wraps=cache.get) as get:
            self.assertFalse(_gdpr_enabled())
            self.assertFalse(_gdpr_enabled())
        get.assert_not_called()

    def test_the_image_frame_reads_catalog_settings_once(self):
        from core.images import configured_display_settings
        from plugins.registry import app_registry

        catalog = app_registry.get('catalog')
        for key in ('image_aspect_ratio', 'image_fit'):
            self.addCleanup(catalog.set_config, key, (catalog.get_config() or {}).get(key, ''))
        catalog.set_config('image_aspect_ratio', 'square')
        catalog.set_config('image_fit', 'contain')
        with CaptureQueriesContext(connection) as ctx:
            answer = configured_display_settings()
        reads = [q for q in ctx.captured_queries if 'plugins_pluginconfig' in q['sql']]
        self.assertEqual(len(reads), 1)
        self.assertEqual((answer['key'], answer['fit']), ('square', 'contain'))

    def test_the_enforcement_mode_is_read_once_per_request(self):
        from core import authz

        _in_request(self)
        with CaptureQueriesContext(connection) as ctx:
            first = authz.enforcement_mode()
            second = authz.enforcement_mode()
        reads = [q for q in ctx.captured_queries if 'plugins_pluginconfig' in q['sql']]
        self.assertEqual((len(reads), first), (1, second))

    def test_a_mode_saved_in_the_request_is_seen_in_the_request(self):
        from core import authz
        from plugins.registry import app_registry

        rbac = app_registry.get('rbac')
        self.addCleanup(
            rbac.set_config,
            'enforcement_mode',
            (rbac.get_config() or {}).get('enforcement_mode', 'log'),
        )
        _in_request(self)
        self.assertIn(authz.enforcement_mode(), ('off', 'log', 'enforce'))
        rbac.set_config('enforcement_mode', 'off')
        self.assertEqual(authz.enforcement_mode(), 'off')
        rbac.set_config('enforcement_mode', 'enforce')
        self.assertEqual(authz.enforcement_mode(), 'enforce')

    def test_outside_a_request_the_mode_is_read_every_time(self):
        from core import authz

        with CaptureQueriesContext(connection) as ctx:
            authz.enforcement_mode()
            authz.enforcement_mode()
        reads = [q for q in ctx.captured_queries if 'plugins_pluginconfig' in q['sql']]
        self.assertEqual(len(reads), 2)

    def test_translatable_content_is_asked_once_per_request(self):
        from core.hooks import hook_registry
        from core.i18n import services

        _in_request(self)
        with mock.patch.object(hook_registry, 'filter', wraps=hook_registry.filter) as asked:
            first = services.translatable_specs()
            second = services.translatable_specs()
        self.assertEqual(asked.call_count, 1)
        self.assertEqual(first, second)

    def test_a_failed_answer_is_not_kept(self):
        from core.hooks import hook_registry
        from core.i18n import services

        _in_request(self)
        with (
            mock.patch.object(hook_registry, 'filter', side_effect=RuntimeError('x')),
            self.assertLogs('morpheus.i18n', level='WARNING'),
        ):
            self.assertEqual(services.translatable_specs(), [])
        self.assertTrue(services.translatable_specs())


class ParsedOnceTests(TestCase):
    def setUp(self):
        from api import parsing

        parsing._kept.cache_clear()
        self.addCleanup(parsing._kept.cache_clear)

    def test_one_query_text_is_parsed_once(self):
        from api import parsing

        a = parsing.parsed_document('{ products { id } }')
        b = parsing.parsed_document('{ products { id } }')
        self.assertIs(a, b)
        self.assertEqual(parsing._kept.cache_info().misses, 1)

    def test_text_that_does_not_parse_answers_none(self):
        from api import parsing

        self.assertIsNone(parsing.parsed_document('{ nope'))

    def test_a_long_text_is_parsed_and_never_kept(self):
        from api import parsing

        long_query = '{ products { id ' + 'name ' * 1000 + '} }'
        self.assertIsNotNone(parsing.parsed_document(long_query))
        self.assertEqual(parsing._kept.cache_info().currsize, 0)


class ChannelInOneReadTests(TestCase):
    def setUp(self):
        from core.models import StoreChannel

        self.default = StoreChannel.objects.create(
            slug='main', name='Main', domain='main.example.test', is_default=True
        )
        self.other = StoreChannel.objects.create(
            slug='b2b', name='B2B', domain='b2b.example.test', is_default=False
        )
        self.closed = StoreChannel.objects.create(
            slug='old', name='Old', domain='old.example.test', is_active=False
        )

    def _resolve(self, host):
        from core.models import StoreChannel

        request = RequestFactory().get('/', HTTP_HOST=host)
        with self.settings(ALLOWED_HOSTS=['*']), CaptureQueriesContext(connection) as ctx:
            channel = StoreChannel.resolve_for_request(request)
        return channel, len(ctx.captured_queries)

    def test_a_host_no_channel_names_gets_the_default_in_one_read(self):
        self.assertEqual(self._resolve('elsewhere.example.test'), (self.default, 1))

    def test_a_channel_s_own_host_gets_it(self):
        self.assertEqual(self._resolve('b2b.example.test'), (self.other, 1))

    def test_a_switched_off_channel_s_host_gets_the_default(self):
        self.assertEqual(self._resolve('old.example.test'), (self.default, 1))

    def test_no_default_gets_the_first_by_name(self):
        from core.models import StoreChannel

        StoreChannel.objects.update(is_default=False)
        self.assertEqual(self._resolve('elsewhere.example.test')[0].slug, 'b2b')

    def test_no_request_gets_the_default(self):
        from core.models import StoreChannel

        self.assertEqual(StoreChannel.resolve_for_request(None), self.default)
