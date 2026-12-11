from django.contrib.auth.models import Group, Permission
from django.test import TestCase

from ..models import HierarchicUser


__all__ = ('HasPermGateTestCase',)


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
