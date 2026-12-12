from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from dossiers.models import CategorieDeDossiers

from ..models import Etat, Lieu, NatureDeLieu


__all__ = ('StockChooserTestCase',)


class StockChooserTestCase(TestCase):
    def setUp(self):
        self.client.force_login(
            get_user_model().objects.create_superuser('super', 's@x.fr', 'pw'))

    def get(self, model_name, app_label='libretto'):
        response = self.client.get(
            reverse(f'wagtailsnippetchoosers_{app_label}_{model_name}:choose'))
        self.assertEqual(response.status_code, 200)
        return response.json()['html']

    def test_common_models_hide_etat(self):
        for model_name in ('saison', 'genredoeuvre', 'typedesource'):
            with self.subTest(model_name=model_name):
                self.assertNotIn('État', self.get(model_name))

    def test_authority_models_show_etat(self):
        Lieu.objects.create(
            nom='Lieu test', etat=Etat.objects.create(nom='test public'),
            nature=NatureDeLieu.objects.create(nom='nature test'))
        html = self.get('lieu')
        self.assertIn('Lieu test', html)
        self.assertIn('test public', html)
        self.assertIn('État', html)

    def test_published_models_show_etat(self):
        CategorieDeDossiers.objects.create(
            nom='Catégorie test', etat=Etat.objects.create(nom='test public'))
        html = self.get('categoriededossiers', 'dossiers')
        self.assertIn('Catégorie test', html)
        self.assertIn('test public', html)
        self.assertIn('État', html)
