from django.contrib.auth.models import User
from django.core.management import BaseCommand
from wagtail.models import Page

from wagtail_draftail_tables.tests.testapp.models import ArticlePage


class Command(BaseCommand):
    help = 'Creates the user and the page that the browser tests use.'

    def handle(self, *args, **options):
        if not User.objects.filter(username='demo').exists():
            # A public password: this project only serves the tests.
            User.objects.create_superuser('demo', 'demo@example.com', 'admin')
        if not ArticlePage.objects.exists():
            page = Page.get_first_root_node().add_child(
                instance=ArticlePage(title='Test page', slug='test-page'),
            )
            self.stdout.write(f'Test page: {page.pk}')
