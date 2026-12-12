from django.urls import reverse

from .signup_flows import SignupTestCase


__all__ = ('PasswordSetTestCase',)


class PasswordSetTestCase(SignupTestCase):
    def test_user_without_password_can_set_one(self):
        user = self.create_verified_user('someone')
        user.set_unusable_password()
        user.save()
        self.client.force_login(user)

        response = self.client.post(reverse('account_set_password'), {
            'password1': 'another-password',
            'password2': 'another-password',
        })
        self.assertEqual(response.status_code, 302)

        self.client.logout()
        self.password = 'another-password'
        self.log_in(user)
        self.assertEqual(
            self.client.session['_auth_user_id'], str(user.pk))
