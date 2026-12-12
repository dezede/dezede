import re

from allauth.account.models import EmailAddress
from django.conf import settings
from django.contrib.auth.models import Group, Permission
from django.core import mail
from django.core.cache import cache
from django.contrib.sessions.models import Session
from django.test import TestCase
from django.urls import reverse

from examens.models import TakenExam
from ..models import HierarchicUser


__all__ = ('SignupFlowsTestCase', 'SignupMailTestCase',
           'SignupExamTestCase')


class SignupTestCase(TestCase):
    password = 'empty-password'
    perms = ('libretto.change_evenement', 'wagtailadmin.access_admin')

    def setUp(self):
        # The confirmation-mail cooldown lives in the cache, which outlives
        # each test and would mute the signup mail of the next one.
        cache.clear()
        self.mentor = self.create_verified_user('mentor')
        self.mentor.willing_to_be_mentor = True
        self.mentor.is_staff = True
        self.mentor.save()
        self.group = Group.objects.create(name='test')
        for perm in self.perms:
            app_label, codename = perm.split('.')
            self.group.permissions.add(Permission.objects.get(
                content_type__app_label=app_label, codename=codename))

    def create_verified_user(self, username):
        user = HierarchicUser.objects.create_user(
            username, f'{username}@example.com', self.password)
        # allauth refuses to log in an address that is not verified.
        EmailAddress.objects.create(
            user=user, email=user.email, verified=True, primary=True)
        return user

    def reload(self, user):
        # Permissions are cached on the instance.
        return HierarchicUser.objects.get(pk=user.pk)

    def sign_up(self):
        self.client.post(reverse('account_signup'), {
            'first_name': 'This-Is',
            'last_name': 'A-Test',
            'email': 'new@example.com',
            'username': 'new-user',
            'password1': self.password,
            'password2': self.password,
            'mentor': self.mentor.pk,
            'groups': [self.group.pk],
        })
        return HierarchicUser.objects.get(username='new-user')

    def get_confirmation_url(self):
        mails = [m for m in mail.outbox
                 if m.to == ['new@example.com']
                 and '/confirmation-email/' in m.body]
        match = re.search(
            r'/confirmation-email/(?P<key>[-:\w]+)/', mails[-1].body)
        self.assertIsNotNone(match)
        return reverse('account_confirm_email', args=[match.group('key')])

    def log_in(self, user):
        self.client.logout()
        return self.client.post(reverse('account_login'), {
            'login': user.username, 'password': self.password})

    def grant(self, user):
        self.log_in(self.mentor)
        return self.client.get(reverse('grant_to_admin', args=[user.pk]))


class SignupFlowsTestCase(SignupTestCase):
    def test_groups_ticked_at_signup_need_the_grant(self):
        user = self.sign_up()
        self.client.get(self.get_confirmation_url())
        user = self.reload(user)
        self.assertTrue(user.is_active)
        self.assertFalse(user.is_staff)

        response = self.log_in(user)
        self.assertRedirects(
            response, settings.LOGIN_REDIRECT_URL,
            fetch_redirect_response=False)
        for perm in self.perms:
            self.assertFalse(self.reload(user).has_perm(perm))
        for url in ('/admin/', '/wagtail-admin/'):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 302, url)

        mail_count = len(mail.outbox)
        self.assertEqual(self.grant(user).status_code, 200)
        granted_mail, = mail.outbox[mail_count:]
        self.assertEqual(granted_mail.to, ['new@example.com'])
        self.assertEqual(
            granted_mail.subject, 'Accès autorisé à l’administration')
        self.assertIn(reverse('wagtailadmin_home'), granted_mail.body)
        user = self.reload(user)
        self.assertTrue(user.is_staff)
        for perm in self.perms:
            self.assertTrue(user.has_perm(perm))
        self.log_in(user)
        self.assertEqual(self.client.get('/wagtail-admin/').status_code, 200)

    def test_second_grant_sends_no_mail(self):
        user = self.sign_up()
        self.grant(user)
        mail_count = len(mail.outbox)
        self.assertEqual(self.grant(user).status_code, 200)
        self.assertEqual(len(mail.outbox), mail_count)

    def test_only_the_mentor_can_grant(self):
        user = self.sign_up()
        self.client.get(self.get_confirmation_url())
        grant_url = reverse('grant_to_admin', args=[user.pk])

        self.log_in(self.reload(user))
        self.assertEqual(self.client.get(grant_url).status_code, 403)
        self.assertFalse(self.reload(user).is_staff)

        other = self.create_verified_user('other')
        other.is_staff = True
        other.save()
        self.log_in(other)
        self.assertEqual(self.client.get(grant_url).status_code, 403)
        self.assertFalse(self.reload(user).is_staff)

    def test_grant_before_confirmation(self):
        user = self.sign_up()
        self.assertEqual(self.grant(user).status_code, 200)
        user = self.reload(user)
        self.assertTrue(user.is_active)
        self.assertTrue(user.is_staff)
        self.assertFalse(
            EmailAddress.objects.get(user=user).verified)

        # allauth skips a confirmation mail sent less than 3 minutes ago to
        # the same address, and the signup mail counts.
        cache.clear()
        response = self.log_in(user)
        self.assertRedirects(
            response, reverse('account_email_verification_sent'),
            fetch_redirect_response=False)
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertEqual(len([
            m for m in mail.outbox if m.to == ['new@example.com']
            and '/confirmation-email/' in m.body]), 2)

        self.client.get(self.get_confirmation_url())
        response = self.log_in(user)
        self.assertRedirects(
            response, settings.LOGIN_REDIRECT_URL,
            fetch_redirect_response=False)
        self.assertIn('_auth_user_id', self.client.session)
        self.assertTrue(self.reload(user).is_staff)


class SignupMailTestCase(SignupTestCase):
    def test_signup_mails(self):
        self.mentor.first_name = 'Mentor-Prénom'
        self.mentor.last_name = 'Mentor-Nom'
        self.mentor.save()
        self.sign_up()

        confirmation, = [m for m in mail.outbox if m.to == ['new@example.com']]
        self.assertTrue(
            confirmation.subject.endswith(
                'Dezède : confirmez votre adresse e-mail'),
            confirmation.subject)
        self.assertNotIn('\n', confirmation.subject)
        for text in ('new-user', 'Mentor-Prénom Mentor-Nom'):
            self.assertIn(text, confirmation.body)
        for text in ('This-Is', 'A-Test'):
            self.assertNotIn(text, confirmation.body)
        self.assertRegex(
            confirmation.body, r'https?://\S+/confirmation-email/[-:\w]+/')

        mentor_mail, = [m for m in mail.outbox if m.to == [self.mentor.email]]
        self.assertEqual(
            mentor_mail.subject, 'Demande de responsabilité scientifique')


class SignupExamTestCase(SignupTestCase):
    def test_visitor_exam_is_linked_to_the_new_user(self):
        # Reading the session creates it and sets the cookie on the client.
        session_key = self.client.session.session_key or (
            self.client.session.save() or self.client.session.session_key)
        exam = TakenExam.objects.create(
            session=Session.objects.get(pk=session_key))

        user = self.sign_up()

        self.assertEqual(TakenExam.objects.count(), 1)
        exam = TakenExam.objects.get(pk=exam.pk)
        self.assertEqual(exam.user, user)
        self.assertIsNone(exam.session)

    def test_visitor_without_exam_gets_an_empty_one(self):
        # get_or_create gives every new account an exam, even untouched.
        self.assertEqual(TakenExam.objects.count(), 0)

        user = self.sign_up()

        exam, = TakenExam.objects.all()
        self.assertEqual(exam.user, user)
        self.assertIsNone(exam.session)
        self.assertFalse(exam.taken_levels.exists())
