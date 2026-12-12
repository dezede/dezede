from allauth.account.models import EmailAddress, EmailConfirmationHMAC
from django.test import TestCase
from django.urls import reverse

from ..models import HierarchicUser


__all__ = ('EmailConfirmLinkTestCase',)


class EmailConfirmLinkTestCase(TestCase):
    def assertInvalidLinkPage(self, key):
        response = self.client.get(reverse('account_confirm_email',
                                           args=[key]))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'account/email_confirm.html')
        self.assertContains(response, 'expiré ou n’est pas valide')
        self.assertContains(response, reverse('account_login'))

    def test_invalid_key(self):
        self.assertInvalidLinkPage('invalid')

    def test_used_key(self):
        user = HierarchicUser.objects.create_user('user', 'u@v.com', 'empty')
        email_address = EmailAddress.objects.create(
            user=user, email=user.email, verified=True, primary=True)
        self.assertInvalidLinkPage(EmailConfirmationHMAC(email_address).key)
