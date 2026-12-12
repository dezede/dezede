from django.urls import reverse

from .signup_flows import SignupTestCase


__all__ = ('PasswordChangeTestCase', 'PasswordSetTestCase')


class PasswordChangeTestCase(SignupTestCase):
    new_password = 'another-password'

    def setUp(self):
        super().setUp()
        self.user = self.create_verified_user('someone')
        self.log_in(self.user)

    def change(self, old_password):
        return self.client.post(reverse('account_change_password'), {
            'oldpassword': old_password,
            'password1': self.new_password,
            'password2': self.new_password,
        })

    def test_change_then_login_with_new_password(self):
        response = self.change(self.password)
        self.assertEqual(response.status_code, 302)
        # allauth re-logs the user in, so the session survives the change.
        self.assertEqual(
            self.client.session['_auth_user_id'], str(self.user.pk))

        old_password, self.password = self.password, self.new_password
        self.log_in(self.user)
        self.assertIn('_auth_user_id', self.client.session)

        self.password = old_password
        self.log_in(self.user)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_wrong_old_password(self):
        response = self.change('not-the-password')
        self.assertEqual(response.status_code, 200)
        self.assertIn('oldpassword', response.context['form'].errors)
        self.assertTrue(
            self.reload(self.user).check_password(self.password))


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
