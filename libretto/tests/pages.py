from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase

from ..models import *

__all__ = ('PagesTestCase', 'PagesNonPubliéesTestCase')


class PagesTestCase(TestCase):
    def testPagesInformativesPourUnAnonyme(self):
        for url in ('/', '/presentation', '/contribuer', '/protection-donnees',
                    '/bibliographie', '/rss.xml', '/sitemap.xml'):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def testPagesDeDétailPubliées(self):
        public = Etat.objects.create(nom='test public', public=True)
        nature = NatureDeLieu.objects.create(nom='nature test')
        lieu = Lieu.objects.create(nom='Lieu test', nature=nature, etat=public)
        oeuvre = Oeuvre.objects.create(titre='Œuvre test', etat=public)
        profession = Profession.objects.create(nom='profession test',
                                               etat=public)
        partie = Partie.objects.create(nom='partie test', type=Partie.ROLE,
                                       oeuvre=oeuvre, etat=public)
        ensemble = Ensemble.objects.create(nom='Ensemble test', siege=lieu,
                                           etat=public)
        for objet in (lieu, oeuvre, profession, partie, ensemble):
            with self.subTest(objet=objet):
                self.assertEqual(
                    self.client.get(objet.get_absolute_url()).status_code, 200)


class PagesNonPubliéesTestCase(TestCase):
    """Un anonyme reçoit 404, car PublishedMixin filtre le queryset."""

    def setUp(self):
        User = get_user_model()
        self.proprietaire = User.objects.create_user('proprietaire', 'p@x.fr')
        self.autre = User.objects.create_user('autre', 'a@x.fr')
        self.super = User.objects.create_superuser('super', 's@x.fr', 'pw')
        prive = Etat.objects.create(nom='test privé', public=False)
        nature = NatureDeLieu.objects.create(nom='nature test')
        lieu = Lieu.objects.create(
            nom='Lieu test', nature=nature,
            etat=Etat.objects.create(nom='test public', public=True))
        self.evenement = Evenement.objects.create(
            debut_date=date(2000, 1, 1), debut_lieu=lieu, etat=prive,
            owner=self.proprietaire)
        self.individu = Individu.objects.create(
            nom='Individu test', etat=prive, owner=self.proprietaire)

    def _statut(self, url, user=None):
        self.client.logout()
        if user is not None:
            self.client.force_login(user)
        return self.client.get(url).status_code

    def testEvenementEtIndividuNonPubliés(self):
        for objet in (self.evenement, self.individu):
            url = objet.get_absolute_url()
            with self.subTest(objet=objet):
                self.assertEqual(self._statut(url), 404)
                self.assertEqual(self._statut(url, self.autre), 404)
                self.assertEqual(self._statut(url, self.proprietaire), 200)
                self.assertEqual(self._statut(url, self.super), 200)
