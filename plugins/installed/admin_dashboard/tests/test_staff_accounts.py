"""Who may change a staff account, and which capability the contact pages ask for."""

from __future__ import annotations

from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

_AJAX = {'X-Requested-With': 'XMLHttpRequest'}


def _user(name: str, **flags):
    return get_user_model().objects.create_user(
        username=name, email=f'{name}@example.com', password='x', **flags
    )


class StaffAccountTests(TestCase):
    def setUp(self):
        self.owner = _user('owner', is_staff=True, is_superuser=True, is_verified=True)
        self.staff = _user('clerk', is_staff=True)
        self.other = _user('other', is_staff=True)
        self.shopper = _user('shopper')

    def _save(self, editor, target, email, headers=None, **fields):
        self.client.force_login(editor)
        response = self.client.post(
            reverse('admin_dashboard:customer_edit', args=[target.pk]),
            {'email': email, 'source': 'other', **fields},
            headers=headers or {},
        )
        target.refresh_from_db()
        return response

    def test_staff_cannot_change_an_owners_email(self):
        response = self._save(self.staff, self.owner, 'new@example.com', headers=_AJAX)
        self.assertEqual(response.status_code, 400)
        self.assertIn('email', response.json()['errors'])
        self.assertEqual(self.owner.email, 'owner@example.com')

    def test_staff_cannot_change_another_staff_members_email(self):
        response = self._save(self.staff, self.other, 'new@example.com')
        self.assertContains(response, 'Only an owner')
        self.assertEqual(self.other.email, 'other@example.com')

    def test_a_superuser_without_the_staff_flag_is_protected_too(self):
        bare = _user('bare', is_superuser=True)
        self._save(self.staff, bare, 'new@example.com')
        self.assertEqual(bare.email, 'bare@example.com')

    def test_the_rest_of_the_record_still_saves(self):
        self._save(self.staff, self.owner, 'owner@example.com', first_name='Ada')
        self.assertEqual(self.owner.first_name, 'Ada')
        # Its box is not theirs to clear, and a browser posts nothing for a disabled one.
        self.assertTrue(self.owner.is_verified)

    def test_staff_cannot_mark_another_staff_account_verified(self):
        self._save(self.staff, self.other, 'other@example.com', is_verified='on')
        self.assertFalse(self.other.is_verified)

    def test_a_stored_address_in_capitals_is_not_a_change(self):
        get_user_model().objects.filter(pk=self.other.pk).update(email='Other@Example.com')
        self._save(self.staff, self.other, 'Other@Example.com', first_name='Ada')
        self.assertEqual((self.other.email, self.other.first_name), ('Other@Example.com', 'Ada'))

    def test_the_page_says_so(self):
        self.client.force_login(self.staff)
        url = reverse('admin_dashboard:customer_edit', args=[self.owner.pk])
        self.assertContains(self.client.get(url), 'Only an owner')
        url = reverse('admin_dashboard:customer_edit', args=[self.shopper.pk])
        self.assertNotContains(self.client.get(url), 'Only an owner')

    def test_an_owner_can_change_any_account(self):
        self._save(self.owner, self.other, 'new@example.com', is_verified='on')
        self.assertEqual((self.other.email, self.other.is_verified), ('new@example.com', True))

    def test_staff_can_change_their_own(self):
        self._save(self.staff, self.staff, 'me@example.com')
        self.assertEqual(self.staff.email, 'me@example.com')

    def test_staff_can_correct_a_customers_email(self):
        self._save(self.staff, self.shopper, 'fixed@example.com')
        self.assertEqual(self.shopper.email, 'fixed@example.com')


class ContactPagePermissionTests(TestCase):
    """While roles are enforced, a role that may only read cannot write here."""

    def setUp(self):
        from plugins.installed.catalog.models import Collection
        from plugins.installed.customers.models import Address

        self.staff = _user('reader', is_staff=True)
        self.shopper = _user('shopper')
        self.address = Address.objects.create(customer=self.shopper, country='HR')
        self.collection = Collection.objects.create(name='Shelf', slug='shelf')
        self.client.force_login(self.staff)

    def _as(self, *held):
        mode = mock.patch('core.authz.enforcement_mode', return_value='enforce')
        has = mock.patch('core.authz.has_capability', side_effect=lambda u, c, **k: c in held)
        for patch in (mode, has):
            patch.start()
            self.addCleanup(patch.stop)

    def _urls(self):
        pk = self.shopper.pk
        return {
            'customer_new': [],
            'customer_edit': [pk],
            'address_new': [pk],
            'address_edit': [pk, self.address.pk],
            'customers_bulk': [],
            'collection_new': [],
            'collection_edit': [self.collection.pk],
        }

    def test_a_reader_cannot_write(self):
        self._as('crm.read', 'catalog.read')
        for name, args in self._urls().items():
            with self.subTest(name):
                url = reverse(f'admin_dashboard:{name}', args=args)
                self.assertEqual(self.client.post(url, {}).status_code, 403)

    def test_a_reader_can_open_a_record(self):
        self._as('crm.read', 'catalog.read')
        for name in ('customer_edit', 'collection_edit'):
            with self.subTest(name):
                url = reverse(f'admin_dashboard:{name}', args=self._urls()[name])
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_a_writer_is_let_through(self):
        self._as('crm.read', 'crm.write', 'catalog.read', 'catalog.write')
        for name, args in self._urls().items():
            with self.subTest(name):
                url = reverse(f'admin_dashboard:{name}', args=args)
                self.assertIn(self.client.post(url, {}).status_code, (200, 302))
