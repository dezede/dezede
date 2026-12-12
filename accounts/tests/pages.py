import re

from django.core import mail
from django.urls import reverse

from .signup_flows import SignupTestCase


__all__ = ('AllauthPagesTestCase',)


class AllauthPagesTestCase(SignupTestCase):
    def assertPage(self, url_name, template=None, args=(), user=None):
        if user is not None:
            self.log_in(user)
        response = self.client.get(reverse(url_name, args=args))
        self.assertEqual(response.status_code, 200, url_name)
        if template is not None:
            self.assertTemplateUsed(response, template)
        return response

    def test_anonymous_pages(self):
        for url_name, template in (
            ('account_signup', 'account/signup.html'),
            ('account_login', 'account/login.html'),
            ('account_reset_password', 'account/password_reset.html'),
            ('account_reset_password_done',
             'account/password_reset_done.html'),
            ('account_reset_password_from_key_done',
             'account/password_reset_from_key_done.html'),
            ('account_email_verification_sent',
             'account/verification_sent.html'),
            ('account_inactive', 'account/account_inactive.html'),
        ):
            with self.subTest(url_name):
                self.assertPage(url_name, template)

    def test_account_inactive_text(self):
        response = self.assertPage(
            'account_inactive', 'account/account_inactive.html')
        self.assertContains(response, 'pas encore activé')
        self.assertContains(response, 'responsable scientifique')
        self.assertContains(
            response, '<a href="mailto:contact@dezede.org">')

    def test_password_change(self):
        self.assertPage(
            'account_change_password', 'account/password_change.html',
            user=self.create_verified_user('someone'))

    def test_password_change_needs_login(self):
        response = self.client.get(reverse('account_change_password'))
        self.assertEqual(response.status_code, 302)

    def test_password_set_redirects_users_with_a_password(self):
        # allauth sends users who already have a password to the change page.
        self.log_in(self.create_verified_user('someone'))
        response = self.client.get(reverse('account_set_password'))
        self.assertRedirects(
            response, reverse('account_change_password'),
            fetch_redirect_response=False)

    def test_password_set(self):
        user = self.create_verified_user('someone')
        user.set_unusable_password()
        user.save()
        self.client.force_login(user)
        self.assertPage('account_set_password', 'account/password_set.html')

    def test_invalid_confirmation_key(self):
        self.assertPage(
            'account_confirm_email', 'account/email_confirm.html',
            args=['invalid'])

    def test_reset_from_key(self):
        user = self.create_verified_user('someone')
        self.client.post(
            reverse('account_reset_password'), {'email': user.email})
        link = re.search(r'/mot-de-passe/reset/key/\S+/', mail.outbox[-1].body)
        self.assertIsNotNone(link)
        # allauth swaps the key for a session token and redirects.
        response = self.client.get(link.group(), follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response, 'account/password_reset_from_key.html')
        self.assertIn('form', response.context)

    def test_reset_from_invalid_key(self):
        response = self.client.get(
            reverse('account_reset_password_from_key', args=['1', 'bad-key']),
            follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response, 'account/password_reset_from_key.html')
        self.assertTrue(response.context['token_fail'])
