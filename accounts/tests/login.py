from django.conf import settings
from django.urls import reverse

from .signup_flows import SignupTestCase


__all__ = ('LoginTestCase',)


class LoginTestCase(SignupTestCase):
    def setUp(self):
        super().setUp()
        self.user = self.create_verified_user('someone')

    def post_login(self, login, password=None, **extra):
        return self.client.post(reverse('account_login'), {
            'login': login, 'password': password or self.password, **extra})

    def assertLoggedIn(self):
        self.assertEqual(
            self.client.session['_auth_user_id'], str(self.user.pk))

    def test_by_username(self):
        response = self.post_login(self.user.username)
        self.assertRedirects(
            response, settings.LOGIN_REDIRECT_URL,
            fetch_redirect_response=False)
        self.assertLoggedIn()

    def test_by_email_is_refused(self):
        # ACCOUNT_AUTHENTICATION_METHOD is left at its default, "username".
        response = self.post_login(self.user.email)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_wrong_password(self):
        response = self.post_login(self.user.username, 'wrong-password')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['form'].errors)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_next_internal_path_is_followed(self):
        response = self.post_login(self.user.username, next='/a-propos/')
        self.assertRedirects(
            response, '/a-propos/', fetch_redirect_response=False)
        self.assertLoggedIn()

    def test_next_external_url_is_not_followed(self):
        response = self.post_login(
            self.user.username, next='https://evil.example/')
        self.assertRedirects(
            response, settings.LOGIN_REDIRECT_URL,
            fetch_redirect_response=False)
        self.assertLoggedIn()

    def test_logout_on_get(self):
        self.post_login(self.user.username)
        self.assertLoggedIn()
        self.client.get(reverse('account_logout'))
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_inactive_user_is_sent_to_account_inactive(self):
        # Signed up but neither confirmed nor granted, so still inactive.
        user = self.sign_up()
        self.assertFalse(user.is_active)
        self.client.logout()
        response = self.client.post(reverse('account_login'), {
            'login': user.username, 'password': self.password})
        self.assertRedirects(
            response, reverse('account_inactive'),
            fetch_redirect_response=False)
        self.assertNotIn('_auth_user_id', self.client.session)
