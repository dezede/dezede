from bs4 import BeautifulSoup
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from libretto.admin_urls import get_admin_urls


def new(Model, **kwargs):
    return Model.objects.get_or_create(**kwargs)[0]


class CommonTestCase(TestCase):
    cleans_up_after_itself = True
    model = None

    def log_as_superuser(self):
        username = 'test_superuser'
        password = 'test_password'
        email = 'a@b.com'
        User = get_user_model()
        try:
            User.objects.get(username=username, is_staff=True,
                             is_superuser=True)
        except User.DoesNotExist:
            User.objects.create_superuser(username, email, password)
        is_logged = self.client.login(username=username,
                                      password=password)
        self.assertTrue(is_logged)

    def _pre_setup(self):
        # We clear the cache in order to clear cached methods
        cache.clear()
        super(CommonTestCase, self)._pre_setup()
        self.log_as_superuser()
        if self.model is not None:
            self.model_name = self.model._meta.model_name

    def assertURL(self, url, data=None, method='get', status_codes=(200,),
                  follow=False):
        if data is None:
            data = {}
        response = getattr(self.client, method)(url, data=data, follow=follow)
        self.assertIn(response.status_code, status_codes)
        self.assertIsInstance(response.content, bytes)
        return response

    def assertSendForm(self, url, method='post'):
        soup = BeautifulSoup(self.client.get(url).content, 'html.parser')

        # Wagtail pages also hold other forms, such as the logout form.
        form = soup.find('form', attrs={'data-edit-form': True})
        self.assertIsNotNone(form)
        inputs = form.find_all('input', attrs={'name': True, 'value': True})

        data = {input['name']: input['value']
                for input in inputs if input['type'] not in ['submit']}

        self.assertURL(url, data=data, method=method, status_codes=[200, 302])

    def testClean(self, excluded=()):
        if self.model is None:
            return

        for obj in self.model.objects.all():
            if obj not in excluded:
                obj.clean()

    def testAdminRenders(self):
        if self.model is None:
            return

        user = get_user_model().objects.get(username='test_superuser')
        url_prefix = (f'wagtailsnippets_{self.model._meta.app_label}'
                      f'_{self.model_name}')
        self.assertURL(reverse(f'{url_prefix}:list'))
        add_url = reverse(f'{url_prefix}:add')
        self.assertURL(add_url)
        self.assertSendForm(add_url)
        for obj in self.model.objects.all():
            self.assertURL(reverse(f'{url_prefix}:history', args=[obj.pk]))
            change_url, delete_url = get_admin_urls(user, obj)
            self.assertIsNotNone(change_url)
            self.assertIsNotNone(delete_url)
            self.assertURL(delete_url)
            self.assertURL(change_url)
            self.assertSendForm(change_url)

    def testTemplateRenders(self):
        if not hasattr(self.model, 'get_absolute_url'):
            return
        for obj in self.model.objects.all():
            self.assertURL(obj.get_absolute_url())
