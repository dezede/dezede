import shutil
import tempfile
from datetime import date, datetime
from email.utils import parsedate_to_datetime
from io import BytesIO
from urllib.parse import urlparse
from xml.etree import ElementTree

from django.conf import settings
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from PIL import Image
from wagtail.admin.icons import get_icons
from wagtail.admin.rich_text import DraftailRichTextArea
from wagtail.admin.rich_text.converters.contentstate import ContentstateConverter

from dossiers.models import DossierDEvenements
from libretto.models import (
    Auteur, ElementDeDistribution, ElementDeProgramme, Ensemble, Etat,
    Evenement, Individu, Lieu, NatureDeLieu, Oeuvre, Partie, Profession,
    Source, TypeDeSource,
)

from .models import Diapositive

NBSP = '\u00a0'


def editor_features(name):
    return settings.WAGTAILADMIN_RICH_TEXT_EDITORS[name]['OPTIONS']['features']


class NbspFeatureTestCase(SimpleTestCase):
    def test_default_editor_has_control_decorator_and_plugin(self):
        widget = DraftailRichTextArea(features=editor_features('default'))
        for option_name in ('controls', 'decorators', 'plugins'):
            self.assertIn({'type': 'nbsp'}, widget.options[option_name])
        self.assertIn({'type': 'narrow-nbsp'}, widget.options['controls'])

    def test_default_editor_loads_the_script(self):
        widget = DraftailRichTextArea(features=editor_features('default'))
        self.assertIn('dezede/draftail_nbsp.', str(widget.media))

    def test_editors_have_control_decorator_plugin_and_script(self):
        for name in ('default', 'transcription'):
            with self.subTest(editor=name):
                widget = DraftailRichTextArea(features=editor_features(name))
                for option_name in ('controls', 'decorators', 'plugins'):
                    self.assertIn({'type': 'nbsp'}, widget.options[option_name])
                self.assertIn({'type': 'narrow-nbsp'}, widget.options['controls'])
                self.assertIn('dezede/draftail_nbsp.', str(widget.media))

    def test_edition_editor_has_no_nbsp(self):
        widget = DraftailRichTextArea(features=editor_features('edition'))
        for option_name in ('controls', 'decorators', 'plugins'):
            self.assertNotIn({'type': 'nbsp'}, widget.options.get(option_name, []))
        self.assertNotIn('draftail_nbsp', str(widget.media))

    def test_nbsp_survives_the_contentstate_round_trip(self):
        converter = ContentstateConverter(editor_features('default'))
        html = f'<p>M.{NBSP}Dupont</p>'
        state = converter.from_database_format(html)
        self.assertIn('M.\\u00a0Dupont', state)
        # Wagtail adds a random data-block-key to each paragraph.
        self.assertIn(f'>M.{NBSP}Dupont</p>', converter.to_database_format(state))

    def test_both_button_icons_are_registered(self):
        icons = get_icons()
        self.assertIn('id="icon-nbsp"', icons)
        self.assertIn('id="icon-narrow-nbsp"', icons)


class AutocompleteViewTestCase(SimpleTestCase):
    def test_unknown_model_returns_400(self):
        for model in ('libretto.Oeuvre', 'Inexistant'):
            with self.subTest(model=model):
                response = self.client.get(
                    '/autocomplete', {'q': 'a', 'model': model})
                self.assertEqual(response.status_code, 400)


class FluxRssTestCase(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        media = tempfile.mkdtemp()
        cls.enterClassContext(override_settings(MEDIA_ROOT=media))
        cls.addClassCleanup(shutil.rmtree, media, ignore_errors=True)

    @classmethod
    def setUpTestData(cls):
        cls.public = Etat.objects.create(nom='test public', public=True)
        cls.prive = Etat.objects.create(nom='test privé', public=False)
        cls.dossier = DossierDEvenements.objects.create(
            titre='Un dossier', slug='un-dossier', etat=cls.public,
            date_publication=date(2000, 1, 2),
            presentation=(
                '<p>Présentation avec <a href="/ailleurs">un lien</a>'
                '<script>alert(1)</script>.</p>'))
        cls.individu = Individu.objects.create(nom='Dupont', etat=cls.public)

    def setUp(self):
        cache.clear()

    def diapositive(self, objet, titre, **champs):
        image = BytesIO()
        Image.new('RGB', (1200, 600), 'red').save(image, 'PNG')
        champs.setdefault('etat', self.public)
        diapositive = Diapositive(
            content_object=objet, title=titre, cropping='0,0,1140,450',
            **champs)
        diapositive.image.save(
            f'{titre}.png', ContentFile(image.getvalue()), save=False)
        diapositive.save()
        return diapositive

    def flux(self):
        response = self.client.get('/rss.xml')
        self.assertEqual(response.status_code, 200)
        racine = ElementTree.fromstring(response.content)
        return racine.find('channel'), racine.find('channel').findall('item')

    def test_canal(self):
        canal, elements = self.flux()
        self.assertEqual(canal.findtext('title'), 'Dezède')
        self.assertEqual(elements, [])
        self.assertTrue(canal.findtext('image/url').endswith('.png'))

    def test_diapositive_d_un_dossier(self):
        self.diapositive(
            self.dossier, 'Une nouveauté', subtitle='Un sous-titre')
        (element,) = self.flux()[1]
        self.assertEqual(element.findtext('title'), 'Une nouveauté Un sous-titre')
        self.assertEqual(
            urlparse(element.findtext('link')).path,
            self.dossier.get_absolute_url())

    def test_description_nettoyee_du_dossier(self):
        self.diapositive(self.dossier, 'Une nouveauté')
        (element,) = self.flux()[1]
        description = element.findtext('description')
        self.assertIn('Présentation avec un lien', description)
        self.assertNotIn('<a', description)
        self.assertNotIn('<script', description)

    def test_date_de_publication_du_dossier(self):
        self.diapositive(self.dossier, 'Une nouveauté')
        (element,) = self.flux()[1]
        publication = parsedate_to_datetime(element.findtext('pubDate'))
        self.assertEqual(
            publication.astimezone(timezone.get_default_timezone()),
            timezone.make_aware(datetime(2000, 1, 2)))

    def test_piece_jointe_de_l_image(self):
        self.diapositive(self.dossier, 'Une nouveauté')
        (element,) = self.flux()[1]
        piece = element.find('enclosure')
        self.assertTrue(
            urlparse(piece.get('url')).path.startswith(settings.MEDIA_URL))
        self.assertGreater(int(piece.get('length')), 0)
        self.assertTrue(piece.get('type').startswith('image/'))

    def test_titre_sans_balises(self):
        self.diapositive(
            self.dossier, 'Un <em>titre</em>', subtitle='et <b>suite</b>')
        (element,) = self.flux()[1]
        self.assertEqual(element.findtext('title'), 'Un titre et suite')

    def test_diapositive_qui_ne_pointe_pas_sur_un_dossier(self):
        self.diapositive(self.individu, 'Un individu')
        (element,) = self.flux()[1]
        self.assertEqual(element.findtext('title').strip(), 'Un individu')
        self.assertEqual(
            urlparse(element.findtext('link')).path,
            self.individu.get_absolute_url())
        self.assertIsNone(element.find('description'))
        self.assertIsNone(element.find('pubDate'))
        self.assertIsNotNone(element.find('enclosure'))

    def test_diapositive_non_publiee_absente(self):
        self.diapositive(self.dossier, 'Publiée')
        self.diapositive(self.dossier, 'Cachée', etat=self.prive)
        titres = [e.findtext('title').strip() for e in self.flux()[1]]
        self.assertEqual(titres, ['Publiée'])

    def test_ordre_des_diapositives(self):
        self.diapositive(self.dossier, 'Seconde', position=2)
        self.diapositive(self.dossier, 'Première', position=1)
        self.diapositive(self.individu, 'Troisième', position=3)
        titres = [e.findtext('title').strip() for e in self.flux()[1]]
        self.assertEqual(titres, ['Première', 'Seconde', 'Troisième'])


class PlanDuSiteTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.public = Etat.objects.create(nom='test public', public=True)
        cls.prive = Etat.objects.create(nom='test privé', public=False)
        cls.nature = NatureDeLieu.objects.create(nom='ville')
        cls.type_de_source = TypeDeSource.objects.create(nom='lettre')

    def setUp(self):
        cache.clear()

    def lieu(self, nom, etat=None):
        return Lieu.objects.create(
            nom=nom, nature=self.nature, etat=etat or self.public)

    def evenement(self, lieu=None, etat=None):
        return Evenement.objects.create(
            debut_date=date(2000, 1, 1), debut_lieu=lieu,
            etat=etat or self.public)

    def distribution(self, evenement=None, **champs):
        evenement = evenement or self.evenement()
        return ElementDeDistribution.objects.create(
            evenement=evenement, **champs)

    def programme(self, oeuvre):
        return ElementDeProgramme.objects.create(
            evenement=self.evenement(), oeuvre=oeuvre, position=1)

    def plan(self):
        response = self.client.get('/sitemap.xml')
        self.assertEqual(response.status_code, 200)
        espace = {'s': 'http://www.sitemaps.org/schemas/sitemap/0.9'}
        racine = ElementTree.fromstring(response.content)
        return {
            urlparse(url.findtext('s:loc', namespaces=espace)).path: url
            for url in racine.findall('s:url', espace)
        }

    def assertDansLePlan(self, plan, *objets):
        for objet in objets:
            self.assertIn(objet.permalien(), plan, objet)

    def assertAbsentDuPlan(self, plan, *objets):
        for objet in objets:
            self.assertNotIn(objet.permalien(), plan, objet)

    def test_plan_vide(self):
        self.assertEqual(self.plan(), {})

    def test_evenements_publies(self):
        publie = self.evenement()
        masque = self.evenement(etat=self.prive)
        plan = self.plan()
        self.assertDansLePlan(plan, publie)
        self.assertAbsentDuPlan(plan, masque)

    def test_dossiers_publies(self):
        publie = DossierDEvenements.objects.create(
            titre='Publié', slug='publie', etat=self.public,
            presentation='x')
        masque = DossierDEvenements.objects.create(
            titre='Caché', slug='cache', etat=self.prive, presentation='x')
        plan = self.plan()
        self.assertDansLePlan(plan, publie)
        self.assertAbsentDuPlan(plan, masque)

    def test_individus_et_ensembles_distribues_ou_auteurs(self):
        oeuvre = Oeuvre.objects.create(titre='Œuvre', etat=self.public)
        profession = Profession.objects.create(
            nom='compositeur', etat=self.public)
        individu_distribue = Individu.objects.create(
            nom='Distribué', etat=self.public)
        individu_auteur = Individu.objects.create(
            nom='Auteur', etat=self.public)
        individu_seul = Individu.objects.create(nom='Seul', etat=self.public)
        individu_prive = Individu.objects.create(nom='Privé', etat=self.prive)
        ensemble_distribue = Ensemble.objects.create(
            nom='Orchestre', etat=self.public)
        ensemble_auteur = Ensemble.objects.create(
            nom='Chœur', etat=self.public)
        ensemble_seul = Ensemble.objects.create(
            nom='Fanfare', etat=self.public)
        ensemble_prive = Ensemble.objects.create(
            nom='Secret', etat=self.prive)
        self.distribution(individu=individu_distribue)
        self.distribution(individu=individu_prive)
        self.distribution(ensemble=ensemble_distribue)
        self.distribution(ensemble=ensemble_prive)
        Auteur.objects.create(
            oeuvre=oeuvre, individu=individu_auteur, profession=profession)
        Auteur.objects.create(
            oeuvre=oeuvre, ensemble=ensemble_auteur, profession=profession)
        plan = self.plan()
        self.assertDansLePlan(
            plan, individu_distribue, individu_auteur, ensemble_distribue,
            ensemble_auteur)
        self.assertAbsentDuPlan(
            plan, individu_seul, individu_prive, ensemble_seul,
            ensemble_prive)

    def test_professions_racines_utilisees(self):
        racine = Profession.objects.create(nom='musicien', etat=self.public)
        fille = Profession.objects.create(
            nom='pianiste', parent=racine, etat=self.public)
        inutilisee = Profession.objects.create(
            nom='luthier', etat=self.public)
        privee = Profession.objects.create(nom='espion', etat=self.prive)
        individu = Individu.objects.create(nom='Dupont', etat=self.public)
        oeuvre = Oeuvre.objects.create(titre='Œuvre', etat=self.public)
        for profession in (racine, fille, privee, inutilisee):
            if profession is not inutilisee:
                Auteur.objects.create(
                    oeuvre=oeuvre, individu=individu, profession=profession)
        plan = self.plan()
        self.assertDansLePlan(plan, racine)
        self.assertAbsentDuPlan(plan, fille, inutilisee, privee)

    def test_oeuvres(self):
        au_programme = Oeuvre.objects.create(titre='Programmée', etat=self.public)
        self.programme(au_programme)
        extrait = Oeuvre.objects.create(
            titre='Extrait', extrait_de=au_programme, type_extrait=Oeuvre.ACTE,
            numero_extrait='1', etat=self.public)
        self.programme(extrait)
        avec_source = Oeuvre.objects.create(
            titre='Avec source', etat=self.public)
        extrait_avec_source = Oeuvre.objects.create(
            titre='Extrait avec source', extrait_de=avec_source,
            type_extrait=Oeuvre.ACTE, numero_extrait='1', etat=self.public)
        isolee = Oeuvre.objects.create(titre='Isolée', etat=self.public)
        privee = Oeuvre.objects.create(titre='Privée', etat=self.prive)
        self.programme(privee)
        for oeuvre in (avec_source, extrait_avec_source):
            source = Source.objects.create(
                type=self.type_de_source, titre=oeuvre.titre, etat=self.public)
            source.oeuvres.add(oeuvre)
        plan = self.plan()
        self.assertDansLePlan(
            plan, au_programme, avec_source, extrait_avec_source)
        self.assertAbsentDuPlan(plan, extrait, isolee, privee)

    def test_lieux_avec_evenements(self):
        utilise = self.lieu('Utilisé')
        inutilise = self.lieu('Inutilisé')
        prive = self.lieu('Privé', etat=self.prive)
        self.evenement(utilise)
        self.evenement(prive)
        plan = self.plan()
        self.assertDansLePlan(plan, utilise)
        self.assertAbsentDuPlan(plan, inutilise, prive)

    def test_parties_racines_distribuees(self):
        oeuvre = Oeuvre.objects.create(titre='Œuvre', etat=self.public)
        racine = Partie.objects.create(
            nom='cordes', type=Partie.INSTRUMENT, etat=self.public)
        fille = Partie.objects.create(
            nom='violon', type=Partie.INSTRUMENT, parent=racine,
            etat=self.public)
        inutilisee = Partie.objects.create(
            nom='flûte', type=Partie.INSTRUMENT, etat=self.public)
        role = Partie.objects.create(
            nom='Carmen', type=Partie.ROLE, oeuvre=oeuvre, etat=self.public)
        privee = Partie.objects.create(
            nom='tuba', type=Partie.INSTRUMENT, etat=self.prive)
        individu = Individu.objects.create(nom='Dupont', etat=self.public)
        for partie in (racine, fille, role, privee):
            self.distribution(individu=individu, partie=partie)
        plan = self.plan()
        self.assertDansLePlan(plan, racine, role)
        self.assertAbsentDuPlan(plan, fille, inutilisee, privee)

    def test_sources_racines(self):
        racine = Source.objects.create(
            type=self.type_de_source, titre='Recueil', etat=self.public)
        page = Source.objects.create(
            type=self.type_de_source, titre='Page', parent=racine, position=1,
            etat=self.public)
        privee = Source.objects.create(
            type=self.type_de_source, titre='Privée', etat=self.prive)
        plan = self.plan()
        self.assertDansLePlan(plan, racine)
        self.assertAbsentDuPlan(plan, page, privee)

    def test_priorites_et_frequence(self):
        dossier = DossierDEvenements.objects.create(
            titre='Dossier', slug='dossier', etat=self.public,
            presentation='x')
        individu = Individu.objects.create(nom='Dupont', etat=self.public)
        evenement = self.distribution(individu=individu).evenement
        plan = self.plan()
        espace = {'s': 'http://www.sitemaps.org/schemas/sitemap/0.9'}
        self.assertEqual(
            plan[dossier.permalien()].findtext('s:priority', namespaces=espace),
            '1.0')
        self.assertEqual(
            plan[individu.permalien()].findtext('s:priority', namespaces=espace),
            '0.7')
        self.assertEqual(
            plan[evenement.permalien()].findtext(
                's:priority', namespaces=espace),
            '0.1')
        self.assertEqual(
            plan[evenement.permalien()].findtext(
                's:changefreq', namespaces=espace),
            'monthly')

    def test_plan_mis_en_cache(self):
        premier = self.evenement()
        self.assertDansLePlan(self.plan(), premier)
        second = self.evenement()
        self.assertAbsentDuPlan(self.plan(), second)
        cache.clear()
        self.assertDansLePlan(self.plan(), second)
