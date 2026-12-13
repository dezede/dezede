from datetime import date
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.test import TestCase
from django.urls import resolve, reverse

from dossiers.models import KIND_EVENEMENTS, Dossier
from ..models import *

__all__ = ('AccesPagesTestCase', 'AccesApiTestCase',
           'AccesAdminWagtailTestCase')

ROLES = ('anonyme', 'autre', 'proprietaire', 'super')
ROLES_QUI_VOIENT_LE_NON_PUBLIE = ('proprietaire', 'super')


class AccesTestCase(TestCase):
    """Base : quatre rôles, et chaque objet existe en version publiée et
    non publiée, toutes deux appartenant à `proprietaire`."""

    def setUp(self):
        User = get_user_model()
        permissions = Permission.objects.filter(
            content_type__app_label__in=('libretto', 'dossiers'))

        def staff(nom):
            user = User.objects.create_user(nom, f'{nom}@x.fr', 'pw')
            user.is_staff = True
            user.is_active = True
            user.save()
            user.user_permissions.set(permissions)
            return user

        self.utilisateurs = {
            'anonyme': None,
            'autre': staff('autre'),
            'proprietaire': staff('proprietaire'),
            'super': User.objects.create_superuser('super', 's@x.fr', 'pw'),
        }
        self.public = Etat.objects.create(nom='test public', public=True)
        self.prive = Etat.objects.create(nom='test privé', public=False)
        self.nature = NatureDeLieu.objects.create(nom='nature test')
        self.type_de_source = TypeDeSource.objects.create(nom='type test')

    def _proprietaire(self):
        return self.utilisateurs['proprietaire']

    def _lieu(self, etat, nom, owner):
        return Lieu.objects.create(nom=nom, nature=self.nature, etat=etat,
                                   owner=owner)

    def _fabriques(self):
        """Nom -> fonction (etat, nom, owner) -> objet."""
        lieu_public = self._lieu(self.public, 'Lieu support', None)
        oeuvre_support = Oeuvre.objects.create(titre='Œuvre support',
                                               etat=self.public)
        return {
            'evenement': lambda etat, nom, owner: Evenement.objects.create(
                debut_date=date(2000, 1, 1), debut_lieu=lieu_public,
                circonstance=nom, etat=etat, owner=owner),
            'individu': lambda etat, nom, owner: Individu.objects.create(
                nom=nom, etat=etat, owner=owner),
            'oeuvre': lambda etat, nom, owner: Oeuvre.objects.create(
                titre=nom, etat=etat, owner=owner),
            'lieu': self._lieu,
            'ensemble': lambda etat, nom, owner: Ensemble.objects.create(
                nom=nom, siege=lieu_public, etat=etat, owner=owner),
            'partie': lambda etat, nom, owner: Partie.objects.create(
                nom=nom, type=Partie.ROLE, oeuvre=oeuvre_support, etat=etat,
                owner=owner),
            'profession': lambda etat, nom, owner: Profession.objects.create(
                nom=nom, etat=etat, owner=owner),
            'source': lambda etat, nom, owner: Source.objects.create(
                type=self.type_de_source, titre=nom, etat=etat, owner=owner),
            'dossier': lambda etat, nom, owner: Dossier.objects.create(
                titre=nom, slug=nom.replace(' ', '-').lower(),
                presentation='p', types_de_donnees=[KIND_EVENEMENTS],
                etat=etat, owner=owner),
        }

    def _paire(self, fabrique, nom):
        return (fabrique(self.public, f'{nom} publié', self._proprietaire()),
                fabrique(self.prive, f'{nom} non publié',
                         self._proprietaire()))

    def _se_connecter_comme(self, role):
        self.client.logout()
        user = self.utilisateurs[role]
        if user is not None:
            self.client.force_login(user)

    def _verifier_resolution(self, url):
        resolve(urlsplit(url).path)


class AccesPagesTestCase(AccesTestCase):
    """Une page publiée est vue par tous. Une page non publiée donne 404 à
    l’anonyme et à un autre staff, 200 au propriétaire et au superutilisateur.
    Chaque page montre au propriétaire et au superutilisateur exactement un
    bouton modifier et un bouton supprimer, publiée ou non, qui pointent vers
    une vue existante. L’anonyme et un autre staff n’en voient jamais."""

    def setUp(self):
        super().setUp()
        self.paires = {
            nom: self._paire(fabrique, f'{nom} test')
            for nom, fabrique in self._fabriques().items()
        }

    def _urls_de_detail(self, objet):
        if isinstance(objet, Dossier):
            return [reverse('dossier_detail', args=(objet.slug,))]
        urls = [objet.get_absolute_url()]
        if isinstance(objet, Source):
            urls.append(reverse('source_modal', args=(objet.pk,)))
        return urls

    def _get(self, url):
        return self.client.get(url, HTTP_X_REQUESTED_WITH='XMLHttpRequest')

    def _boutons(self, response):
        """Renvoie (href de modification, href de suppression) ou None si la
        page n’a pas de barre d’outils d’administration."""
        soup = BeautifulSoup(response.content, 'html.parser')
        barres = soup.select('div.btn-toolbar')
        if not barres:
            return None
        modifier = [a['href'] for b in barres
                    for a in b.select('a.btn.btn-primary:has(i.fa-pencil)')]
        supprimer = [a['href'] for b in barres
                     for a in b.select('a.btn.btn-danger:has(i.fa-trash-o)')]
        return modifier, supprimer

    def testStatutDesPagesDeDetail(self):
        for nom, (publie, non_publie) in self.paires.items():
            for role in ROLES:
                self._se_connecter_comme(role)
                for url in self._urls_de_detail(publie):
                    with self.subTest(nom=nom, role=role, etat='publié',
                                      url=url):
                        self.assertEqual(self._get(url).status_code, 200)
                attendu = (200 if role in ROLES_QUI_VOIENT_LE_NON_PUBLIE
                           else 404)
                for url in self._urls_de_detail(non_publie):
                    with self.subTest(nom=nom, role=role, etat='non publié',
                                      url=url):
                        self.assertEqual(self._get(url).status_code, attendu)

    def testModalDeSourceRedirigeSansAjax(self):
        publie, _ = self.paires['source']
        reponse = self.client.get(reverse('source_modal', args=(publie.pk,)))
        self.assertEqual(reponse.status_code, 302)

    def testBoutonsModifierEtSupprimer(self):
        for nom, (publie, non_publie) in self.paires.items():
            for role in ROLES:
                self._se_connecter_comme(role)
                voit_les_boutons = role in ROLES_QUI_VOIENT_LE_NON_PUBLIE
                for objet in (publie, non_publie):
                    if objet is non_publie and not voit_les_boutons:
                        continue
                    for url in self._urls_de_detail(objet):
                        with self.subTest(nom=nom, role=role, url=url,
                                          publie=objet is publie):
                            boutons = self._boutons(self._get(url))
                            if not voit_les_boutons:
                                self.assertEqual(boutons or ([], []),
                                                 ([], []))
                                continue
                            self.assertIsNotNone(boutons)
                            modifier, supprimer = boutons
                            self.assertEqual(len(modifier), 1)
                            self.assertEqual(len(supprimer), 1)
                            for href in modifier + supprimer:
                                self._verifier_resolution(href)

    def testBoutonsPresentsSurLesPagesQuiLesPrevoient(self):
        """Garde-fou : si le gabarit perd la barre d’outils, le test
        précédent ne verrait plus rien."""
        for nom in ('evenement', 'individu', 'oeuvre', 'lieu', 'ensemble',
                    'partie', 'dossier'):
            publie = self.paires[nom][0]
            self._se_connecter_comme('super')
            with self.subTest(nom=nom):
                boutons = self._boutons(
                    self._get(self._urls_de_detail(publie)[0]))
                self.assertIsNotNone(boutons)
                self.assertEqual(len(boutons[0]), 1)
        publie = self.paires['source'][0]
        boutons = self._boutons(self._get(self._urls_de_detail(publie)[1]))
        self.assertIsNotNone(boutons)


class AccesApiTestCase(AccesTestCase):
    """Une fiche de l’API est visible par tous si elle est publiée. Sinon,
    seuls le propriétaire et le superutilisateur la voient. Les indicateurs
    can_change/can_delete sont faux et change_url/delete_url sont None pour
    l’anonyme et pour un autre staff. Le propriétaire et le superutilisateur
    ont les deux indicateurs vrais et des liens qui mènent à une vue."""

    AVEC_INDICATEURS = ('source', 'profession', 'evenement', 'partie')
    PREFIXES = {
        'source': 'sources', 'profession': 'professions',
        'evenement': 'evenements', 'partie': 'parties',
        'individu': 'individus', 'oeuvre': 'oeuvres', 'lieu': 'lieux',
        'ensemble': 'ensembles',
    }

    def setUp(self):
        super().setUp()
        fabriques = self._fabriques()
        self.paires = {
            nom: self._paire(fabriques[nom], f'{nom} test')
            for nom in self.PREFIXES
        }

    def _api(self, prefixe, pk, role):
        self._se_connecter_comme(role)
        return self.client.get(f'/api/{prefixe}/{pk}/', {'format': 'json'},
                               HTTP_ACCEPT='application/json')

    def testStatutDesFichesDeLApi(self):
        for nom, (publie, non_publie) in self.paires.items():
            prefixe = self.PREFIXES[nom]
            for role in ROLES:
                with self.subTest(nom=nom, role=role, etat='publié'):
                    self.assertEqual(
                        self._api(prefixe, publie.pk, role).status_code, 200)
                attendu = (200 if role in ROLES_QUI_VOIENT_LE_NON_PUBLIE
                           else 404)
                with self.subTest(nom=nom, role=role, etat='non publié'):
                    self.assertEqual(
                        self._api(prefixe, non_publie.pk, role).status_code,
                        attendu)

    def testIndicateursEtLiensDAdministration(self):
        for nom in self.AVEC_INDICATEURS:
            prefixe = self.PREFIXES[nom]
            for objet in self.paires[nom]:
                for role in ROLES:
                    reponse = self._api(prefixe, objet.pk, role)
                    if reponse.status_code != 200:
                        continue
                    donnees = reponse.json()
                    with self.subTest(nom=nom, role=role, pk=objet.pk):
                        if role in ROLES_QUI_VOIENT_LE_NON_PUBLIE:
                            self.assertTrue(donnees['can_change'])
                            self.assertTrue(donnees['can_delete'])
                            for cle in ('change_url', 'delete_url'):
                                self._verifier_resolution(donnees[cle])
                        else:
                            self.assertFalse(donnees['can_change'])
                            self.assertFalse(donnees['can_delete'])
                            self.assertIsNone(donnees['change_url'])
                            self.assertIsNone(donnees['delete_url'])

    def testFicheUtilisateur(self):
        """Seul le superutilisateur peut modifier la fiche d’un utilisateur."""
        autre = self.utilisateurs['autre']
        for role in ROLES:
            self._se_connecter_comme(role)
            reponse = self.client.get(
                f'/api/users/{autre.pk}/', {'format': 'json'},
                HTTP_ACCEPT='application/json')
            with self.subTest(role=role):
                self.assertEqual(reponse.status_code, 200)
                donnees = reponse.json()
                if role == 'super':
                    self.assertTrue(donnees['can_change'])
                    self._verifier_resolution(donnees['change_url'])
                    self._verifier_resolution(donnees['delete_url'])
                else:
                    self.assertFalse(donnees['can_change'])
                    self.assertFalse(donnees['can_delete'])
                    self.assertIsNone(donnees['change_url'])
                    self.assertIsNone(donnees['delete_url'])


class AccesAdminWagtailTestCase(TestCase):
    """L’accès à l’admin Wagtail suit is_staff, sans groupe ni permission."""

    def setUp(self):
        self.User = get_user_model()
        self.url = reverse('wagtailadmin_home')

    def _creer(self, nom, **champs):
        user = self.User.objects.create_user(nom, f'{nom}@x.fr', 'pw')
        for cle, valeur in champs.items():
            setattr(user, cle, valeur)
        user.save()
        # Recharge pour vider le cache de permissions.
        return self.User.objects.get(pk=user.pk)

    def testStaffActifSansGroupe(self):
        user = self._creer('staff', is_staff=True, is_active=True)
        self.assertTrue(user.has_perm('wagtailadmin.access_admin'))
        self.client.force_login(user)
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def testNonStaffDansGroupeAvecPermission(self):
        permission = Permission.objects.get(
            content_type__app_label='wagtailadmin', codename='access_admin')
        groupe = Group.objects.create(name='accès admin test')
        groupe.permissions.add(permission)
        user = self._creer('non_staff', is_staff=False, is_active=True)
        user.groups.add(groupe)
        user = self.User.objects.get(pk=user.pk)
        self.assertFalse(user.has_perm('wagtailadmin.access_admin'))
        self.client.force_login(user)
        reponse = self.client.get(self.url)
        self.assertEqual(reponse.status_code, 302)
        self.assertIn('login', reponse['Location'])

    def testStaffInactif(self):
        user = self._creer('inactif', is_staff=True, is_active=False)
        self.assertFalse(user.has_perm('wagtailadmin.access_admin'))
        self.client.force_login(user)
        self.assertNotEqual(self.client.get(self.url).status_code, 200)

    def testSuperutilisateur(self):
        user = self._creer('root', is_staff=True, is_superuser=True,
                           is_active=True)
        self.client.force_login(user)
        # Le tableau de bord d’un superutilisateur explore l’arbre des
        # pages, absent de la base de test : une autre page de l’admin
        # prouve l’accès.
        reponse = self.client.get(reverse('wagtailadmin_account'))
        self.assertEqual(reponse.status_code, 200)
