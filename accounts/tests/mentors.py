from django.core import mail
from django.urls import reverse

from ..forms import get_mentors
from ..models import HierarchicUser
from .signup_flows import SignupTestCase


__all__ = ('MentorTrustTestCase',)


class MentorTrustTestCase(SignupTestCase):
    def create_volunteer(self, username='volunteer', **kwargs):
        user = self.create_verified_user(username)
        HierarchicUser.objects.filter(pk=user.pk).update(
            willing_to_be_mentor=True, **kwargs)
        return self.reload(user)

    def create_disciple(self, mentor):
        # The signup form refuses untrusted mentors, so go through the DB.
        disciple = self.create_verified_user('disciple')
        HierarchicUser.objects.filter(pk=disciple.pk).update(mentor=mentor)
        return self.reload(disciple)

    def assertGrantRefused(self, mentor):
        disciple = self.create_disciple(mentor)
        self.log_in(mentor)
        mail_count = len(mail.outbox)
        response = self.client.get(
            reverse('grant_to_admin', args=[disciple.pk]))
        self.assertEqual(response.status_code, 403)
        self.assertFalse(self.reload(disciple).is_staff)
        self.assertEqual(len(mail.outbox), mail_count)

    def test_volunteer_is_not_a_signup_choice(self):
        volunteer = self.create_volunteer()
        choices = get_mentors()
        self.assertIn(self.mentor, choices)
        self.assertNotIn(volunteer, choices)

        mail_count = len(mail.outbox)
        response = self.client.post(reverse('account_signup'), {
            'first_name': 'This-Is',
            'last_name': 'A-Test',
            'email': 'new@example.com',
            'username': 'new-user',
            'password1': self.password,
            'password2': self.password,
            'mentor': volunteer.pk,
            'groups': [self.group.pk],
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn('mentor', response.context['form'].errors)
        self.assertFalse(
            HierarchicUser.objects.filter(username='new-user').exists())
        self.assertEqual(len(mail.outbox), mail_count)

    def test_self_confirmed_volunteer_cannot_grant(self):
        # Ticks the mentor box at signup, confirms the address and logs in.
        self.client.post(reverse('account_signup'), {
            'first_name': 'Vol',
            'last_name': 'Unteer',
            'email': 'new@example.com',
            'username': 'new-user',
            'password1': self.password,
            'password2': self.password,
            'mentor': self.mentor.pk,
            'willing_to_be_mentor': 'on',
            'groups': [self.group.pk],
        })
        self.client.get(self.get_confirmation_url())
        volunteer = HierarchicUser.objects.get(username='new-user')
        self.assertTrue(volunteer.is_active)
        self.assertTrue(volunteer.willing_to_be_mentor)
        self.assertFalse(volunteer.is_staff)
        self.assertGrantRefused(self.reload(volunteer))

    def test_inactive_mentor_cannot_grant(self):
        self.assertGrantRefused(
            self.create_volunteer(is_staff=True, is_active=False))

    def test_non_staff_mentor_cannot_grant(self):
        self.assertGrantRefused(self.create_volunteer())
