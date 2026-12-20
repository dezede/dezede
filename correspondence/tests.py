import json
from datetime import date
from urllib.parse import unquote

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.contrib.messages import get_messages
from django.contrib.messages.storage.fallback import FallbackStorage
from django.test import RequestFactory, TestCase
from django.urls import reverse
from wagtail.coreutils import get_supported_content_language_variant
from wagtail.models import Locale, Page, Site as WagtailSite
from wagtail.rich_text import RichText
from wagtail.test.utils.form_data import querydict_from_html

from libretto.models import Etat, Evenement, Individu, Lieu, NatureDeLieu

from .models import (
    Letter, LetterCorpus, LetterIndex, LetterRecipient, LetterSender,
)
from .wagtail_hooks import confirm_unpublished_autorites


class SiteDeLettresMixin:
    def creer_site(self):
        Locale.objects.get_or_create(
            language_code=get_supported_content_language_variant(
                settings.LANGUAGE_CODE))
        site = WagtailSite.objects.filter(is_default_site=True).first()
        if site is None:
            racine = Page.get_first_root_node() or Page.add_root(
                instance=Page(title='Racine', slug='racine'))
            site = WagtailSite.objects.create(
                hostname='testserver', is_default_site=True,
                root_page=racine.add_child(
                    instance=Page(title='Accueil', slug='accueil')))
        return site


class PublicationWarningsTestCase(SiteDeLettresMixin, TestCase):
    """A page with unpublished people, places or links is published after a
    warning, never blocked."""

    def setUp(self):
        self.super = get_user_model().objects.create_superuser(
            'super', 's@x.fr', 'pw')
        public = Etat.objects.create(nom='test public', public=True)
        Etat.objects.create(nom='test privé', public=False)
        self.lieu = Lieu.objects.create(
            nom='Lieu test', nature=NatureDeLieu.objects.create(
                nom='nature test'), etat=public)

    def _unpublished_event(self):
        return Evenement.objects.create(
            debut_date=date(2000, 1, 1), debut_lieu=self.lieu,
            etat=Etat.objects.get(nom='test privé'),
            circonstance='Non publié')

    def _draft_corpus(self):
        public = Etat.objects.get(nom='test public')
        prive = Etat.objects.get(nom='test privé')
        site = self.creer_site()
        self.letter_index = site.root_page.add_child(
            instance=LetterIndex(title='Index test', slug='index-test'))
        self.correspondant = Individu.objects.create(
            nom='Correspondant', etat=public)
        self.unpublished_individu = Individu.objects.create(
            nom='Individu non publié', etat=prive)
        self.unpublished_lieu = Lieu.objects.create(
            nom='Lieu non publié', nature=self.lieu.nature, etat=prive)
        return self.letter_index.add_child(instance=LetterCorpus(
            title='Corpus test', slug='corpus-test', live=False,
            person=self.correspondant))

    def _draft_letter(self, corpus, slug, **fields):
        senders = fields.pop('senders', [self.correspondant])
        recipients = fields.pop('recipients', [])
        fields.setdefault('writing_lieu', self.lieu)
        letter = Letter(title=slug, slug=slug, live=False, **fields)
        letter.senders = [LetterSender(person=p) for p in senders]
        letter.recipients = [LetterRecipient(person=p) for p in recipients]
        return corpus.add_child(instance=letter)

    def _publish(self, page):
        page.save_revision().publish()

    def _link(self, autorite, link_type):
        return f'<p><a linktype="{link_type}-link" id="{autorite.pk}">x</a></p>'

    def testUnpublishedPeopleAndPlacesAreFound(self):
        corpus = self._draft_corpus()
        cas = {
            'expéditeur': {'senders': [self.unpublished_individu]},
            'destinataire': {'recipients': [self.unpublished_individu]},
            'lieu de rédaction': {'writing_lieu': self.unpublished_lieu},
            'lieu de conservation': {'storage_place': self.unpublished_lieu},
        }
        for i, (nom, fields) in enumerate(cas.items()):
            with self.subTest(nom):
                letter = self._draft_letter(corpus, f'lettre-{i}', **fields)
                found = letter.get_unpublished_autorites()
                self.assertEqual(len(found), 1)
                self.assertIn(found[0], (
                    self.unpublished_individu, self.unpublished_lieu))
                self.assertEqual(letter.get_unpublished_links(), [])
        unpublished_corpus = self.letter_index.add_child(
            instance=LetterCorpus(
                title='Autre corpus', slug='autre-corpus', live=False,
                person=self.unpublished_individu))
        self.assertEqual(
            unpublished_corpus.get_unpublished_autorites(),
            [self.unpublished_individu])

    def testAnUnpublishedAutoriteIsListedOnce(self):
        corpus = self._draft_corpus()
        letter = self._draft_letter(
            corpus, 'lettre-doublon', senders=[self.unpublished_individu],
            recipients=[self.unpublished_individu])
        self.assertEqual(
            letter.get_unpublished_autorites(), [self.unpublished_individu])

    def testUnpublishedLinksAreFound(self):
        prive = Etat.objects.get(nom='test privé')
        unpublished_event = self._unpublished_event()
        corpus = self._draft_corpus()
        corpus.body = [('text', RichText(
            self._link(self.unpublished_individu, 'individu')
            + self._link(self.correspondant, 'individu')))]
        corpus.save()
        letter = self._draft_letter(
            corpus, 'lettre-liens',
            description=self._link(unpublished_event, 'evenement'),
            transcription=self._link(self.unpublished_individu, 'individu'),
            recipients=[self.unpublished_individu])
        self.assertEqual(
            corpus.get_unpublished_links(), [self.unpublished_individu])
        self.assertEqual(
            set(letter.get_unpublished_links()),
            {self.unpublished_individu, unpublished_event})
        # The people and places of the page are not links.
        self.assertEqual(corpus.get_unpublished_autorites(), [])

    def testPublicationIsNotBlocked(self):
        corpus = self._draft_corpus()
        letter = self._draft_letter(
            corpus, 'lettre-publiee', recipients=[self.unpublished_individu],
            description=self._link(self.unpublished_individu, 'individu'))
        self._publish(corpus)
        self._publish(Letter.objects.get(pk=letter.pk))
        self.assertTrue(Letter.objects.get(pk=letter.pk).live)

    def _warnings(self, response):
        return [
            m.message for m in response.context['messages']
            if m.level_tag == 'warning'
        ]

    def _post_edit(self, page, publish):
        # The second click must keep the session of the first one.
        if self.client.session.get('_auth_user_id') != str(self.super.pk):
            self.client.force_login(self.super)
        url = reverse('wagtailadmin_pages:edit', args=(page.pk,))
        data = querydict_from_html(
            self.client.get(url).content.decode(), form_id='page-edit-form')
        # The StreamField fields are filled in by JavaScript in the browser.
        if 'body-count' not in data:
            data['body-count'] = '0'
        if publish:
            data['action-publish'] = 'action-publish'
        return self.client.post(url, data, follow=True)

    def _letter_with_unpublished_autorites(self):
        corpus = self._draft_corpus()
        self._publish(corpus)
        return self._draft_letter(
            LetterCorpus.objects.get(pk=corpus.pk), 'lettre-admin',
            recipients=[self.unpublished_individu],
            writing_lieu=self.unpublished_lieu)

    def testTheFirstPublishClickWarnsAndPublishesNothing(self):
        letter = self._letter_with_unpublished_autorites()
        response = self._post_edit(letter, publish=True)
        self.assertFalse(Letter.objects.get(pk=letter.pk).live)
        avertissement, confirmation = self._warnings(response)
        self.assertIn('Attention', avertissement)
        self.assertIn('Individu non publié', avertissement)
        self.assertIn('Lieu non publié', avertissement)
        self.assertIn('état « test privé »', avertissement)
        self.assertIn('n’a pas été publiée', confirmation)

    def testTheSecondPublishClickPublishes(self):
        letter = self._letter_with_unpublished_autorites()
        self._post_edit(letter, publish=True)
        response = self._post_edit(letter, publish=True)
        self.assertTrue(Letter.objects.get(pk=letter.pk).live)
        self.assertEqual(self._warnings(response), [])

    def testAChangeAfterTheWarningAsksAgain(self):
        letter = self._letter_with_unpublished_autorites()
        self._post_edit(letter, publish=True)
        prive = Etat.objects.get(nom='test privé')
        draft = Letter.objects.get(pk=letter.pk).get_latest_revision_as_object()
        draft.description = self._link(
            self._unpublished_event(), 'evenement')
        draft.save_revision()
        response = self._post_edit(letter, publish=True)
        self.assertFalse(Letter.objects.get(pk=letter.pk).live)
        self.assertEqual(len(self._warnings(response)), 3)

    def testPublishingDoesNotWarnWhenEverythingIsPublished(self):
        corpus = self._draft_corpus()
        self._publish(corpus)
        letter = self._draft_letter(
            LetterCorpus.objects.get(pk=corpus.pk), 'lettre-propre',
            recipients=[self.correspondant])
        response = self._post_edit(letter, publish=True)
        self.assertTrue(Letter.objects.get(pk=letter.pk).live)
        self.assertEqual(self._warnings(response), [])

    def testSavingADraftDoesNotWarn(self):
        corpus = self._draft_corpus()
        letter = self._draft_letter(
            corpus, 'lettre-draft', recipients=[self.unpublished_individu])
        response = self._post_edit(letter, publish=False)
        self.assertFalse(Letter.objects.get(pk=letter.pk).live)
        self.assertEqual(self._warnings(response), [])

    def testTheHookAsksForAConfirmation(self):
        prive = Etat.objects.get(nom='test privé')
        unpublished_event = self._unpublished_event()
        corpus = self._draft_corpus()
        letter = self._draft_letter(
            corpus, 'lettre-hook', recipients=[self.unpublished_individu],
            description=self._link(unpublished_event, 'evenement'))
        request = RequestFactory().get('/')
        request.session = {}
        request._messages = FallbackStorage(request)
        reponse = confirm_unpublished_autorites(request, letter)
        self.assertEqual(reponse.status_code, 302)
        self.assertEqual(
            reponse.url, reverse('wagtailadmin_pages:edit', args=(letter.pk,)))
        liste = [m.message for m in get_messages(request)]
        self.assertEqual(len(liste), 3)
        self.assertIn('Individu non publié', liste[0])
        self.assertIn('introuvable pour certains lecteurs', liste[1])
        self.assertIn('événement', liste[1])
        # The same warnings again: the editor read them, so it goes on.
        self.assertIsNone(confirm_unpublished_autorites(request, letter))
        # Then it asks again.
        self.assertIsNotNone(confirm_unpublished_autorites(request, letter))

    def testTheHookIgnoresPagesWithoutWarnings(self):
        corpus = self._draft_corpus()
        letter = self._draft_letter(corpus, 'lettre-propre-hook')
        request = RequestFactory().get('/')
        request.session = {}
        request._messages = FallbackStorage(request)
        self.assertIsNone(confirm_unpublished_autorites(request, letter))
        self.assertEqual(list(get_messages(request)), [])


class ApiDeLettresTestCase(SiteDeLettresMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.utilisateur = get_user_model().objects.create_user(
            'editeur', 'e@x.fr')
        public = Etat.objects.create(nom='test public', public=True)
        nature = NatureDeLieu.objects.create(nom='ville')
        cls.paris = Lieu.objects.create(
            nom='Paris', nature=nature, etat=public)
        cls.rouen = Lieu.objects.create(
            nom='Rouen', nature=nature, etat=public)
        cls.hugo = Individu.objects.create(nom='Hugo', etat=public)
        cls.sand = Individu.objects.create(nom='Sand', etat=public)
        cls.chopin = Individu.objects.create(nom='Chopin', etat=public)
        cls.liszt = Individu.objects.create(nom='Liszt', etat=public)

    def setUp(self):
        # The API throttles through the cache.
        cache.clear()
        site = self.creer_site()
        self.racine = site.root_page
        self.index = self.publier(self.racine.add_child(
            instance=LetterIndex(
                title='Index', slug='index', owner=self.utilisateur)))
        self.corpus = self.creer_corpus('hugo', self.hugo)
        self.lettre_1 = self.creer_lettre(
            self.corpus, 'l1', [self.hugo], [self.sand], date(1850, 1, 2),
            self.paris, 'Un violon à Paris')
        self.lettre_2 = self.creer_lettre(
            self.corpus, 'l2', [self.sand], [self.hugo], date(1850, 6, 1),
            self.rouen, 'Un piano à Rouen')
        self.lettre_3 = self.creer_lettre(
            self.corpus, 'l3', [self.sand], [self.chopin], date(1851, 3, 3),
            self.paris, 'Un piano à Paris')
        self.lettre_4 = self.creer_lettre(
            self.corpus, 'l4', [self.hugo], [self.chopin], None, None,
            'Une lettre sans date')
        self.brouillon = self.creer_lettre(
            self.corpus, 'brouillon', [self.hugo], [self.liszt],
            date(1850, 2, 2), self.paris, 'Un violon non publié', live=False)
        self.autre_corpus = self.creer_corpus('liszt', self.liszt)
        self.creer_lettre(
            self.autre_corpus, 'ailleurs', [self.liszt], [self.hugo],
            date(1850, 1, 1), self.paris, 'Un violon ailleurs')

    def publier(self, page):
        revision = page.save_revision()
        revision.publish()
        return type(page).objects.get(pk=page.pk)

    def creer_corpus(self, slug, personne, live=True):
        corpus = self.index.add_child(instance=LetterCorpus(
            title=f'Corpus {slug}', slug=slug, person=personne,
            owner=self.utilisateur, live=live))
        return self.publier(corpus) if live else corpus

    def creer_lettre(
        self, corpus, slug, expediteurs, destinataires, date_de_redaction,
        lieu, transcription, live=True,
    ):
        lettre = Letter(
            title=slug, slug=slug, owner=self.utilisateur, live=live,
            writing_date=date_de_redaction, writing_lieu=lieu,
            transcription=f'<p>{transcription}</p>')
        lettre.senders = [LetterSender(person=p) for p in expediteurs]
        lettre.recipients = [LetterRecipient(person=p) for p in destinataires]
        lettre = corpus.add_child(instance=lettre)
        return self.publier(lettre) if live else lettre

    def url_du_corpus(self, corpus=None):
        return f'/api/correspondance/{(corpus or self.corpus).pk}/'

    def url_des_lettres(self, corpus=None):
        return f'{self.url_du_corpus(corpus)}lettres/'

    def titres(self, url, **parametres):
        response = self.client.get(url, parametres)
        self.assertEqual(response.status_code, 200, response.content)
        donnees = response.json()
        self.assertEqual(donnees['meta']['total_count'], len(donnees['items']))
        return [lettre['title'] for lettre in donnees['items']]

    def corpus_json(self, **parametres):
        response = self.client.get(self.url_du_corpus(), parametres)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def comptes(self, **parametres):
        donnees = self.corpus_json(**parametres)
        return (
            donnees['total_count'], donnees['from_count'],
            donnees['to_count'])

    # Corpus

    def test_charge_utile_du_corpus(self):
        donnees = self.corpus_json()
        self.assertEqual(set(donnees), {
            'person', 'body', 'year_choices', 'person_choices',
            'writing_place_choices', 'total_count', 'from_count',
            'to_count'})
        self.assertEqual(donnees['person']['id'], self.hugo.pk)
        self.assertEqual(donnees['person']['meta']['type'], 'libretto.Individu')
        self.assertEqual(donnees['body'], [])
        self.assertEqual(donnees['total_count'], 4)
        self.assertEqual(donnees['from_count'], 2)
        self.assertEqual(donnees['to_count'], 1)

    def test_choix_d_annees(self):
        self.assertEqual(self.corpus_json()['year_choices'], [
            {'year': 1850, 'count': 2},
            {'year': 1851, 'count': 1},
            {'year': None, 'count': 1},
        ])

    def test_choix_de_personnes(self):
        choix = {p['id'] for p in self.corpus_json()['person_choices']}
        self.assertEqual(
            choix, {self.hugo.pk, self.sand.pk, self.chopin.pk})

    def test_choix_de_lieux(self):
        choix = {p['id'] for p in self.corpus_json()['writing_place_choices']}
        self.assertEqual(choix, {self.paris.pk, self.rouen.pk})

    def test_le_corpus_ne_compte_pas_les_brouillons_ni_les_autres_corpus(self):
        donnees = self.corpus_json()
        self.assertNotIn(
            self.liszt.pk, {p['id'] for p in donnees['person_choices']})
        self.assertEqual(sum(a['count'] for a in donnees['year_choices']), 4)

    def test_corpus_inconnu(self):
        self.assertEqual(
            self.client.get('/api/correspondance/999999/').status_code, 404)
        self.assertEqual(
            self.client.get('/api/correspondance/999999/lettres/').status_code,
            404)

    def test_corpus_non_publie(self):
        brouillon = self.creer_corpus('brouillon', self.sand, live=False)
        self.assertEqual(
            self.client.get(self.url_du_corpus(brouillon)).status_code, 404)
        self.assertEqual(
            self.client.get(self.url_des_lettres(brouillon)).status_code, 404)

    def test_une_page_qui_n_est_pas_un_corpus(self):
        self.assertEqual(
            self.client.get(f'/api/correspondance/{self.index.pk}/').status_code,
            404)
        self.assertEqual(
            self.client.get(
                f'/api/correspondance/{self.lettre_1.pk}/').status_code,
            404)

    def test_filtre_par_annee(self):
        self.assertEqual(self.comptes(year='1850'), (2, 1, 1))
        self.assertEqual(self.comptes(year='1851'), (1, 0, 0))
        self.assertEqual(self.comptes(year='1900'), (0, 0, 0))

    def test_filtre_sans_annee(self):
        self.assertEqual(self.comptes(year='null'), (1, 1, 0))

    def test_filtre_d_annee_invalide_ignore(self):
        self.assertEqual(self.comptes(year='abc'), (4, 2, 1))

    def test_filtre_par_personne(self):
        self.assertEqual(self.comptes(person=self.sand.pk), (3, 1, 1))
        self.assertEqual(self.comptes(person=self.chopin.pk), (2, 1, 0))
        self.assertEqual(self.comptes(person=self.liszt.pk), (0, 0, 0))

    def test_filtre_par_lieu_de_redaction(self):
        self.assertEqual(self.comptes(writing_place=self.paris.pk), (2, 1, 0))
        self.assertEqual(self.comptes(writing_place=self.rouen.pk), (1, 0, 1))

    def test_filtres_combines(self):
        self.assertEqual(
            self.comptes(year='1850', person=self.sand.pk), (2, 1, 1))
        self.assertEqual(
            self.comptes(
                year='1850', person=self.sand.pk,
                writing_place=self.rouen.pk),
            (1, 0, 1))

    def test_les_filtres_restreignent_les_choix(self):
        donnees = self.corpus_json(person=self.chopin.pk)
        self.assertEqual(
            {p['id'] for p in donnees['person_choices']},
            {self.hugo.pk, self.sand.pk, self.chopin.pk})
        self.assertEqual(
            {p['id'] for p in donnees['writing_place_choices']},
            {self.paris.pk})

    def test_champs_imbriques_du_corpus(self):
        donnees = self.corpus_json(**{
            'fields': 'person(nom),person_choices(nom),'
                      'writing_place_choices(nom,nature)'})
        self.assertEqual(donnees['person']['nom'], 'Hugo')
        self.assertEqual(
            {p['nom'] for p in donnees['person_choices']},
            {'Hugo', 'Sand', 'Chopin'})
        self.assertEqual(
            {(l['nom'], l['nature']['id'])
             for l in donnees['writing_place_choices']},
            {('Paris', self.paris.nature_id), ('Rouen', self.rouen.nature_id)})

    # Letters

    def test_toutes_les_lettres_publiees(self):
        self.assertEqual(
            self.titres(self.url_des_lettres()), ['l1', 'l2', 'l3', 'l4'])

    def test_onglet_expediteur(self):
        self.assertEqual(
            self.titres(self.url_des_lettres(), tab='from'), ['l1', 'l4'])

    def test_onglet_destinataire(self):
        self.assertEqual(
            self.titres(self.url_des_lettres(), tab='to'), ['l2'])

    def test_onglet_autres(self):
        self.assertEqual(
            self.titres(self.url_des_lettres(), tab='other'), ['l3'])

    def test_onglet_inconnu_donne_toutes_les_lettres(self):
        self.assertEqual(
            self.titres(self.url_des_lettres(), tab='autre'),
            ['l1', 'l2', 'l3', 'l4'])

    def test_les_brouillons_ne_sont_jamais_listes(self):
        for tab in ('all', 'from', 'to', 'other'):
            with self.subTest(tab=tab):
                self.assertNotIn(
                    'brouillon',
                    self.titres(self.url_des_lettres(), tab=tab))
        self.assertNotIn(
            'brouillon',
            self.titres(self.url_des_lettres(), search='violon'))
        self.assertNotIn(
            'brouillon', self.titres(self.url_des_lettres(), year='1850'))

    def test_les_lettres_d_un_autre_corpus_ne_sont_pas_listees(self):
        self.assertNotIn('ailleurs', self.titres(self.url_des_lettres()))
        self.assertEqual(
            self.titres(self.url_des_lettres(self.autre_corpus)), ['ailleurs'])

    def test_lettres_filtrees_par_annee(self):
        self.assertEqual(
            self.titres(self.url_des_lettres(), year='1850'), ['l1', 'l2'])
        self.assertEqual(
            self.titres(self.url_des_lettres(), year='null'), ['l4'])

    def test_lettres_filtrees_par_personne(self):
        self.assertEqual(
            self.titres(self.url_des_lettres(), person=self.chopin.pk),
            ['l3', 'l4'])

    def test_lettres_filtrees_par_lieu(self):
        self.assertEqual(
            self.titres(self.url_des_lettres(), writing_place=self.paris.pk),
            ['l1', 'l3'])

    def test_filtres_et_onglet_combines(self):
        self.assertEqual(
            self.titres(
                self.url_des_lettres(), tab='from', person=self.chopin.pk),
            ['l4'])
        self.assertEqual(
            self.titres(self.url_des_lettres(), tab='to', year='1851'), [])

    def test_recherche(self):
        self.assertEqual(
            self.titres(self.url_des_lettres(), search='piano'), ['l2', 'l3'])
        self.assertEqual(
            self.titres(self.url_des_lettres(), search='violon'), ['l1'])
        self.assertEqual(
            self.titres(self.url_des_lettres(), search='clavecin'), [])

    def test_recherche_et_filtres_combines(self):
        self.assertEqual(
            self.titres(
                self.url_des_lettres(), search='piano',
                writing_place=self.rouen.pk),
            ['l2'])

    def test_pagination(self):
        reponse = self.client.get(self.url_des_lettres(), {
            'limit': 2, 'offset': 1}).json()
        self.assertEqual(reponse['meta']['total_count'], 4)
        self.assertEqual([l['title'] for l in reponse['items']], ['l2', 'l3'])

    def test_champs_imbriques_des_lettres(self):
        reponse = self.client.get(self.url_des_lettres(), {
            'fields': 'senders(person(nom)),recipients(person(nom)),'
                      'writing_lieu(nom),writing_date',
            'tab': 'to'}).json()
        (lettre,) = reponse['items']
        self.assertEqual(
            [e['person']['nom'] for e in lettre['senders']], ['Sand'])
        self.assertEqual(
            [d['person']['nom'] for d in lettre['recipients']], ['Hugo'])
        self.assertEqual(lettre['writing_lieu']['nom'], 'Rouen')
        self.assertEqual(lettre['writing_date'], '1850-06-01')

    def test_lettre_sans_lieu_de_redaction(self):
        reponse = self.client.get(self.url_des_lettres(), {
            'fields': 'writing_lieu(nom)', 'year': 'null'}).json()
        self.assertIsNone(reponse['items'][0]['writing_lieu'])

    def test_total_du_corpus_dans_l_api_des_pages_ignore_les_brouillons(self):
        reponse = self.client.get(
            f'/api/pages/{self.corpus.pk}/',
            {'fields': 'total_count,from_count,to_count'}).json()
        self.assertEqual(
            (reponse['total_count'], reponse['from_count'],
             reponse['to_count']),
            (4, 2, 1))


class ApiDesPagesTestCase(SiteDeLettresMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.utilisateur = get_user_model().objects.create_user(
            'editeur', 'e@x.fr', first_name='Édith', last_name='Éditrice')
        cls.public = Etat.objects.create(nom='test public', public=True)

    def setUp(self):
        cache.clear()
        self.racine = self.creer_site().root_page
        self.racine.owner = self.utilisateur
        self.racine.save()
        self.index = self.publier(self.racine.add_child(
            instance=LetterIndex(
                title='Index', slug='index', owner=self.utilisateur)))
        self.corpus = self.publier(self.index.add_child(
            instance=LetterCorpus(
                title='Corpus', slug='corpus', owner=self.utilisateur,
                person=Individu.objects.create(
                    nom='Hugo', etat=self.public))))
        self.lettres = [
            self.publier(self.corpus.add_child(instance=Letter(
                title=f'Lettre {i}', slug=f'lettre-{i}',
                owner=self.utilisateur)))
            for i in (1, 2, 3)]

    def publier(self, page):
        page.save_revision().publish()
        return type(page).objects.get(pk=page.pk)

    def trouver(self, chemin):
        return self.client.get('/api/pages/find/', {'html_path': chemin})

    def donnees_de_page(self, response):
        return json.loads(unquote(response.headers['X-Page-Data']))

    def test_redirige_vers_la_page(self):
        response = self.trouver('/index/corpus/lettre-2/')
        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            response.url.endswith(f'/api/pages/{self.lettres[1].pk}/'),
            response.url)
        self.assertEqual(self.client.get(response.url).status_code, 200)

    def test_la_barre_oblique_finale_est_facultative(self):
        for chemin in ('index/corpus/lettre-2', '/index/corpus/lettre-2'):
            with self.subTest(chemin=chemin):
                self.assertEqual(
                    self.donnees_de_page(self.trouver(chemin))['id'],
                    self.lettres[1].pk)

    def test_en_tete_de_la_page(self):
        donnees = self.donnees_de_page(self.trouver('/index/corpus/lettre-2/'))
        lettre = self.lettres[1]
        self.assertEqual(donnees['id'], lettre.pk)
        self.assertEqual(donnees['type'], 'correspondence.Letter')
        self.assertEqual(donnees['title'], 'Lettre 2')
        self.assertEqual(donnees['url'], '/musicaletters/index/corpus/lettre-2/')
        self.assertEqual(
            donnees['first_published_at'],
            lettre.first_published_at.isoformat())
        self.assertIn('seo_title', donnees)
        self.assertIn('search_description', donnees)

    def test_en_tete_des_ancetres(self):
        donnees = self.donnees_de_page(self.trouver('/index/corpus/lettre-2/'))
        self.assertEqual(
            [(a['id'], a['title']) for a in donnees['ancestors']],
            [(self.racine.pk, self.racine.title),
             (self.index.pk, 'Index'), (self.corpus.pk, 'Corpus')])

    def test_en_tete_du_proprietaire(self):
        donnees = self.donnees_de_page(self.trouver('/index/corpus/lettre-2/'))
        for proprietaire in (
            donnees['owner'], donnees['ancestors'][-1]['owner'],
        ):
            self.assertEqual(proprietaire['id'], self.utilisateur.pk)
            self.assertEqual(proprietaire['username'], 'editeur')
            self.assertEqual(proprietaire['first_name'], 'Édith')
            self.assertEqual(proprietaire['last_name'], 'Éditrice')

    def test_pages_voisines(self):
        donnees = self.donnees_de_page(self.trouver('/index/corpus/lettre-2/'))
        self.assertEqual(donnees['previous'], {
            'title': 'Lettre 1', 'url': '/musicaletters/index/corpus/lettre-1/'})
        self.assertEqual(donnees['next'], {
            'title': 'Lettre 3', 'url': '/musicaletters/index/corpus/lettre-3/'})

    def test_premiere_et_derniere_pages(self):
        premiere = self.donnees_de_page(
            self.trouver('/index/corpus/lettre-1/'))
        self.assertIsNone(premiere['previous'])
        self.assertEqual(premiere['next']['title'], 'Lettre 2')
        derniere = self.donnees_de_page(self.trouver('/index/corpus/lettre-3/'))
        self.assertEqual(derniere['previous']['title'], 'Lettre 2')
        self.assertIsNone(derniere['next'])

    def test_chemin_inconnu(self):
        self.assertEqual(self.trouver('/index/inconnu/').status_code, 404)

    def test_chemin_manquant(self):
        self.assertEqual(self.client.get('/api/pages/find/').status_code, 404)

    def test_page_non_publiee(self):
        self.lettres[1].unpublish()
        self.assertEqual(
            self.trouver('/index/corpus/lettre-2/').status_code, 404)
        self.assertEqual(self.client.get(
            f'/api/pages/{self.lettres[1].pk}/').status_code, 404)
