import re

from django.core import mail
from django.urls import reverse

from .signup_flows import SignupTestCase


__all__ = ('PasswordResetFlowTestCase',)


class PasswordResetFlowTestCase(SignupTestCase):
    new_password = 'another-password'

    def test_full_reset(self):
        user = self.create_verified_user('someone')
        mail_count = len(mail.outbox)
        response = self.client.post(
            reverse('account_reset_password'), {'email': user.email})
        self.assertRedirects(
            response, reverse('account_reset_password_done'),
            fetch_redirect_response=False)
        reset_mail, = mail.outbox[mail_count:]
        self.assertEqual(reset_mail.to, [user.email])

        link = re.search(
            r'/mot-de-passe/reset/key/\S+/', reset_mail.body).group()
        # allauth swaps the key for a session token and redirects.
        response = self.client.get(link, follow=True)
        response = self.client.post(response.redirect_chain[-1][0], {
            'password1': self.new_password,
            'password2': self.new_password,
        })
        self.assertRedirects(
            response, reverse('account_reset_password_from_key_done'),
            fetch_redirect_response=False)

        self.client.logout()
        self.password = self.new_password
        self.log_in(user)
        self.assertEqual(
            self.client.session['_auth_user_id'], str(user.pk))

    def test_old_password_fails_after_reset(self):
        user = self.create_verified_user('someone')
        old_password = self.password
        self.client.post(
            reverse('account_reset_password'), {'email': user.email})
        link = re.search(
            r'/mot-de-passe/reset/key/\S+/', mail.outbox[-1].body).group()
        response = self.client.get(link, follow=True)
        self.client.post(response.redirect_chain[-1][0], {
            'password1': self.new_password,
            'password2': self.new_password,
        })
        self.client.logout()

        self.password = old_password
        self.log_in(user)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_unknown_address(self):
        # ACCOUNT_PREVENT_ENUMERATION is off, so the form tells the visitor.
        mail_count = len(mail.outbox)
        response = self.client.post(
            reverse('account_reset_password'),
            {'email': 'nobody@example.com'})
        self.assertEqual(response.status_code, 200)
        self.assertIn('email', response.context['form'].errors)
        self.assertEqual(len(mail.outbox), mail_count)
