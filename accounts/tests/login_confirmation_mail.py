from allauth.account.models import EmailAddress
from django.core import mail
from django.core.cache import cache

from .signup_flows import SignupTestCase


__all__ = ('LoginConfirmationMailTestCase',)


class LoginConfirmationMailTestCase(SignupTestCase):
    def test_login_with_unverified_address_sends_login_text(self):
        user = self.create_verified_user('someone')
        EmailAddress.objects.filter(user=user).update(verified=False)

        # allauth skips a confirmation mail sent less than 3 minutes ago to
        # the same address, and earlier tests may have sent one.
        cache.clear()
        mail_count = len(mail.outbox)
        self.log_in(user)

        confirmation, = mail.outbox[mail_count:]
        self.assertEqual(confirmation.to, [user.email])
        self.assertTrue(
            confirmation.subject.endswith(
                'Dezède : confirmez votre adresse e-mail'),
            confirmation.subject)
        self.assertNotIn('\n', confirmation.subject)
        self.assertIn('someone', confirmation.body)
        self.assertIn('vient d’essayer de se connecter', confirmation.body)
        self.assertNotIn('vient d’être créé', confirmation.body)
        self.assertRegex(
            confirmation.body, r'https?://\S+/confirmation-email/[-:\w]+/')
