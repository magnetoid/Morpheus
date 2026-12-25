"""A page says which language it is written in, and the journal lists it there (v0.191.0).

Montenegro's journal holds about forty articles written in Serbian. Until v0.191.0
every page was assumed to be English: the Serbian articles sat in the English
journal under an English canonical, and /sr/journal/ listed every English article.
A page now carries `language` (blank = the store's default); a journal shows the
posts written in the page's language or translated into it.
"""

from __future__ import annotations

import datetime
import re

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.utils import timezone, translation

from core.i18n.services import content_languages, set_translation
from morpheus.core import ToolError
from plugins.installed.cms.models import Page
from plugins.installed.cms.services import journal_dict, journal_pages, link_translation

BILINGUAL = {'LANGUAGES': [('en', 'English'), ('sr', 'Srpski')], 'LANGUAGE_CODE': 'en'}


def _post(slug, title, *, language=''):
    return Page.objects.create(
        slug=slug,
        title=title,
        state='published',
        body=f'<p>{title} body.</p>',
        language=language,
        publish_at=timezone.now() - datetime.timedelta(days=1),
        metadata={'category': 'journal'},
    )


@override_settings(**BILINGUAL)
class JournalLanguageTests(TestCase):
    def setUp(self):
        cache.clear()
        self.english = _post('kotor-guide', 'Kotor guide')
        self.serbian = _post('vodic-za-kotor', 'Vodič za Kotor', language='sr')

    def _slugs(self, language):
        return {p.slug for p in journal_pages(language)}

    def test_each_journal_lists_its_own_language(self):
        self.assertEqual(self._slugs('en'), {'kotor-guide'})
        self.assertEqual(self._slugs('sr'), {'vodic-za-kotor'})

    def test_a_translated_post_joins_the_other_journal(self):
        for field, text in (('title', 'Kotor vodič'), ('body', '<p>Tekst.</p>')):
            set_translation(self.english, field, 'sr', text)
        self.assertEqual(self._slugs('sr'), {'kotor-guide', 'vodic-za-kotor'})

    def test_a_one_language_store_lists_everything(self):
        with self.settings(LANGUAGES=[('en', 'English')]):
            self.assertEqual(self._slugs('en'), {'kotor-guide', 'vodic-za-kotor'})

    def test_a_serbian_post_exists_in_serbian_only(self):
        self.assertEqual(content_languages(self.serbian), {'sr'})
        self.assertEqual(content_languages(self.english), {'en'})

    def _get(self, path):
        cache.clear()
        return Client().get(path)

    def _translate_the_english_post(self):
        for field, text in (('title', 'Kotor vodič'), ('body', '<p>Tekst.</p>')):
            set_translation(self.english, field, 'sr', text)

    def test_the_serbian_post_names_its_serbian_address(self):
        response = self._get('/sr/journal/vodic-za-kotor/')
        self.assertEqual(response.status_code, 200)
        head = response.content.decode().split('</head>', 1)[0]
        self.assertIn('rel="canonical" href="http://testserver/sr/journal/vodic-za-kotor/"', head)

    def test_the_serbian_post_moves_from_the_english_address_for_good(self):
        response = self._get('/journal/vodic-za-kotor/?utm_source=mail')
        self.assertRedirects(
            response,
            '/sr/journal/vodic-za-kotor/?utm_source=mail',
            status_code=301,
            fetch_redirect_response=False,
        )

    def test_an_english_post_is_not_served_as_serbian(self):
        # Not for good: the post joins /sr/ once somebody translates it.
        response = self._get('/sr/journal/kotor-guide/')
        self.assertRedirects(
            response, '/journal/kotor-guide/', status_code=302, fetch_redirect_response=False
        )
        self.assertEqual(self._get('/journal/kotor-guide/').status_code, 200)

    def test_a_translated_post_answers_in_both_languages(self):
        self._translate_the_english_post()
        self.assertEqual(self._get('/journal/kotor-guide/').status_code, 200)
        serbian = self._get('/sr/journal/kotor-guide/')
        self.assertEqual(serbian.status_code, 200)
        self.assertIn('Kotor vodič', serbian.content.decode())

    def test_a_one_language_store_serves_every_post_where_it_is(self):
        with self.settings(LANGUAGES=[('en', 'English')]):
            self.assertEqual(self._get('/journal/vodic-za-kotor/').status_code, 200)

    def test_the_amp_page_follows_the_post(self):
        self.assertRedirects(
            self._get('/journal/vodic-za-kotor/amp/'),
            '/sr/journal/vodic-za-kotor/amp/',
            status_code=301,
            fetch_redirect_response=False,
        )
        serbian = self._get('/sr/journal/vodic-za-kotor/amp/').content.decode()
        self.assertIn('href="http://testserver/sr/journal/vodic-za-kotor/"', serbian)

    def _switch_target(self, path, language):
        """Where the page's own language switcher takes a visitor."""
        page = self._get(path).content.decode()
        form = page.split('action="/i18n/setlang/"', 1)[1].split('</form>', 1)[0]
        fields = {}
        for tag in re.findall(r'<input[^>]*type="hidden"[^>]*>', form):
            name = re.search(r'name="([^"]*)"', tag).group(1)
            fields[name] = re.search(r'value="([^"]*)"', tag).group(1)
        response = Client().post('/i18n/setlang/', {**fields, 'language': language})
        return response.headers['Location']

    def test_the_switcher_opens_the_other_journal_when_the_post_is_not_in_it(self):
        # Sent to the same post, the visitor would be sent straight back.
        self.assertEqual(self._switch_target('/journal/kotor-guide/', 'sr'), '/sr/journal/')
        self.assertEqual(self._switch_target('/sr/journal/vodic-za-kotor/', 'en'), '/journal/')

    def test_the_switcher_keeps_a_translated_post(self):
        self._translate_the_english_post()
        self.assertEqual(
            self._switch_target('/journal/kotor-guide/', 'sr'), '/sr/journal/kotor-guide/'
        )

    def test_the_switcher_decides_by_the_language_chosen(self):
        self._translate_the_english_post()
        three = [('en', 'English'), ('sr', 'Srpski'), ('fr', 'Français')]
        with self.settings(LANGUAGES=three):
            self.assertEqual(
                self._switch_target('/journal/kotor-guide/', 'sr'), '/sr/journal/kotor-guide/'
            )
            self.assertEqual(self._switch_target('/journal/kotor-guide/', 'fr'), '/fr/journal/')
            self.assertEqual(self._switch_target('/sr/journal/kotor-guide/', 'fr'), '/fr/journal/')

    # ── two articles, one the translation of the other (v0.240.0) ──

    THREE = {'LANGUAGES': [*BILINGUAL['LANGUAGES'], ('fr', 'Français')]}

    def _link(self):
        link_translation(self.serbian, 'kotor-guide')
        self.serbian.save()

    def _alternates(self, path):
        head = self._get(path).content.decode().split('</head>', 1)[0]
        tags = re.findall(r'<link[^>]*hreflang=[^>]*>', head)
        return {
            re.search(r'hreflang="([^"]*)"', t).group(1): re.search(r'href="([^"]*)"', t).group(1)
            for t in tags
        }

    def test_the_switcher_opens_the_linked_translation(self):
        self._link()
        self.assertEqual(
            self._switch_target('/journal/kotor-guide/', 'sr'), '/sr/journal/vodic-za-kotor/'
        )
        self.assertEqual(
            self._switch_target('/sr/journal/vodic-za-kotor/', 'en'), '/journal/kotor-guide/'
        )

    def test_a_third_language_still_opens_its_journal(self):
        self._link()
        with self.settings(**self.THREE):
            self.assertEqual(self._switch_target('/journal/kotor-guide/', 'fr'), '/fr/journal/')

    def test_both_articles_name_the_same_alternates(self):
        self.assertEqual(self._alternates('/journal/kotor-guide/'), {})
        self._link()
        both = {
            'en': 'http://testserver/journal/kotor-guide/',
            'sr': 'http://testserver/sr/journal/vodic-za-kotor/',
            'x-default': 'http://testserver/journal/kotor-guide/',
        }
        self.assertEqual(self._alternates('/journal/kotor-guide/?utm_source=x'), both)
        self.assertEqual(self._alternates('/sr/journal/vodic-za-kotor/'), both)

    def test_two_translations_know_each_other(self):
        french = _post('guide-de-kotor', 'Guide de Kotor', language='fr')
        with self.settings(**self.THREE):
            self._link()
            link_translation(french, 'vodic-za-kotor')  # a translation stands for its original
            french.save()
            self.assertEqual(french.translation_of, self.english)
            self.assertEqual(
                self._switch_target('/sr/journal/vodic-za-kotor/', 'fr'),
                '/fr/journal/guide-de-kotor/',
            )

    def test_an_original_that_becomes_a_translation_brings_its_own_along(self):
        french = _post('guide-de-kotor', 'Guide de Kotor', language='fr')
        with self.settings(**self.THREE):
            link_translation(french, 'vodic-za-kotor')
            french.save()
            self._link()
        french.refresh_from_db()
        self.assertEqual(french.translation_of, self.english)

    def test_linking_back_changes_nothing(self):
        self._link()
        link_translation(self.english, 'vodic-za-kotor')
        self.english.save()
        self.english.refresh_from_db()
        self.assertIsNone(self.english.translation_of)

    def test_an_article_that_is_not_live_is_not_offered(self):
        self._link()
        for change in (
            {'state': 'draft'},
            {'publish_at': timezone.now() + datetime.timedelta(days=1)},
            {'metadata': {}},
        ):
            before = {k: getattr(self.serbian, k) for k in change}
            rows = Page.objects.filter(pk=self.serbian.pk)
            rows.update(**change)
            with self.subTest(change=change):
                self.assertEqual(self._alternates('/journal/kotor-guide/'), {})
                self.assertEqual(self._switch_target('/journal/kotor-guide/', 'sr'), '/sr/journal/')
            rows.update(**before)

    def test_what_cannot_be_linked_says_why(self):
        _post('kotor-food', 'Kotor food')
        for slug, why in (
            ('nowhere', 'no page'),
            ('kotor-food', 'same language'),
            ('kotor-guide', 'itself'),
        ):
            with self.subTest(slug=slug), self.assertRaisesRegex(ValueError, why):
                link_translation(self.english, slug)
        self._link()
        second = _post('jos-jedan-vodic', 'Još jedan vodič', language='sr')
        with self.assertRaisesRegex(ValueError, 'vodic-za-kotor.*same language'):
            link_translation(second, 'kotor-guide')

    def test_unlinking_and_deleting_leave_the_articles(self):
        self._link()
        link_translation(self.serbian, '')
        self.serbian.save()
        self.assertEqual(self._alternates('/journal/kotor-guide/'), {})
        self._link()
        self.english.delete()
        self.serbian.refresh_from_db()
        self.assertIsNone(self.serbian.translation_of)

    def test_a_reviewed_translation_wins_over_a_linked_article(self):
        self._link()
        self._translate_the_english_post()
        self.assertEqual(
            self._switch_target('/journal/kotor-guide/', 'sr'), '/sr/journal/kotor-guide/'
        )

    def test_alternates_agree_when_a_linked_language_is_translated_as_well(self):
        # The English post is readable in Serbian itself: it and the Serbian article
        # must not both claim to be the Serbian page of the same group.
        self._link()
        self._translate_the_english_post()
        english = {
            'en': 'http://testserver/journal/kotor-guide/',
            'sr': 'http://testserver/sr/journal/kotor-guide/',
            'x-default': 'http://testserver/journal/kotor-guide/',
        }
        self.assertEqual(self._alternates('/journal/kotor-guide/'), english)
        self.assertEqual(self._alternates('/sr/journal/kotor-guide/'), english)
        self.assertEqual(self._alternates('/sr/journal/vodic-za-kotor/'), {})
        # The reader still gets from the Serbian article to the English one.
        self.assertEqual(
            self._switch_target('/sr/journal/vodic-za-kotor/', 'en'), '/journal/kotor-guide/'
        )

    def test_every_page_of_a_group_names_the_same_page_per_language(self):
        french = _post('guide-de-kotor', 'Guide de Kotor', language='fr')
        with self.settings(**self.THREE):
            self._link()
            link_translation(french, 'kotor-guide')
            french.save()
            self._translate_the_english_post()
            english = self._alternates('/journal/kotor-guide/')
            self.assertEqual(english['sr'], 'http://testserver/sr/journal/kotor-guide/')
            self.assertEqual(english['fr'], 'http://testserver/fr/journal/guide-de-kotor/')
            self.assertEqual(self._alternates('/fr/journal/guide-de-kotor/'), english)
            self.assertEqual(self._alternates('/sr/journal/kotor-guide/'), english)

    def test_the_switcher_never_leaves_the_store(self):
        fields = {
            'language': 'sr',
            'next': '/journal/kotor-guide/',
            'next_languages': 'en',
            'next_otherwise': '/journal/',
            'next_in_sr': 'https://evil.example/',
        }
        response = Client().post('/i18n/setlang/', fields)
        self.assertNotIn('evil', response.headers['Location'])

    def test_the_index_pages(self):
        cache.clear()
        english = Client().get('/journal/').content.decode()
        self.assertIn('/journal/kotor-guide/', english)
        self.assertNotIn('vodic-za-kotor', english)
        cache.clear()
        serbian = Client().get('/sr/journal/').content.decode()
        self.assertIn('vodic-za-kotor', serbian)
        self.assertNotIn('/journal/kotor-guide/', serbian)

    def test_sitemaps_name_the_serbian_address_and_language(self):
        from plugins.installed.seo.services.sitemaps import (
            render_news_sitemap_xml,
            render_sitemap_xml,
        )

        sitemap = render_sitemap_xml()
        self.assertIn('/sr/journal/vodic-za-kotor/</loc>', sitemap)
        self.assertIn('/journal/kotor-guide/</loc>', sitemap)
        news = render_news_sitemap_xml()
        serbian = news.split('/sr/journal/vodic-za-kotor/', 1)[1].split('</url>', 1)[0]
        self.assertIn('<news:language>sr</news:language>', serbian)
        english = news.split('/journal/kotor-guide/', 1)[1].split('</url>', 1)[0]
        self.assertIn('<news:language>en</news:language>', english)


class DateLabelTests(TestCase):
    def test_reading_time_and_date_in_the_page_language(self):
        page = _post('dated', 'Dated')
        page.publish_at = datetime.datetime(2026, 7, 3, 9, 0, tzinfo=datetime.UTC)
        page.body = '<p>' + ('word ' * 1000) + '</p>'
        page.save()
        with translation.override('sr'):
            label = journal_dict(page)['date_label']
        self.assertIn('jul', label)
        self.assertIn('minuta čitanja', label)
        with translation.override('en'):
            self.assertIn('July 3, 2026 · ', journal_dict(page)['date_label'])


@override_settings(**BILINGUAL)
class PageFormLanguageTests(TestCase):
    def setUp(self):
        staff = get_user_model().objects.create_superuser('ed', 'ed@example.com', 'pw')
        self.client = Client()
        self.client.force_login(staff)
        self.page = _post('about-kotor', 'About Kotor')

    def _post_form(self, **extra):
        return self.client.post(
            f'/dashboard/cms/pages/{self.page.id}/edit/',
            {
                'title': 'About Kotor',
                'slug': 'about-kotor',
                'excerpt': '',
                'body': '<p>Tekst</p>',
                'state': 'published',
                'layout': 'default',
                'publish_at': '',
                **extra,
            },
        )

    def test_the_editor_asks_and_saves_the_language(self):
        form = self.client.get(f'/dashboard/cms/pages/{self.page.id}/edit/').content.decode()
        self.assertIn('name="language"', form)
        self.assertEqual(self._post_form(language='sr').status_code, 302)
        self.page.refresh_from_db()
        self.assertEqual(self.page.language, 'sr')
        # A form that does not send it keeps what the page says.
        self._post_form()
        self.page.refresh_from_db()
        self.assertEqual(self.page.language, 'sr')

    def test_a_one_language_store_does_not_ask(self):
        with self.settings(LANGUAGES=[('en', 'English')]):
            form = self.client.get(f'/dashboard/cms/pages/{self.page.id}/edit/').content.decode()
        self.assertNotIn('name="language"', form)

    def test_the_agent_tools_read_and_write_the_language(self):
        from plugins.installed.cms.agent_tools import get_page_tool, update_page_tool

        update_page_tool.invoke({'slug': 'about-kotor', 'language': 'sr', 'confirmed': True})
        self.page.refresh_from_db()
        self.assertEqual(self.page.language, 'sr')
        self.assertEqual(get_page_tool.invoke({'slug': 'about-kotor'}).output['language'], 'sr')

    def test_the_editor_links_a_translation(self):
        self.page = _post('o-kotoru', 'O Kotoru', language='sr')
        _post('kotor-in-short', 'Kotor in short')
        url = f'/dashboard/cms/pages/{self.page.id}/edit/'
        self.assertIn('name="translation_of"', self.client.get(url).content.decode())
        self._post_form(slug='o-kotoru', language='sr', translation_of='kotor-in-short')
        self.page.refresh_from_db()
        self.assertEqual(self.page.translation_of.slug, 'kotor-in-short')
        self.assertIn('value="kotor-in-short"', self.client.get(url).content.decode())
        # A form that does not send it keeps the link; an empty one removes it.
        self._post_form(slug='o-kotoru')
        self.page.refresh_from_db()
        self.assertEqual(self.page.translation_of.slug, 'kotor-in-short')
        self._post_form(slug='o-kotoru', translation_of='')
        self.page.refresh_from_db()
        self.assertIsNone(self.page.translation_of)

    def test_a_wrong_link_is_said_and_nothing_is_saved(self):
        response = self._post_form(title='New title', translation_of='nowhere')
        self.assertEqual(response.status_code, 200)
        form = response.content.decode()
        self.assertIn('value="nowhere"', form)
        self.assertIn('value="New title"', form)
        self.assertTrue(any('no page' in str(m) for m in response.context['messages']))
        self.page.refresh_from_db()
        self.assertEqual(self.page.title, 'About Kotor')

    def test_the_agent_tools_link_a_translation(self):
        from plugins.installed.cms import agent_tools as tools

        text = {'title': 'O Kotoru', 'body': '<p>Tekst.</p>', 'language': 'sr', 'confirmed': True}
        tools.create_page_tool.invoke({**text, 'translation_of': 'about-kotor'})

        def linked():
            return tools.get_page_tool.invoke({'slug': 'o-kotoru'}).output['translation_of']

        self.assertEqual(linked(), 'about-kotor')
        change = {'slug': 'o-kotoru', 'confirmed': True}
        tools.update_page_tool.invoke({**change, 'title': 'O Kotoru ukratko'})
        self.assertEqual(linked(), 'about-kotor')
        with self.assertRaises(ToolError):
            tools.update_page_tool.invoke({**change, 'translation_of': 'nowhere'})
        tools.update_page_tool.invoke({**change, 'translation_of': ''})
        self.assertEqual(linked(), '')
