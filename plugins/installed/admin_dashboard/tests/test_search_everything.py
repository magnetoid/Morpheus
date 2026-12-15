"""The search box reaches every part of the store (v0.221.0): records that live only
in a list, the text inside a record, the store's own settings, what can be created,
and everything past a section's first five."""

from __future__ import annotations

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import resolve
from django.utils import timezone
from djmoney.money import Money

from plugins import dashboard_search as ds
from plugins.installed.admin_dashboard.tests.test_dashboard_search_records import search


class SearchCase(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser(
            username='finder', email='finder@example.com', password='x'
        )
        self.client = Client()
        self.client.force_login(self.user)

    def assertFinds(self, q, section, url, *, opens=True):
        hits = [h for h in search(self.client, q) if h['section'] == section]
        self.assertIn(url, [h['url'] for h in hits], f'{q!r} in {section}: {hits}')
        resolve(url.split('?')[0].split('#')[0])
        if opens and url.startswith('/dashboard/'):
            page = self.client.get(url.split('#')[0])
            self.assertEqual(page.status_code, 200, url)
            return page
        return None

    def product(self, **kw):
        from plugins.installed.catalog.models import Product

        kw = {'name': 'Quiet Atlas', 'slug': 'quiet-atlas', 'sku': 'QA-1', **kw}
        return Product.objects.create(price=Money(10, 'USD'), **kw)

    def order(self, **kw):
        from plugins.installed.orders.models import Order

        kw = {'order_number': 'ZQ1042', 'email': 'buyer@example.com', **kw}
        return Order.objects.create(subtotal=Money(10, 'USD'), total=Money(10, 'USD'), **kw)


class OnlyInAListTests(SearchCase):
    """A record with no page of its own opens its list showing just that record."""

    def test_a_review(self):
        from plugins.installed.catalog.models import Review

        p = self.product()
        hit = Review.objects.create(
            product=p, customer=self.user, rating=5, title='Zebrafinch joy', body='Lovely'
        )
        other = get_user_model().objects.create_user(username='o', email='o@example.com')
        Review.objects.create(product=p, customer=other, rating=1, title='Other words', body='-')
        url = f'/dashboard/reviews/?only={hit.pk}'
        page = self.assertFinds('zebrafinch joy', 'Reviews', url)
        self.assertContains(page, 'Zebrafinch joy')
        self.assertNotContains(page, 'Other words')
        self.assertContains(page, 'Show all')

    def test_a_record_that_is_gone_shows_the_whole_list(self):
        from plugins.installed.catalog.models import Review

        Review.objects.create(
            product=self.product(), customer=self.user, rating=5, title='Zebrafinch joy', body='x'
        )
        for bad in ('nope', '00000000-0000-4000-8000-000000000000'):
            page = self.client.get('/dashboard/reviews/', {'only': bad})
            self.assertContains(page, 'Zebrafinch joy')

    def test_a_subscriber_and_a_campaign(self):
        from plugins.installed.marketing.models import EmailCampaign
        from plugins.installed.newsletter.models import NewsletterSubscriber

        s = NewsletterSubscriber.objects.create(email='zq.reader@example.com')
        c = EmailCampaign.objects.create(name='Zebrafinch letter', subject='Hello')
        self.assertFinds('zq.reader', 'Newsletter', f'/dashboard/newsletter/?only={s.pk}')
        self.assertFinds(
            'zebrafinch letter', 'Newsletter', f'/dashboard/newsletter/campaigns/{c.pk}/'
        )

    def test_a_subscription(self):
        from plugins.installed.subscriptions.models import Plan, Subscription

        plan = Plan.objects.create(name='Club', slug='club', price=Money(5, 'USD'))
        sub = Subscription.objects.create(customer=self.user, plan=plan)
        self.assertFinds(
            'finder@example', 'Subscriptions', f'/dashboard/subscriptions/?only={sub.pk}'
        )

    def test_crm_deals_tasks_and_notes(self):
        from django.contrib.contenttypes.models import ContentType

        from plugins.installed.crm.models import (
            CrmTask,
            CustomerNote,
            Deal,
            Pipeline,
            PipelineStage,
        )

        pipeline = Pipeline.objects.create(name='Sales', is_default=True)
        stage = PipelineStage.objects.create(pipeline=pipeline, name='New', order=1)
        deal = Deal.objects.create(
            name='Zebrafinch order', pipeline=pipeline, stage=stage, value=Money(5, 'USD')
        )
        task = CrmTask.objects.create(
            title='Call zebrafinch ltd',
            due_at=timezone.now(),
            subject_type=ContentType.objects.get_for_model(Deal),
            subject_id=str(deal.pk),
        )
        CustomerNote.objects.create(customer=self.user, body='Prefers zebrafinch paper')
        self.assertFinds('zebrafinch order', 'CRM', f'/dashboard/crm/pipeline/?only={deal.pk}')
        self.assertFinds('call zebrafinch', 'CRM', f'/dashboard/crm/tasks/?only={task.pk}')
        self.assertFinds(
            'zebrafinch paper', 'CRM', f'/dashboard/customers/{self.user.pk}/', opens=False
        )

    def test_partners_money(self):
        from plugins.installed.affiliates.models import (
            Affiliate,
            AffiliateLink,
            AffiliatePayout,
            AffiliateProgram,
        )
        from plugins.installed.catalog.models import Vendor
        from plugins.installed.marketplace.models import VendorApplication, VendorPayout

        program = AffiliateProgram.objects.create(name='P', slug='p')
        aff = Affiliate.objects.create(program=program, user=self.user, handle='h')
        paid = AffiliatePayout.objects.create(
            affiliate=aff, amount=Money(5, 'USD'), external_reference='ZQAFF-9'
        )
        link = AffiliateLink.objects.create(affiliate=aff, code='zqlink', label='Zebrafinch')
        vendor = Vendor.objects.create(name='V', slug='v')
        out = VendorPayout.objects.create(
            vendor=vendor, amount=Money(5, 'USD'), external_reference='ZQVEN-9'
        )
        ask = VendorApplication.objects.create(
            user=self.user, business_name='Zebrafinch works', contact_email='w@example.com'
        )
        a, m = '/dashboard/apps/affiliates', '/dashboard/apps/marketplace'
        self.assertFinds('ZQAFF', 'Affiliates', f'{a}/payouts/?only={paid.pk}')
        self.assertFinds('zqlink', 'Affiliates', f'{a}/links/?only={link.pk}')
        self.assertFinds('ZQVEN', 'Vendors', f'{m}/payouts/?only={out.pk}')
        self.assertFinds('zebrafinch works', 'Vendors', f'{m}/applications/?only={ask.pk}')

    def test_content_blocks_and_forms(self):
        from plugins.installed.cms.models import Block, Form

        block = Block.objects.create(key='zf-banner', label='Zebrafinch banner', body='-')
        form = Form.objects.create(key='zf-form', label='Zebrafinch form')
        c = '/dashboard/apps/cms'
        self.assertFinds('zebrafinch banner', 'Content', f'{c}/blocks/?only={block.pk}')
        self.assertFinds('zebrafinch form', 'Content', f'{c}/forms/?only={form.pk}')

    def test_seo_lists(self):
        from plugins.installed.seo.models import NotFoundLog, TrackedKeyword

        lost = NotFoundLog.objects.create(path='/zebrafinch-gone/')
        word = TrackedKeyword.objects.create(keyword='zebrafinch books')
        self.assertFinds('zebrafinch-gone', 'SEO', f'/dashboard/seo/not-found/?only={lost.pk}')
        self.assertFinds('zebrafinch books', 'SEO', f'/dashboard/seo/keywords/?only={word.pk}')

    def test_a_webhook_delivery(self):
        from core.models import WebhookEndpoint
        from plugins.installed.webhooks_ui.models import WebhookDelivery

        hook = WebhookEndpoint.objects.create(name='H', url='https://example.com/h')
        sent = WebhookDelivery.objects.create(
            endpoint=hook, event_name='order.placed', payload={}, error_message='ZQ refused'
        )
        self.assertFinds(
            'zq refused', 'Webhooks', f'/dashboard/webhooks/deliveries/?only={sent.pk}'
        )

    def test_fields_stories_videos_and_notifications(self):
        from django.contrib.contenttypes.models import ContentType

        from plugins.installed.metafields.models import Metafield
        from plugins.installed.notifications_center.models import Notification
        from plugins.installed.product_videos.models import ProductVideo

        p = self.product()
        field = Metafield.objects.create(
            content_type=ContentType.objects.get_for_model(p),
            object_id=str(p.pk),
            namespace='specs',
            key='zebrafinch_size',
        )
        ProductVideo.objects.create(product=p, title='Zebrafinch film')
        mine = Notification.objects.create(user=self.user, title='Zebrafinch alert')
        other = get_user_model().objects.create_user(username='o', email='o@example.com')
        Notification.objects.create(user=other, title='Zebrafinch secret')
        self.assertFinds(
            'zebrafinch_size', 'Custom fields', f'/dashboard/metafields/{field.pk}/edit/'
        )
        self.assertFinds('zebrafinch film', 'Videos', f'/dashboard/products/{p.pk}/')
        self.assertFinds(
            'zebrafinch alert',
            'Notifications',
            f'/dashboard/apps/notifications_center/all/?only={mine.pk}',
        )
        self.assertFalse(
            [h for h in search(self.client, 'zebrafinch secret') if h['kind'] == 'notification']
        )


class OrderAndMoneyTests(SearchCase):
    def test_one_order_with_many_items_does_not_hide_the_others(self):
        from plugins.installed.orders.models import OrderItem

        orders = [
            self.order(order_number=f'M{n}', email=f'n{n}@zebrafinch.test', staff_notes='Marmot')
            for n in range(3)
        ]
        for o in orders:  # whichever is listed first
            OrderItem.objects.bulk_create(
                OrderItem(
                    order=o,
                    product_name=f'Thing {n}',
                    quantity=1,
                    unit_price=Money(1, 'USD'),
                    total_price=Money(1, 'USD'),
                )
                for n in range(30)
            )
        for q in ('zebrafinch', 'marmot'):  # a field, then the text pass
            found = {h['url'] for h in search(self.client, q) if h['section'] == 'Orders'}
            self.assertEqual(len(found), 3, q)

    def test_an_order_by_what_is_in_it_or_written_on_it(self):
        from plugins.installed.orders.models import Fulfillment, OrderItem

        o = self.order(
            staff_notes='Wrap in zebrafinch paper',
            shipping_address={'city': 'Zabljak', 'phone': '+38269555'},
        )
        OrderItem.objects.create(
            order=o,
            product_name='Marmot Field Guide',
            quantity=1,
            unit_price=Money(10, 'USD'),
            total_price=Money(10, 'USD'),
        )
        Fulfillment.objects.create(order=o, tracking_number='TRK-ZQ-1')
        for q in ('marmot field', 'zebrafinch paper', 'zabljak', '+38269555', 'TRK-ZQ'):
            self.assertFinds(q, 'Orders', '/dashboard/orders/ZQ1042/')

    def test_a_payment_by_the_gateways_id(self):
        from plugins.installed.payments.models import PaymentTransaction

        PaymentTransaction.objects.create(
            order=self.order(),
            amount=Money(10, 'USD'),
            provider='stripe',
            provider_transaction_id='pi_zq123',
        )
        self.assertFinds('pi_zq123', 'Payments', '/dashboard/orders/ZQ1042/')

    def test_a_customer_by_address(self):
        from plugins.installed.customers.models import Address

        c = get_user_model().objects.create_user(username='a', email='a@example.com')
        for kind in ('shipping', 'billing'):
            Address.objects.create(
                customer=c,
                address_type=kind,
                first_name='A',
                last_name='B',
                address_line1='Zebrafinch street 4',
                city='Budva',
                country='ME',
            )
        hits = [h for h in search(self.client, 'zebrafinch street') if h['kind'] == 'customer']
        self.assertEqual([h['url'] for h in hits], [f'/dashboard/customers/{c.pk}/'])


class TextInsideTests(SearchCase):
    def test_a_description_is_read_and_quoted(self):
        p = self.product(description='<p>A history of the <b>zebrafinch</b> &amp; its song.</p>')
        (hit,) = [h for h in search(self.client, 'zebrafinch') if h['section'] == 'Products']
        self.assertEqual(hit['url'], f'/dashboard/products/{p.pk}/')
        self.assertIn('history of the zebrafinch & its song', hit['hint'])

    def test_a_name_comes_before_a_mention(self):
        self.product(name='Aardvark', slug='a', sku='A', description='mentions the zebrafinch')
        self.product(name='Zebrafinch', slug='z', sku='Z')
        hits = [h['label'] for h in search(self.client, 'zebrafinch') if h['section'] == 'Products']
        self.assertEqual(hits, ['Zebrafinch', 'Aardvark'])

    def test_a_page_a_mail_and_a_chat(self):
        from plugins.installed.cms.models import Page
        from plugins.installed.crm.models import (
            ChatMessage,
            ChatThread,
            MailAccount,
            MailMessage,
        )

        page = Page.objects.create(title='Care', slug='care', body='<p>Feed the zebrafinch.</p>')
        box = MailAccount.objects.create(label='Shop', email_address='shop@example.com')
        mail = MailMessage.objects.create(
            account=box,
            direction='in',
            from_address='a@example.com',
            subject='Hi',
            body_text='Where is my zebrafinch?',
        )
        chat = ChatThread.objects.create(email='c@example.com', subject='Chat')
        ChatMessage.objects.create(thread=chat, sender='customer', body='One zebrafinch please')
        self.assertFinds('zebrafinch', 'Content', f'/dashboard/cms/pages/{page.pk}/edit/')
        self.assertFinds('zebrafinch', 'CRM', f'/dashboard/crm/inbox/{mail.pk}/', opens=False)
        self.assertFinds('zebrafinch', 'CRM', f'/dashboard/crm/chat/{chat.pk}/')

    def test_accents_do_not_matter(self):
        self.product(name='Čokoladna šuma', slug='cs')
        for q in ('cokoladna suma', 'čokoladna', 'COKOLADNA'):
            labels = [h['label'] for h in search(self.client, q)]
            self.assertIn('Čokoladna šuma', labels, q)

    def test_odd_characters_are_text(self):
        self.product(name='C++ (2nd) [draft] 50%', slug='cpp')
        for q in ('c++', '(2nd)', '[draft]', '50%'):
            self.assertIn('C++ (2nd) [draft] 50%', [h['label'] for h in search(self.client, q)], q)
        for q in ('\\', '(', '[', '*', '.', '^$'):
            self.assertEqual(
                self.client.get('/dashboard/palette/search/', {'q': q}).status_code, 200
            )


class LindaAndSystemTests(SearchCase):
    def test_your_own_chats_only(self):
        from core.assistant.models import AssistantConversation, AssistantMessage

        other = get_user_model().objects.create_user(username='o', email='o@example.com')
        mine = AssistantConversation.objects.create(key='user:x:chat:1', user=self.user, title='T')
        theirs = AssistantConversation.objects.create(
            key='user:y:chat:2', user=other, title='Zebrafinch plans'
        )
        for chat in (mine, theirs):
            AssistantMessage.objects.create(
                conversation=chat, role='user', content='Order a zebrafinch'
            )
        self.assertFinds('zebrafinch', 'Linda', f'/dashboard/assistant/?c={mine.pk}')
        self.assertNotIn(str(theirs.pk), str(search(self.client, 'zebrafinch')))

    def test_the_floating_windows_chat_is_yours_too(self):
        from core.assistant.chats import running_thread
        from core.assistant.models import AssistantMessage

        chat = running_thread(self.user)
        AssistantMessage.objects.create(
            conversation=chat, role='user', content='Order a zebrafinch'
        )
        self.assertFinds('zebrafinch', 'Linda', f'/dashboard/assistant/?c={chat.pk}')

    def test_automations_and_reports(self):
        from core.assistant.models import CodeProposal
        from plugins.installed.agent_core.models import BackgroundAgent

        job = BackgroundAgent.objects.create(
            name='Zebrafinch digest', agent_name='linda', prompt='Sum up'
        )
        report = CodeProposal.objects.create(title='Zebrafinch bug', problem='x')
        self.assertFinds(
            'zebrafinch digest', 'Linda', f'/dashboard/agents/background/?only={job.pk}'
        )
        self.assertFinds('zebrafinch bug', 'Linda', f'/dashboard/agents/reports/?only={report.pk}')

    def test_an_error_and_the_audit_log(self):
        from core.audit import record
        from core.errors.models import ErrorEvent

        for _ in range(3):
            ErrorEvent.objects.create(
                fingerprint='zqfp', exception_class='ValueError', message='zebrafinch is None'
            )
        record(event_type='zebrafinch.moved', target='product/1')
        self.assertFinds('zebrafinch is', 'Errors', '/dashboard/errors/zqfp/')
        self.assertFinds(
            'zebrafinch.moved', 'Audit log', '/dashboard/observability/audit/?q=zebrafinch.moved'
        )


class SettingsAndActionsTests(SearchCase):
    def urls(self, q, section=None):
        return [h['url'] for h in search(self.client, q) if section in (None, h['section'])]

    def test_the_stores_own_settings(self):
        self.assertIn('/dashboard/settings/general/#id_store_name', self.urls('store name'))
        self.assertIn('/dashboard/settings/notifications/#id_smtp_host', self.urls('smtp host'))
        page = self.client.get('/dashboard/settings/notifications/')
        self.assertContains(page, 'id="id_smtp_host"')

    def test_the_themes_options(self):
        from unittest.mock import patch

        from themes.registry import theme_registry

        schema = {'properties': {'hero': {'type': 'string', 'title': 'Zebrafinch headline'}}}
        with patch.object(theme_registry.active, 'get_config_schema', return_value=schema):
            page = '/dashboard/apps/storefront/theme/'
            self.assertIn(f'{page}#f-theme-hero', self.urls('zebrafinch headline'))
            self.assertContains(self.client.get(page), 'id="f-theme-hero"')

    def test_a_setting_by_one_of_its_choices(self):
        # rbac's enforcement offers "enforce"; nothing in its title says so.
        self.assertIn(
            '/dashboard/settings/rbac/#f-rbac-enforcement_mode', self.urls('roles enforce')
        )

    def test_what_can_be_created(self):
        for q, url in {
            'new coupon': '/dashboard/marketing/coupons/new/',
            'new page': '/dashboard/cms/pages/new/',
            'create promotion': '/dashboard/promotions/new/',
            'add workflow': '/dashboard/workflows/new/',
            'new campaign': '/dashboard/newsletter/campaigns/new/',
            'new role': '/dashboard/team/roles/new/',
            'new collection': '/dashboard/collections/new/',
        }.items():
            self.assertIn(url, self.urls(q), q)
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_linda_can_be_asked(self):
        self.assertIn('/dashboard/assistant/?ask=why%20%26%20how', self.urls('why & how'))


class ShowAllTests(SearchCase):
    def setUp(self):
        super().setUp()
        for n in range(12):
            self.product(name=f'Zebrafinch {n:02}', slug=f'z{n}', sku=f'Z{n}')

    def get(self, **params):
        return self.client.get('/dashboard/palette/search/', params).json()['hits']

    def test_a_full_section_offers_the_rest(self):
        rows = [h for h in self.get(q='zebrafinch') if h['section'] == 'Products']
        self.assertEqual([h['kind'] for h in rows], ['product'] * 5 + ['more'])
        self.assertEqual(rows[-1]['label'], 'More in Products')

    def test_it_lists_them_all(self):
        rows = self.get(q='zebrafinch', section='Products')
        self.assertEqual(len(rows), 12)
        self.assertEqual({h['section'] for h in rows}, {'Products'})

    def test_a_short_section_offers_nothing_more(self):
        self.assertFalse([h for h in self.get(q='zebrafinch 07') if h['kind'] == 'more'])


class OnlyHelperTests(TestCase):
    def test_every_list_url_it_builds(self):
        class Row:
            pk = 'abc'

        self.assertEqual(ds.one('/dashboard/x/', Row()), '/dashboard/x/?only=abc')
        self.assertEqual(
            ds.one('/dashboard/x/?status=all', Row()), '/dashboard/x/?status=all&only=abc'
        )
