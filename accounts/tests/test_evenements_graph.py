import datetime
from datetime import date

from django.test import TestCase
from django.urls import reverse

from libretto.models import Etat, Evenement, Lieu, NatureDeLieu

from ..models import HierarchicUser


class EvenementsGraphTestCase(TestCase):
    url = reverse('evenements_graph')

    @classmethod
    def setUpTestData(cls):
        cls.alice = HierarchicUser.objects.create_user('alice', 'a@x.fr')
        cls.bob = HierarchicUser.objects.create_user('bob', 'b@x.fr')
        cls.admin = HierarchicUser.objects.create_superuser(
            'admin', 'admin@x.fr', 'password')
        etat = Etat.objects.create(nom='test public', public=True)
        nature = NatureDeLieu.objects.create(nom='nature test')
        cls.lieu = Lieu.objects.create(nom='Lieu test', nature=nature,
                                       etat=etat)
        cls.etat = etat
        cls.current_year = datetime.datetime.now().year

    def create_evenement(self, year, owner=None, **kwargs):
        return Evenement.objects.create(
            debut_date=date(year, 1, 1), debut_lieu=self.lieu, etat=self.etat,
            owner=owner, **kwargs)

    def get_context(self, **params):
        response = self.client.get(self.url, params)
        self.assertEqual(response.status_code, 200)
        return response.context

    def counts(self, context):
        return {d['year']: d['n'] for d in context['data']}

    def test_no_events(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'image/svg+xml')
        self.assertIn('<svg', response.content.decode())
        context = response.context
        self.assertEqual(context['max_n'], 0)
        self.assertEqual(self.counts(context)[self.current_year], 0)
        self.assertEqual(context['max_year'], self.current_year)
        self.assertEqual(context['min_year'], self.current_year - 150)

    def test_counts_and_padding(self):
        for year in (1900, 1900, 1910):
            self.create_evenement(year)
        context = self.get_context()
        counts = self.counts(context)
        self.assertEqual(counts[1900], 2)
        self.assertEqual(counts[1910], 1)
        self.assertEqual(context['max_n'], 2)
        self.assertEqual(context['max_year'] - context['min_year'], 150)
        self.assertLessEqual(context['max_year'], self.current_year)
        # Padding is split evenly around the data, so both ends are filled.
        self.assertEqual(context['min_year'], 1900 - 70)
        self.assertEqual(context['max_year'], 1910 + 70)

    def test_missing_years_are_filled_with_zero(self):
        self.create_evenement(1900)
        self.create_evenement(1905)
        context = self.get_context()
        counts = self.counts(context)
        for year in (1901, 1902, 1903, 1904):
            self.assertEqual(counts[year], 0)
        years = [d['year'] for d in context['data']]
        self.assertEqual(
            years, list(range(context['min_year'], context['max_year'] + 1)))

    def test_padding_never_goes_past_current_year(self):
        self.create_evenement(self.current_year - 1)
        context = self.get_context()
        self.assertEqual(context['max_year'], self.current_year)
        self.assertEqual(context['max_year'] - context['min_year'], 150)
        self.assertEqual(self.counts(context)[self.current_year - 1], 1)

    def test_event_in_current_year(self):
        self.create_evenement(self.current_year)
        context = self.get_context()
        self.assertEqual(context['max_year'], self.current_year)
        self.assertEqual(context['min_year'], self.current_year - 150)

    def test_wide_range_gets_no_padding(self):
        self.create_evenement(1700)
        self.create_evenement(1900)
        context = self.get_context()
        self.assertEqual(context['min_year'], 1700)
        self.assertEqual(context['max_year'], 1900)

    def test_username_filters_on_owner(self):
        self.create_evenement(1900, owner=self.alice)
        self.create_evenement(1900, owner=self.alice)
        self.create_evenement(1900, owner=self.bob)
        self.create_evenement(1950, owner=self.bob)
        self.client.force_login(self.admin)
        context = self.get_context(username='alice')
        counts = self.counts(context)
        self.assertEqual(counts[1900], 2)
        self.assertEqual(sum(counts.values()), 2)
        context = self.get_context(username='bob')
        self.assertEqual(sum(self.counts(context).values()), 2)

    def test_unknown_username_is_404(self):
        self.client.force_login(self.admin)
        response = self.client.get(self.url, {'username': 'nobody'})
        self.assertEqual(response.status_code, 404)

    def test_username_is_404_for_non_superusers(self):
        # Even for one's own username, so the answer never tells whether a
        # username exists.
        for user in (None, self.alice):
            with self.subTest(user=user):
                self.client.logout()
                if user is not None:
                    self.client.force_login(user)
                response = self.client.get(self.url, {'username': 'alice'})
                self.assertEqual(response.status_code, 404)

    def test_invalid_float_params_fall_back_to_defaults(self):
        params = {
            'rect_size': ('size', 16),
            'rect_margin': ('margin', 4),
            'figure_size_factor': ('figure_size_factor', 0.8),
            'hue': ('hue', 17),
        }
        for param, (key, default) in params.items():
            for value in ('abc', 'nan', 'inf', '-inf', ''):
                with self.subTest(param=param, value=value):
                    context = self.get_context(**{param: value})
                    self.assertEqual(context[key], default)

    def test_valid_float_param_overrides_default(self):
        self.assertEqual(self.get_context(hue='120')['hue'], 120.0)

    def test_svg_has_a_rect_for_a_year_with_events(self):
        self.create_evenement(1900)
        response = self.client.get(self.url)
        content = response.content.decode()
        self.assertIn('<rect', content)
        # The title uses a no-break space before the colon (typography).
        self.assertIn('title="1900\xa0: 1 ', content)
