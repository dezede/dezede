from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import ProtectedError
from django.test import TestCase
from django.urls import reverse
from wagtail.models import Page

from correspondence.tests import SiteDeLettresMixin


__all__ = ('PageOwnerDeletionTestCase',)


class PageOwnerDeletionTestCase(SiteDeLettresMixin, TestCase):
    def setUp(self):
        User = get_user_model()
        self.User = User
        self.owner = User.objects.create_user('proprietaire', 'p@x.fr', 'pw')
        self.other = User.objects.create_user('autre', 'a@x.fr', 'pw')
        self.admin = User.objects.create_superuser('admin', 'ad@x.fr', 'pw')
        racine = self.creer_site().root_page
        self.page = racine.add_child(instance=Page(
            title='Page', slug='page-test', owner=self.owner))

    def assertIntact(self):
        self.assertTrue(self.User.objects.filter(pk=self.owner.pk).exists())
        self.page.refresh_from_db()
        self.assertEqual(self.page.owner, self.owner)

    def test_delete_blocked(self):
        with self.assertRaises(ProtectedError) as cm, transaction.atomic():
            self.owner.delete()
        self.assertEqual(list(cm.exception.protected_objects), [self.page])
        self.assertIntact()

    def test_delete_without_page(self):
        self.other.delete()
        self.assertFalse(self.User.objects.filter(pk=self.other.pk).exists())

    def test_queryset_delete_blocked(self):
        with self.assertRaises(ProtectedError), transaction.atomic():
            self.User.objects.filter(pk=self.owner.pk).delete()
        self.assertIntact()

    def test_cascade_from_mentor_blocked(self):
        self.User.objects.filter(pk=self.owner.pk).update(mentor=self.other)
        with self.assertRaises(ProtectedError), transaction.atomic():
            self.other.delete()
        self.assertIntact()
        self.assertTrue(self.User.objects.filter(pk=self.other.pk).exists())

    def test_wagtail_delete_view_blocked(self):
        self.client.force_login(self.admin)
        url = reverse('wagtailusers_users:delete', args=[self.owner.pk])
        edit_url = reverse('wagtailusers_users:edit', args=[self.owner.pk])
        for method in (self.client.get, self.client.post):
            response = method(url)
            self.assertRedirects(
                response, edit_url, fetch_redirect_response=False)
            self.assertIntact()
        response = self.client.get(edit_url)
        self.assertContains(response, 'propriétaire d’une page')

    def test_wagtail_delete_view_for_non_owner(self):
        self.client.force_login(self.admin)
        url = reverse('wagtailusers_users:delete', args=[self.other.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.post(url)
        self.assertFalse(self.User.objects.filter(pk=self.other.pk).exists())

    def test_wagtail_delete_view_blocked_by_disciple_page(self):
        self.owner.mentor = self.other
        self.owner.save()
        self.client.force_login(self.admin)
        url = reverse('wagtailusers_users:delete', args=[self.other.pk])
        edit_url = reverse('wagtailusers_users:edit', args=[self.other.pk])
        for method in (self.client.get, self.client.post):
            response = method(url)
            self.assertRedirects(
                response, edit_url, fetch_redirect_response=False)
            self.assertIntact()
            self.assertTrue(
                self.User.objects.filter(pk=self.other.pk).exists())
        self.assertContains(self.client.get(edit_url), 'un de ses disciples')

    def bulk_url(self, *users):
        url = reverse('wagtail_bulk_action', args=[
            self.User._meta.app_label, self.User._meta.model_name, 'delete'])
        return url + '?' + '&'.join(f'id={u.pk}' for u in users)

    def test_wagtail_bulk_delete_blocked(self):
        self.client.force_login(self.admin)
        url = self.bulk_url(self.other, self.owner)
        users_url = reverse('wagtailusers_users:index')
        # Only the POST is refused: the hook does not run on the GET.
        response = self.client.post(url + '&next=' + users_url)
        self.assertRedirects(response, users_url, fetch_redirect_response=False)
        self.assertIntact()
        self.assertTrue(self.User.objects.filter(pk=self.other.pk).exists())

    def test_wagtail_bulk_delete_blocked_by_disciple_page(self):
        self.owner.mentor = self.other
        self.owner.save()
        self.client.force_login(self.admin)
        users_url = reverse('wagtailusers_users:index')
        response = self.client.post(
            self.bulk_url(self.other) + '&next=' + users_url)
        self.assertRedirects(response, users_url, fetch_redirect_response=False)
        self.assertIntact()
        self.assertTrue(self.User.objects.filter(pk=self.other.pk).exists())

    def test_wagtail_bulk_delete_without_owner(self):
        third = self.User.objects.create_user('tiers', 't@x.fr', 'pw')
        self.client.force_login(self.admin)
        url = self.bulk_url(self.other, third)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.post(url)
        self.assertFalse(
            self.User.objects.filter(pk__in=[self.other.pk, third.pk]).exists())
        self.assertIntact()
