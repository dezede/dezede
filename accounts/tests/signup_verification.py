from django.contrib.auth.models import Group, Permission
from django.test import TestCase
from django.urls import reverse

from ..models import HierarchicUser


__all__ = ('SignupVerificationSentTestCase', 'HasPermGateTestCase')


class SignupVerificationSentTestCase(TestCase):
    def test_signup_lands_on_verification_sent(self):
        mentor = HierarchicUser.objects.create_user(
            'mentor', 'a@b.com', 'empty')
        mentor.willing_to_be_mentor = True
        mentor.is_staff = True
        mentor.save()
        group = Group.objects.create(name='test')
        response = self.client.post(reverse('account_signup'), {
            'first_name': 'This-Is',
            'last_name': 'A-Test',
            'email': 'c@d.com',
            'username': 'this-is-a-test',
            'password1': 'empty-password',
            'password2': 'empty-password',
            'mentor': mentor.pk,
            'groups': [group.pk],
        })
        self.assertRedirects(
            response, reverse('account_email_verification_sent'),
            fetch_redirect_response=False)
        response = self.client.get(response.url)
        self.assertTemplateUsed(response, 'account/verification_sent.html')
        self.assertTemplateNotUsed(response, 'account/account_inactive.html')


class HasPermGateTestCase(TestCase):
    perm = 'auth.add_group'

    def setUp(self):
        group = Group.objects.create(name='test')
        group.permissions.add(Permission.objects.get(codename='add_group'))
        self.user = HierarchicUser.objects.create_user(
            'user', 'u@v.com', 'empty')
        self.user.groups.add(group)

    def reload(self, **changes):
        HierarchicUser.objects.filter(pk=self.user.pk).update(**changes)
        return HierarchicUser.objects.get(pk=self.user.pk)

    def test_non_staff_gets_nothing_from_groups(self):
        user = self.reload()
        self.assertFalse(user.has_perm(self.perm))
        self.assertFalse(user.has_module_perms('auth'))

    def test_staff_gets_group_permissions(self):
        user = self.reload(is_staff=True)
        self.assertTrue(user.has_perm(self.perm))
        self.assertTrue(user.has_module_perms('auth'))

    def test_active_superuser(self):
        user = self.reload(is_superuser=True)
        self.assertTrue(user.has_perm(self.perm))
        self.assertTrue(user.has_module_perms('auth'))

    def test_inactive_staff(self):
        user = self.reload(is_staff=True, is_active=False)
        self.assertFalse(user.has_perm(self.perm))
        self.assertFalse(user.has_module_perms('auth'))
