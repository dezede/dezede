from allauth.account.models import EmailAddress
from django.core import mail
from django.urls import reverse

from ..models import HierarchicUser
from .signup_flows import SignupTestCase


__all__ = ('LoginTakenEmailTestCase',)


class LoginTakenEmailTestCase(SignupTestCase):
    def test_login_with_an_address_owned_by_another_account(self):
        owner = self.create_verified_user('owner')
        user = HierarchicUser.objects.create_user(
            'duplicate', owner.email, self.password)
        mail_count = len(mail.outbox)

        response = self.log_in(user)

        # Fetching the target here would consume the message.
        self.assertRedirects(
            response, reverse('account_login'), fetch_redirect_response=False)
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertEqual(len(mail.outbox), mail_count)
        self.assertFalse(EmailAddress.objects.filter(user=user).exists())
        response = self.client.get(reverse('account_login'))
        self.assertContains(response, 'déjà utilisée par un autre compte')
