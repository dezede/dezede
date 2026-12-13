from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

__all__ = ('WagtailUserFormsTestCase',)

NEW_FIELDS = (
    'is_staff', 'mentor', 'willing_to_be_mentor', 'show_email', 'website',
    'website_verbose', 'legal_person', 'content_type', 'related_object_id')


class WagtailUserFormsTestCase(TestCase):
    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_superuser('admin', 'a@x.fr', 'pw')
        self.other = User.objects.create_user('other', 'o@x.fr', 'pw')
        self.mentor = User.objects.create_user('mentor', 'm@x.fr', 'pw')
        User.objects.filter(pk=self.mentor.pk).update(
            is_staff=True, is_active=True, willing_to_be_mentor=True)
        self.client.force_login(self.admin)

    def edit_url(self, user):
        return reverse('wagtailusers_users:edit', args=[user.pk])

    def base_data(self, user):
        return {
            'username': user.username, 'email': user.email,
            'first_name': 'Prénom', 'last_name': 'Nom', 'is_active': 'on',
        }

    def test_edit_page_shows_new_fields(self):
        response = self.client.get(self.edit_url(self.other))
        self.assertEqual(response.status_code, 200)
        form = response.context['form']
        for name in NEW_FIELDS:
            self.assertIn(name, form.fields)
            self.assertContains(response, f'name="{name}"')

    def test_edit_saves_new_fields(self):
        data = {
            **self.base_data(self.other),
            'is_staff': 'on', 'mentor': self.mentor.pk,
            'willing_to_be_mentor': 'on', 'show_email': 'on',
            'website': 'https://example.org/',
            'website_verbose': 'Mon site', 'legal_person': 'on',
        }
        response = self.client.post(self.edit_url(self.other), data)
        self.assertEqual(response.status_code, 302)
        other = get_user_model().objects.get(pk=self.other.pk)
        self.assertTrue(other.is_staff)
        self.assertEqual(other.mentor, self.mentor)
        self.assertTrue(other.willing_to_be_mentor)
        self.assertTrue(other.show_email)
        self.assertEqual(other.website, 'https://example.org/')
        self.assertEqual(other.website_verbose, 'Mon site')
        self.assertTrue(other.legal_person)

    def test_mentor_choices_follow_limit_choices_to(self):
        response = self.client.get(self.edit_url(self.other))
        queryset = response.context['form'].fields['mentor'].queryset
        self.assertIn(self.mentor, queryset)
        self.assertNotIn(self.other, queryset)

    def test_editing_self_has_no_is_staff(self):
        # A superuser who is not staff makes the check meaningful.
        User = get_user_model()
        User.objects.filter(pk=self.admin.pk).update(is_staff=False)
        response = self.client.get(self.edit_url(self.admin))
        self.assertEqual(response.status_code, 200)
        form = response.context['form']
        self.assertNotIn('is_staff', form.fields)
        self.assertNotContains(response, 'name="is_staff"')
        self.assertIn('mentor', form.fields)

        data = {**self.base_data(self.admin), 'is_staff': 'on'}
        self.client.post(self.edit_url(self.admin), data)
        self.assertFalse(User.objects.get(pk=self.admin.pk).is_staff)

    def test_create_page_shows_new_fields(self):
        response = self.client.get(reverse('wagtailusers_users:add'))
        self.assertEqual(response.status_code, 200)
        form = response.context['form']
        for name in NEW_FIELDS:
            self.assertIn(name, form.fields)
            self.assertContains(response, f'name="{name}"')
