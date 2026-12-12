import json
import re
from datetime import date

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TransactionTestCase, override_settings
from django.db.models.fields.files import FieldFile
from django.urls import reverse
from wagtail.models import ModelLogEntry

from libretto.models import (
    Etat, Evenement, GenreDOeuvre, Lieu, NatureDeLieu, Oeuvre, Source, TypeDeSource,
)
from .models import (
    Dossier, KIND_EVENEMENTS, KIND_OEUVRES, KIND_SOURCES, KINDS_ORDER,
    SELECTION_FIELDS,
)


class DossierFixtureMixin:
    """A merged dossier presenting several kinds of data at once, with one
    in-criteria and one out-of-criteria object per kind."""

    def setUp(self):
        cls = self  # per-test fixtures (truncated between tests)
        cls.etat = Etat.objects.create(nom='public', slug='public',
                                       public=True)
        User = get_user_model()
        cls.user = User.objects.create_superuser(
            'test_superuser', 'a@b.com', 'test_password')

        nature = NatureDeLieu.objects.create(nom='ville', slug='ville')
        cls.lieu = Lieu.objects.create(
            nom='Rouen', slug='rouen', nature=nature,
            etat=cls.etat, owner=cls.user)
        autre_lieu = Lieu.objects.create(
            nom='Paris', slug='paris', nature=nature,
            etat=cls.etat, owner=cls.user)

        cls.evenement = Evenement.objects.create(
            debut_date=date(1850, 3, 14), debut_lieu=cls.lieu,
            etat=cls.etat, owner=cls.user)
        cls.evenement_hors_criteres = Evenement.objects.create(
            debut_date=date(1950, 3, 14), debut_lieu=autre_lieu,
            etat=cls.etat, owner=cls.user)

        cls.oeuvre = Oeuvre.objects.create(
            titre='Carmen', slug='carmen', creation_date=date(1875, 3, 3),
            creation_lieu=cls.lieu, etat=cls.etat, owner=cls.user)
        cls.oeuvre_hors_criteres = Oeuvre.objects.create(
            titre='Ailleurs', slug='ailleurs', creation_date=date(1875, 3, 3),
            creation_lieu=autre_lieu, etat=cls.etat, owner=cls.user)

        type_de_source = TypeDeSource.objects.create(
            nom='programme', slug='programme')
        cls.source = Source.objects.create(
            type=type_de_source, date=date(1860, 1, 1),
            etat=cls.etat, owner=cls.user)
        cls.source.lieux.add(cls.lieu)
        Source.objects.create(  # hors critères (aucun lieu)
            type=type_de_source, date=date(1860, 1, 1),
            etat=cls.etat, owner=cls.user)

        cls.dossier = Dossier.objects.create(
            types_de_donnees=[KIND_EVENEMENTS, KIND_OEUVRES, KIND_SOURCES],
            titre='Multi', slug='multi', presentation='<p>x</p>',
            debut=date(1800, 1, 1), fin=date(1900, 12, 31),
            etat=cls.etat, owner=cls.user)
        cls.dossier.lieux.add(cls.lieu)
        self.client.force_login(self.user)

    def refreshed(self):
        return Dossier.objects.get(pk=self.dossier.pk)

    def url(self, name):
        return reverse(f'wagtailsnippets_dossiers_dossier:{name}',
                       args=(self.dossier.pk,))

    def get_edit_html(self):
        response = self.client.get(self.url('edit'))
        self.assertEqual(response.status_code, 200)
        return response.content.decode()


# The real (PostgreSQL) search backend indexes every saved object through a
# background task whose separate connection conflicts with the test
# transaction; searching is not what is under test here, so it is swapped for
# the no-op fallback backend. A TransactionTestCase (truncation-based
# teardown) is used for the same reason: wagtail's ReferenceIndex writes
# from signal handlers clash with the in-transaction constraint check of a
# plain TestCase.
@override_settings(WAGTAILSEARCH_BACKENDS={
    'default': {
        'BACKEND': 'wagtail.search.backends.database.fallback',
    },
})
class DossierTestCase(DossierFixtureMixin, TransactionTestCase):
    """Shared dynamic criteria, per-kind querysets/counts, static freezing via
    the admin conversion actions, and the kind-scoped URL/API gating."""

    # -- Model ----------------------------------------------------------------

    def test_counts_and_querysets_per_kind(self):
        dossier = self.refreshed()
        self.assertEqual(dossier.active_kinds,
                         [KIND_EVENEMENTS, KIND_OEUVRES, KIND_SOURCES])
        self.assertEqual(dossier.counts(),
                         {KIND_EVENEMENTS: 1, KIND_OEUVRES: 1,
                          KIND_SOURCES: 1})
        self.assertQuerySetEqual(dossier.get_queryset(KIND_EVENEMENTS),
                                 [self.evenement])
        self.assertQuerySetEqual(dossier.get_queryset(KIND_OEUVRES),
                                 [self.oeuvre])
        self.assertQuerySetEqual(dossier.get_queryset(KIND_SOURCES),
                                 [self.source])

    def test_static_selection_wins_over_criteria(self):
        dossier = self.refreshed()
        dossier.evenements.add(self.evenement_hors_criteres)
        self.assertQuerySetEqual(dossier.get_queryset(KIND_EVENEMENTS),
                                 [self.evenement_hors_criteres])
        # The other kinds still follow the dynamic criteria.
        self.assertQuerySetEqual(dossier.get_queryset(KIND_OEUVRES),
                                 [self.oeuvre])
        # The dynamic queryset remains available explicitly.
        self.assertQuerySetEqual(
            dossier.get_queryset(KIND_EVENEMENTS, dynamic=True),
            [self.evenement])

    def test_unknown_kind(self):
        with self.assertRaises(ValueError):
            self.dossier.get_queryset('photos')

    # -- Admin conversion actions --------------------------------------------

    def test_convert_to_static_then_back_to_dynamic(self):
        convert_url = reverse('admin:dossiers_dossier_convert_static',
                              args=(self.dossier.pk,))
        response = self.client.get(convert_url)
        self.assertEqual(response.status_code, 200)
        response = self.client.post(convert_url)
        self.assertEqual(response.status_code, 302)
        dossier = self.refreshed()
        self.assertQuerySetEqual(dossier.evenements.all(), [self.evenement])
        self.assertQuerySetEqual(dossier.oeuvres.all(), [self.oeuvre])
        self.assertQuerySetEqual(dossier.sources.all(), [self.source])
        # Once frozen, changing the criteria does not change the selection.
        dossier.debut = date(1990, 1, 1)
        self.assertQuerySetEqual(dossier.get_queryset(KIND_EVENEMENTS),
                                 [self.evenement])
        # An already-static dossier cannot be converted again: the view
        # redirects back to the change form (and the button is hidden).
        response = self.client.get(convert_url)
        self.assertEqual(response.status_code, 302)

        revert_url = reverse('admin:dossiers_dossier_convert_dynamic',
                             args=(self.dossier.pk,))
        response = self.client.post(revert_url)
        self.assertEqual(response.status_code, 302)
        dossier = self.refreshed()
        self.assertFalse(dossier.evenements.exists())
        self.assertFalse(dossier.oeuvres.exists())
        self.assertFalse(dossier.sources.exists())

    # -- Django views ---------------------------------------------------------

    def test_detail_and_kind_scoped_pages(self):
        self.assertEqual(
            self.client.get('/dossiers/multi/').status_code, 200)
        for kind in (KIND_EVENEMENTS, KIND_OEUVRES, KIND_SOURCES):
            self.assertEqual(
                self.client.get(f'/dossiers/multi/{kind}/data').status_code,
                200, kind)
        for kind in (KIND_EVENEMENTS, KIND_OEUVRES):
            self.assertEqual(
                self.client.get(f'/dossiers/multi/{kind}/stats').status_code,
                200, kind)
            self.assertEqual(
                self.client.get(
                    f'/dossiers/multi/{kind}/geojson').status_code,
                200, kind)

    def test_permanent_pk_pages(self):
        pk = self.dossier.pk
        self.assertEqual(
            self.client.get(f'/dossiers/id/{pk}/').status_code, 200)
        self.assertEqual(
            self.client.get(f'/dossiers/id/{pk}/evenements/data').status_code,
            200)
        self.assertEqual(
            self.client.get(f'/dossiers/id/{pk}/oeuvres/stats').status_code,
            200)

    def test_kind_gating(self):
        Dossier.objects.filter(pk=self.dossier.pk).update(
            types_de_donnees=[KIND_OEUVRES])
        self.assertEqual(
            self.client.get('/dossiers/multi/evenements/data').status_code,
            404)
        self.assertEqual(
            self.client.get('/dossiers/multi/oeuvres/data').status_code, 200)

    def test_legacy_redirects(self):
        response = self.client.get('/dossiers/multi/data')
        self.assertEqual(response.status_code, 301)
        self.assertEqual(response.headers['Location'],
                         '/dossiers/multi/evenements/data')
        response = self.client.get('/dossiers/multi/stats')
        self.assertEqual(response.status_code, 301)
        self.assertEqual(response.headers['Location'],
                         '/dossiers/multi/evenements/stats')

    # -- Public API -----------------------------------------------------------

    def test_api_retrieve(self):
        response = self.client.get(f'/api/public/dossiers/{self.dossier.pk}/')
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['kinds'],
                         [KIND_EVENEMENTS, KIND_OEUVRES, KIND_SOURCES])
        self.assertEqual(data['stats_kinds'], [KIND_EVENEMENTS, KIND_OEUVRES])
        self.assertEqual(data['counts'],
                         {KIND_EVENEMENTS: 1, KIND_OEUVRES: 1,
                          KIND_SOURCES: 1})

    def test_api_list_defers_counts(self):
        # The index renders cards fast by not computing counts inline: each
        # card carries counts=None and the frontend fetches them on demand.
        response = self.client.get('/api/public/dossiers/')
        self.assertEqual(response.status_code, 200)
        cards = response.json()['dossiers']
        card = next(c for c in cards if c['id'] == self.dossier.pk)
        self.assertEqual(card['kinds'],
                         [KIND_EVENEMENTS, KIND_OEUVRES, KIND_SOURCES])
        self.assertIsNone(card['counts'])

    def test_api_counts_action(self):
        # The on-demand counts endpoint returns the same live, static-wins
        # counts the index used to compute inline.
        response = self.client.get('/api/public/dossiers/counts/',
                                   {'ids': str(self.dossier.pk)})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {str(self.dossier.pk): {KIND_EVENEMENTS: 1, KIND_OEUVRES: 1,
                                    KIND_SOURCES: 1}})
        # Unpublished/unknown ids are simply absent from the response.
        self.assertEqual(
            self.client.get('/api/public/dossiers/counts/',
                            {'ids': '999999999'}).json(), {})

    def test_api_kind_actions_are_gated(self):
        base = f'/api/public/dossiers/{self.dossier.pk}'
        self.assertEqual(
            self.client.get(f'{base}/evenements/').json()['count'], 1)
        self.assertEqual(self.client.get(f'{base}/oeuvres/').json()['count'],
                         1)
        self.assertEqual(self.client.get(f'{base}/sources/').json()['count'],
                         1)
        Dossier.objects.filter(pk=self.dossier.pk).update(
            types_de_donnees=[KIND_SOURCES])
        self.assertEqual(
            self.client.get(f'{base}/evenements/').json()['count'], 0)
        self.assertEqual(self.client.get(f'{base}/oeuvres/').json()['count'],
                         0)
        self.assertEqual(self.client.get(f'{base}/sources/').json()['count'],
                         1)

    def test_api_geojson_and_stats_kinds(self):
        base = f'/api/public/dossiers/{self.dossier.pk}'
        for kind in (KIND_EVENEMENTS, KIND_OEUVRES):
            response = self.client.get(f'{base}/geojson/', {'kind': kind})
            self.assertEqual(response.status_code, 200, kind)
            self.assertEqual(response.json()['type'], 'FeatureCollection')
            response = self.client.get(f'{base}/stats/', {'kind': kind})
            self.assertEqual(response.status_code, 200, kind)
        # Sources have no map/stats: empty payloads.
        self.assertEqual(
            self.client.get(f'{base}/geojson/',
                            {'kind': KIND_SOURCES}).json()['features'],
            [])
        self.assertEqual(
            self.client.get(f'{base}/stats/', {'kind': KIND_SOURCES}).json(),
            {})


@override_settings(WAGTAILSEARCH_BACKENDS={
    'default': {
        'BACKEND': 'wagtail.search.backends.database.fallback',
    },
})
class DossierWagtailPanelsTestCase(TransactionTestCase):
    """The Wagtail form hides the criteria and manual selections that do not
    apply to the ticked « types de données », the way ``js/dossier_admin.js``
    does in the Django admin. It relies on ``w-rules``, Wagtail's own
    conditional-visibility Stimulus controller, so these tests pin down the
    markup contract it needs."""

    def setUp(self):
        self.etat = Etat.objects.create(nom='public', slug='public',
                                        public=True)
        self.user = get_user_model().objects.create_superuser(
            'test_superuser', 'a@b.com', 'test_password')
        self.client.force_login(self.user)
        self.dossier = Dossier.objects.create(
            titre='Test', slug='test-panels', presentation='p',
            etat=self.etat, owner=self.user)

    def get_edit_html(self):
        response = self.client.get(reverse(
            'wagtailsnippets_dossiers_dossier:edit', args=(self.dossier.pk,)))
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    @staticmethod
    def rules(*kinds):
        # As rendered in the HTML attribute, i.e. with escaped quotes.
        return json.dumps(
            {'types_de_donnees': list(kinds)}).replace('"', '&quot;')

    def test_every_target_carries_its_own_controller(self):
        # ``w-rules`` only toggles targets inside its own element. Rather than
        # relying on a shared ancestor declaring the controller — which nothing
        # would keep in place — every panel carrying a rule is its own
        # controller, and this test is what enforces that.
        html = self.get_edit_html()
        tags = re.findall(r'<\w+[^>]*\bdata-w-rules=[^>]*>', html)
        self.assertTrue(tags)
        for tag in tags:
            self.assertIn('data-controller="w-rules"', tag)
            self.assertIn('data-w-rules-target="show"', tag)
            self.assertIn('data-action="change@document-&gt;w-rules#resolve"',
                          tag)
        self.assertEqual(html.count('data-controller="w-rules"'), len(tags))

    def test_each_kind_reveals_its_own_panels(self):
        html = self.get_edit_html()
        expected = {
            # « Sélection dynamique » as a whole and « Total »: any kind
            # ticked.
            self.rules(*KINDS_ORDER): 2,
            # circonstance, saisons, sélection manuelle.
            self.rules(KIND_EVENEMENTS): 3,
            # genres, sélection manuelle.
            self.rules(KIND_OEUVRES): 2,
            # types de source, sélection manuelle.
            self.rules(KIND_SOURCES): 2,
        }
        for rule, count in expected.items():
            self.assertEqual(html.count(rule), count, rule)
        self.assertEqual(html.count('data-w-rules-target="show"'),
                         sum(expected.values()))

    def test_rules_are_carried_by_collapsible_panel_elements(self):
        # ``w-rules`` hides a target by setting ``hidden``, which only has a
        # visible effect on the panel wrappers (a top-level ``.w-panel``
        # section, or a ``.w-panel__wrapper`` inside a MultiFieldPanel).
        for tag in re.findall(r'<\w+[^>]*data-w-rules-target="show"[^>]*>',
                              self.get_edit_html()):
            self.assertTrue(
                re.search(r'class="[^"]*w-panel(__wrapper)?[\s"]', tag), tag)


@override_settings(WAGTAILSEARCH_BACKENDS={
    'default': {
        'BACKEND': 'wagtail.search.backends.database.fallback',
    },
})
class DossierWagtailConversionTestCase(DossierFixtureMixin, TransactionTestCase):
    """« Convertir en dossier statique » and its reverse, in the Wagtail admin:
    header buttons, confirmation pages and permissions."""

    # The help text of the « Total » panel quotes both labels, so the buttons
    # are told apart by their URL.
    def convert_url(self):
        return self.url('convert_static')

    def revert_url(self):
        return self.url('convert_dynamic')

    # -- Header buttons -------------------------------------------------------

    def test_buttons_reflect_the_current_state(self):
        # Purely dynamic: only the freezing action is offered.
        html = self.get_edit_html()
        self.assertIn(self.convert_url(), html)
        self.assertNotIn(self.revert_url(), html)

        # Fully static: only the way back is offered.
        self.refreshed().convert_to_static()
        html = self.get_edit_html()
        self.assertNotIn(self.convert_url(), html)
        self.assertIn(self.revert_url(), html)

        # Partially static: both, since each kind is frozen independently.
        self.refreshed().oeuvres.clear()
        html = self.get_edit_html()
        self.assertIn(self.convert_url(), html)
        self.assertIn(self.revert_url(), html)

    def test_no_buttons_without_a_kind_of_data(self):
        Dossier.objects.filter(pk=self.dossier.pk).update(types_de_donnees=[])
        html = self.get_edit_html()
        self.assertNotIn(self.convert_url(), html)
        self.assertNotIn(self.revert_url(), html)
        # And the URLs are not reachable either.
        self.assertEqual(self.client.get(self.url('convert_static')).status_code,
                         404)
        self.assertEqual(self.client.get(self.url('convert_dynamic')).status_code,
                         404)

    # -- Conversion -----------------------------------------------------------

    def test_convert_to_static_then_back_to_dynamic(self):
        convert_url = self.url('convert_static')
        response = self.client.get(convert_url)
        self.assertEqual(response.status_code, 200)
        # The confirmation page announces what each kind will freeze.
        html = response.content.decode()
        for label in ('Événements', 'Œuvres', 'Sources'):
            self.assertIn(f'<dt>{label}</dt>', html)
        self.assertEqual(
            html.count('1 donnée sera figée dans la sélection manuelle.'), 3)

        response = self.client.post(convert_url)
        self.assertRedirects(response, self.url('edit'))
        dossier = self.refreshed()
        self.assertQuerySetEqual(dossier.evenements.all(), [self.evenement])
        self.assertQuerySetEqual(dossier.oeuvres.all(), [self.oeuvre])
        self.assertQuerySetEqual(dossier.sources.all(), [self.source])
        # Frozen: the criteria no longer drive the selection.
        dossier.debut = date(1990, 1, 1)
        self.assertQuerySetEqual(dossier.get_queryset(KIND_EVENEMENTS),
                                 [self.evenement])

        # Already static: the page redirects instead of offering a no-op.
        self.assertRedirects(self.client.get(convert_url), self.url('edit'))

        revert_url = self.url('convert_dynamic')
        self.assertEqual(self.client.get(revert_url).status_code, 200)
        self.assertRedirects(self.client.post(revert_url), self.url('edit'))
        dossier = self.refreshed()
        self.assertFalse(dossier.evenements.exists())
        self.assertFalse(dossier.oeuvres.exists())
        self.assertFalse(dossier.sources.exists())

    def test_conversions_save_a_revision_and_a_log_entry(self):
        self.client.post(self.url('convert_static'))
        revision = self.refreshed().latest_revision
        self.assertEqual(revision.user, self.user)
        self.assertEqual(len(revision.content['dossierevenement_set']), 1)
        entry = ModelLogEntry.objects.get(
            object_id=str(self.dossier.pk), action='dossiers.convert_to_static')
        self.assertEqual(entry.revision, revision)
        self.assertEqual(entry.user, self.user)

        self.client.post(self.url('convert_dynamic'))
        revision = self.refreshed().latest_revision
        self.assertEqual(revision.content['dossierevenement_set'], [])
        entry = ModelLogEntry.objects.get(
            object_id=str(self.dossier.pk),
            action='dossiers.convert_to_dynamic')
        self.assertEqual(entry.revision, revision)

    def test_history_shows_the_conversions(self):
        self.client.post(self.url('convert_static'))
        response = self.client.get(reverse(
            'wagtailsnippets_dossiers_dossier:history',
            args=(self.dossier.pk,)))
        self.assertContains(response, 'Converti en dossier statique')

    # -- Permissions ----------------------------------------------------------

    def test_conversion_is_scoped_to_the_owner(self):
        User = get_user_model()
        other = User.objects.create_user('autre', 'autre@b.com', 'pw',
                                         is_staff=True)
        other.user_permissions.add(
            Permission.objects.get(content_type__app_label='wagtailadmin',
                                   codename='access_admin'),
            Permission.objects.get(content_type__app_label='dossiers',
                                   codename='change_dossier'))
        self.client.force_login(other)
        # Owned by another user, outside `other`'s hierarchy: invisible.
        self.assertEqual(self.client.get(self.url('convert_static')).status_code,
                         404)
        self.assertEqual(self.client.post(self.url('convert_static')).status_code,
                         404)
        self.assertTrue(self.refreshed().evenements.count() == 0)


@override_settings(WAGTAILSEARCH_BACKENDS={
    'default': {
        'BACKEND': 'wagtail.search.backends.database.fallback',
    },
})
class DossierSelectionTestCase(DossierFixtureMixin, TransactionTestCase):
    """The selections of a dossier, edited in the chooser modal."""

    @property
    def CHOOSER_URL(self):
        return reverse('dossier_selection_oeuvres:choose')

    def post_form(self, url=None, **extra):
        """Posts the dossier edit form as the browser would, plus ``extra``.
        ``url`` is the edit page by default."""
        url = url or self.url('edit')
        form = self.client.get(url).context['form']
        data = {name: value for name, value in form.initial.items()
                if value is not None
                and not isinstance(value, (list, FieldFile))}
        data['types_de_donnees'] = form.initial['types_de_donnees']
        # The only formset left: the dossier has no row in it.
        data.update({'dossieruser_set-TOTAL_FORMS': 0,
                     'dossieruser_set-INITIAL_FORMS': 0,
                     'dossieruser_set-MIN_NUM_FORMS': 0,
                     'dossieruser_set-MAX_NUM_FORMS': 1000})
        data.update(extra)
        return self.client.post(url, data)

    def get_chooser_html(self, **params):
        response = self.client.get(self.CHOOSER_URL,
                                   {'dossier': self.dossier.pk, **params})
        self.assertEqual(response.status_code, 200)
        return json.loads(response.content)['html']

    def checked_pks(self, html):
        return {int(pk) for pk in re.findall(
            r'<input type="checkbox" id="dossier-selection-(\d+)"[^>]*checked',
            html.replace('\n', ' '))}

    @staticmethod
    def readable(html):
        # The non-breaking space before the colon reads as a plain space.
        return re.sub(r'\s+', ' ', html.replace('&nbsp;', ' ')).strip()

    def totals_html(self, html):
        match = re.search(
            r'<ul class="dossier-selection-totals">(.*?)</ul>', html, re.S)
        self.assertIsNotNone(match)
        return self.readable(match.group(1))

    def test_totals_for_dynamic_and_manual_kinds(self):
        rows = self.refreshed().selection_totals()
        self.assertEqual(
            [(row['kind'], row['count'], row['mode']) for row in rows],
            [(KIND_EVENEMENTS, 1, 'dynamic'), (KIND_OEUVRES, 1, 'dynamic'),
             (KIND_SOURCES, 1, 'dynamic')])
        self.dossier.oeuvres.add(self.oeuvre, self.oeuvre_hors_criteres)
        rows = self.refreshed().selection_totals()
        self.assertEqual(rows[1]['count'], 2)
        self.assertEqual(rows[1]['mode'], 'manual')
        self.assertEqual(rows[0]['mode'], 'dynamic')

    def clear_criteria(self):
        Dossier.objects.filter(pk=self.dossier.pk).update(debut=None, fin=None)
        self.dossier.lieux.clear()

    def test_totals_default_mode_without_criteria(self):
        self.clear_criteria()
        text = self.totals_html(self.get_edit_html())
        self.assertIn('Événements : 0 (sélection par défaut, sans critère)',
                      text)
        self.assertIn('Œuvres : 2 (sélection par défaut, sans critère)', text)
        self.assertIn('Sources : 0 (sélection par défaut, sans critère)', text)
        self.assertNotIn('(sélection dynamique)', text)

    def test_totals_criterion_switches_applicable_kinds_only(self):
        self.clear_criteria()
        # Applies to événements only.
        Dossier.objects.filter(pk=self.dossier.pk).update(circonstance='gala')
        text = self.totals_html(self.get_edit_html())
        self.assertIn('Événements : 0 (sélection dynamique)', text)
        self.assertIn('Œuvres : 2 (sélection par défaut, sans critère)', text)
        self.assertIn('Sources : 0 (sélection par défaut, sans critère)', text)
        # Applies to every kind.
        self.dossier.lieux.add(self.lieu)
        text = self.totals_html(self.get_edit_html())
        self.assertEqual(text.count('(sélection dynamique)'), 3)

    def test_totals_manual_mode_wins_over_default(self):
        self.clear_criteria()
        self.dossier.oeuvres.add(self.oeuvre)
        rows = self.refreshed().selection_totals()
        self.assertEqual([row['mode'] for row in rows],
                         ['default', 'manual', 'default'])

    def test_totals_without_kind_or_pk(self):
        self.assertEqual(Dossier().selection_totals(), [])
        Dossier.objects.filter(pk=self.dossier.pk).update(types_de_donnees=[])
        self.assertEqual(self.refreshed().selection_totals(), [])
        self.assertNotIn('(sélection dynamique)', self.get_edit_html())

    def test_edit_page_shows_the_totals(self):
        self.dossier.oeuvres.add(self.oeuvre)
        html = self.get_edit_html()
        text = self.totals_html(html)
        self.assertIn('Événements : 1 (sélection dynamique)', text)
        self.assertIn('Œuvres : 1 (sélection manuelle)', text)
        self.assertIn('Sources : 1 (sélection dynamique)', text)
        # After the manual selections, the last panel of the form.
        self.assertLess(
            html.rindex('data-dossier-selection-count="sources"'),
            html.index('data-dossier-selection-totals'))

    def test_edit_page_opens_the_chooser_instead_of_editing_inline(self):
        self.dossier.oeuvres.add(self.oeuvre, self.oeuvre_hors_criteres)
        response = self.client.get(self.url('edit'))
        self.assertEqual(response.context['form'].formsets.keys()
                         - {'dossieruser_set'}, set())
        self.assertContains(response, f'data-chooser-url="{self.CHOOSER_URL}"')
        self.assertContains(response, '2 éléments sélectionnés.')

    def test_totals_panel_explains_which_selection_wins(self):
        html = self.get_edit_html()
        totals = html[html.index('data-dossier-selection-totals'):]
        sentences = [
            'Pour chaque type de données, une sélection manuelle non vide '
            'remplace la sélection dynamique.',
            'Le bouton « Convertir en dossier statique » du menu Actions '
            'copie la sélection dynamique actuelle dans les sélections '
            'manuelles.',
            'Le bouton « Reconvertir en dossier dynamique » du même menu '
            'vide toutes les sélections manuelles.',
            'On peut aussi cocher ou décocher des éléments un par un ; ces '
            'changements s’appliquent quand on clique sur « Enregistrer ».',
        ]
        # Own paragraph each, in one help block.
        self.assertEqual(totals.count('help-block'), 1)
        for sentence in sentences:
            self.assertIn(f'<p>{sentence}</p>', totals.replace('&nbsp;', ' '))
        positions = [totals.index(sentence) for sentence in sentences]
        self.assertEqual(positions, sorted(positions))

    def test_saving_the_dossier_keeps_the_selection(self):
        self.dossier.oeuvres.add(self.oeuvre)
        response = self.post_form(titre='Renommé')
        self.assertEqual(response.status_code, 302)
        dossier = self.refreshed()
        self.assertEqual(dossier.titre, 'Renommé')
        self.assertQuerySetEqual(dossier.oeuvres.all(), [self.oeuvre])

    def test_saving_applies_the_pending_changes(self):
        self.dossier.oeuvres.add(self.oeuvre)
        response = self.post_form(**{
            'selection_add_oeuvres': str(self.oeuvre_hors_criteres.pk),
            'selection_remove_oeuvres': str(self.oeuvre.pk),
            'selection_add_filtre_sources': str(self.source.pk),
        })
        self.assertEqual(response.status_code, 302)
        dossier = self.refreshed()
        self.assertQuerySetEqual(dossier.oeuvres.all(),
                                 [self.oeuvre_hors_criteres])
        self.assertQuerySetEqual(dossier.filtre_sources.all(), [self.source])
        # The manual selection of sources is a different field.
        self.assertFalse(dossier.sources.exists())

    def test_the_revision_holds_the_pending_changes(self):
        # The bulk changes run after the form's own save. The revision that
        # Wagtail's edit view takes next must still see them.
        self.dossier.oeuvres.add(self.oeuvre)
        self.post_form(**{
            'selection_add_oeuvres': str(self.oeuvre_hors_criteres.pk),
            'selection_remove_oeuvres': str(self.oeuvre.pk),
        })
        revision = self.refreshed().latest_revision
        self.assertEqual(
            [row['oeuvre'] for row in revision.content['dossieroeuvre_set']],
            [self.oeuvre_hors_criteres.pk])

    def test_the_revision_holds_the_editors(self):
        response = self.post_form(**{
            'dossieruser_set-TOTAL_FORMS': 1,
            'dossieruser_set-0-user': self.user.pk,
            'dossieruser_set-0-id': '',
            'dossieruser_set-0-ORDER': 1,
            'dossieruser_set-0-DELETE': '',
        })
        self.assertEqual(response.status_code, 302)
        revision = self.refreshed().latest_revision
        self.assertEqual(
            [row['user'] for row in revision.content['dossieruser_set']],
            [self.user.pk])

    def test_reverting_restores_the_selection(self):
        self.dossier.oeuvres.add(self.oeuvre)
        self.post_form(titre='Premier')
        premier = self.refreshed().latest_revision
        self.post_form(**{
            'titre': 'Second',
            'selection_add_oeuvres': str(self.oeuvre_hors_criteres.pk),
            'selection_remove_oeuvres': str(self.oeuvre.pk),
        })
        self.assertQuerySetEqual(self.refreshed().oeuvres.all(),
                                 [self.oeuvre_hors_criteres])
        response = self.post_form(reverse(
            'wagtailsnippets_dossiers_dossier:revisions_revert',
            args=(self.dossier.pk, premier.pk)))
        self.assertEqual(response.status_code, 302)
        dossier = self.refreshed()
        self.assertQuerySetEqual(dossier.oeuvres.all(), [self.oeuvre])
        self.assertIsNotNone(dossier.path.value)

    def test_saving_a_tree_selection(self):
        other = Lieu.objects.get(slug='paris')
        self.post_form(**{'selection_add_lieux': f'{other.pk}',
                          'selection_remove_lieux': f'{self.lieu.pk}'})
        self.assertQuerySetEqual(self.refreshed().lieux.all(), [other])

    def test_apply_selection_changes_on_the_model(self):
        dossier = self.refreshed()
        dossier.apply_selection_changes(
            KIND_OEUVRES, [self.oeuvre.pk, self.oeuvre_hors_criteres.pk], [])
        self.assertEqual(dossier.selection_rows(KIND_OEUVRES).count(), 2)
        # Adding again keeps one row each.
        dossier.apply_selection_changes(KIND_OEUVRES, [self.oeuvre.pk], [])
        self.assertEqual(dossier.selection_rows(KIND_OEUVRES).count(), 2)
        # A removal wins over an addition of the same pk; unknown pks are
        # ignored; removing what is absent changes nothing.
        dossier.apply_selection_changes(
            KIND_OEUVRES, [self.oeuvre.pk, 999999], [self.oeuvre.pk, 888888])
        self.assertQuerySetEqual(dossier.oeuvres.all(),
                                 [self.oeuvre_hors_criteres])
        # Other selections are untouched.
        self.assertFalse(dossier.sources.exists())

    def test_saving_pending_changes_is_idempotent(self):
        self.dossier.oeuvres.add(self.oeuvre)
        pks = f'{self.oeuvre.pk},{self.oeuvre_hors_criteres.pk},' \
              f'{self.oeuvre_hors_criteres.pk}'
        for _ in range(2):
            self.post_form(selection_add_oeuvres=pks,
                           selection_remove_sources='999999')
        self.assertEqual(self.dossier.dossieroeuvre_set.count(), 2)
        # Removing what is absent changes nothing.
        self.post_form(selection_remove_oeuvres=str(self.oeuvre.pk))
        self.post_form(selection_remove_oeuvres=str(self.oeuvre.pk))
        self.assertQuerySetEqual(self.refreshed().oeuvres.all(),
                                 [self.oeuvre_hors_criteres])

    def test_saving_ignores_unknown_pks_and_fields(self):
        response = self.post_form(**{
            'selection_add_oeuvres': f'999999,{self.oeuvre.pk}',
            'selection_add_photos': str(self.oeuvre.pk),
            'selection_add_dossieruser_set': '1',
        })
        self.assertEqual(response.status_code, 302)
        self.assertQuerySetEqual(self.refreshed().oeuvres.all(),
                                 [self.oeuvre])

    def test_saving_refuses_garbled_pks(self):
        for value in ('x', '1,,a', '1.5', '99999999999', '-1'):
            with self.subTest(value=value):
                response = self.post_form(selection_add_oeuvres=value)
                self.assertEqual(response.status_code, 200)
                self.assertFalse(self.refreshed().oeuvres.exists())
                # A form-level error naming the selection: the hidden input
                # shows none.
                self.assertEqual(
                    response.context['form'].non_field_errors(),
                    ['Les changements de la sélection « œuvres » n’ont pas '
                     'pu être lus. Refaites-les, puis enregistrez de '
                     'nouveau.'])
                # The bad value is not sent back, so a retry can succeed.
                self.assertNotRegex(
                    response.content.decode(),
                    r'name="selection_add_oeuvres"[^>]*value=')
                self.assertEqual(self.post_form(
                    selection_add_oeuvres=str(self.oeuvre.pk)).status_code,
                    302)
                self.dossier.oeuvres.clear()

    def test_pending_changes_survive_a_validation_error(self):
        self.dossier.oeuvres.add(self.oeuvre)
        response = self.post_form(
            titre='', selection_add_oeuvres=str(self.oeuvre_hors_criteres.pk),
            selection_remove_oeuvres=str(self.oeuvre.pk))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertRegex(
            html, r'<input type="hidden" name="selection_add_oeuvres" '
                  rf'value="{self.oeuvre_hors_criteres.pk}"')
        self.assertRegex(
            html, r'<input type="hidden" name="selection_remove_oeuvres" '
                  rf'value="{self.oeuvre.pk}"')
        # Nothing was saved.
        self.assertQuerySetEqual(self.refreshed().oeuvres.all(), [self.oeuvre])

    def test_edit_page_has_empty_pending_inputs_and_labels(self):
        html = self.get_edit_html()
        for field_name in SELECTION_FIELDS:
            for action in ('add', 'remove'):
                name = f'selection_{action}_{field_name}'
                # Once: with a second input of the same name, the browser
                # would send both and Django would keep the last, empty one.
                self.assertEqual(html.count(f'name="{name}"'), 1, name)
                self.assertRegex(
                    html, rf'name="{name}"[^>]*'
                          rf'data-dossier-selection-pending="{action}"'
                          rf'[^>]*data-field-name="{field_name}"')
        self.assertRegex(html, r'data-dossier-selection-count="oeuvres"\s+'
                               r'data-saved-count="0"')
        # The wordings are in the page once, not once per selection panel.
        self.assertEqual(html.count('id="dossier-selection-labels"'), 1)
        self.assertNotIn('data-labels', html)
        match = re.search(
            r'<script id="dossier-selection-labels" type="application/json">'
            r'(.*?)</script>', html, re.S)
        labels = json.loads(match.group(1))
        self.assertEqual(labels['added']['2'], '{n} ajouts')
        self.assertEqual(labels['unsaved']['2'],
                         '{parts} non enregistrés.')
        self.assertEqual(labels['count']['1'], '{n} élément sélectionné.')
        self.assertEqual(labels['limit'], 'Trop de changements non '
                         'enregistrés dans cette sélection. Enregistrez le '
                         'dossier avant de continuer.')

    def test_pending_inputs_of_the_rendered_page_are_saved(self):
        html = self.get_edit_html()
        form = html[html.index('id="w-editor-form"'):]
        form = form[:form.index('</form>')]
        # Every pending input must sit inside the form.
        self.assertEqual(
            len(re.findall(r'name="selection_(add|remove)_', form)),
            2 * len(SELECTION_FIELDS))
        inputs = re.findall(
            r'<input type="hidden" name="(selection_[^"]+)"', form)
        self.assertEqual(len(inputs), len(set(inputs)))
        # What the script does: fill the page's one input per name.
        values = {name: '' for name in inputs}
        values['selection_add_oeuvres'] = str(self.oeuvre.pk)
        self.assertEqual(self.post_form(**values).status_code, 302)
        self.assertQuerySetEqual(self.refreshed().oeuvres.all(), [self.oeuvre])

    def test_chooser_filter_and_ticks_follow_the_pending_changes(self):
        self.dossier.oeuvres.add(self.oeuvre)
        pending = {'pending_add': str(self.oeuvre_hors_criteres.pk),
                   'pending_remove': str(self.oeuvre.pk)}
        html = self.get_chooser_html(selection='in', **pending)
        self.assertNotIn('Carmen', html)
        self.assertIn('Ailleurs', html)
        self.assertEqual(self.checked_pks(html),
                         {self.oeuvre_hors_criteres.pk})
        # The search form carries the pending state to its own reloads.
        self.assertIn(f'name="pending_add" value="{self.oeuvre_hors_criteres.pk}"',
                      html)
        self.assertIn(f'name="pending_remove" value="{self.oeuvre.pk}"', html)

        html = self.get_chooser_html(selection='out', **pending)
        self.assertIn('Carmen', html)
        self.assertNotIn('Ailleurs', html)
        self.assertEqual(self.checked_pks(html), set())

        html = self.get_chooser_html(selection='all', **pending)
        self.assertIn('Carmen', html)
        self.assertIn('Ailleurs', html)
        self.assertEqual(self.checked_pks(html),
                         {self.oeuvre_hors_criteres.pk})
        # The saved state is told apart from the pending one.
        saved = re.findall(
            r'<input type="checkbox" id="dossier-selection-(\d+)"[^>]*data-saved',
            html.replace('\n', ' '))
        self.assertEqual(saved, [str(self.oeuvre.pk)])

    def test_chooser_ignores_garbled_pending_parameters(self):
        self.dossier.oeuvres.add(self.oeuvre)
        html = self.get_chooser_html(pending_add='a,1', pending_remove='x')
        self.assertEqual(self.checked_pks(html), {self.oeuvre.pk})

    def test_chooser_ticks_and_filters_on_the_selection(self):
        self.dossier.oeuvres.add(self.oeuvre)
        html = self.get_chooser_html()
        self.assertIn('Carmen', html)
        self.assertIn('Ailleurs', html)
        self.assertEqual(self.checked_pks(html), {self.oeuvre.pk})
        # Without a parameter, or with an empty one, « Tout » is the active one.
        for html_ in (html, self.get_chooser_html(selection='')):
            self.assertRegex(html_, r'name="selection" value="all"[^>]*\schecked')
            self.assertNotRegex(
                html_, r'name="selection" value="(in|out)"[^>]*\schecked')
        self.assertIn('Tout', html)
        self.assertNotIn('Tous', html)

        html = self.get_chooser_html(selection='in')
        self.assertIn('Carmen', html)
        self.assertNotIn('Ailleurs', html)
        self.assertEqual(self.checked_pks(html), {self.oeuvre.pk})
        self.assertRegex(html, r'name="selection" value="in"[^>]*\schecked')

        html = self.get_chooser_html(selection='out')
        self.assertNotIn('Carmen', html)
        self.assertIn('Ailleurs', html)
        self.assertEqual(self.checked_pks(html), set())

        html = self.get_chooser_html(selection='all')
        self.assertIn('Carmen', html)
        self.assertIn('Ailleurs', html)
        self.assertEqual(self.checked_pks(html), {self.oeuvre.pk})
        # The dossier is carried by the search form, hence by its reloads.
        self.assertIn(f'name="dossier" value="{self.dossier.pk}"', html)
        self.assertEqual(self.client.get(self.CHOOSER_URL).status_code, 404)

    def test_sources_filter_is_edited_in_the_chooser(self):
        filtre_url = reverse('dossier_selection_filtre_sources:choose')
        self.dossier.filtre_sources.add(self.source)
        self.dossier.sources.add(self.source)
        response = self.client.get(self.url('edit'))
        self.assertContains(response, f'data-chooser-url="{filtre_url}"')
        self.assertContains(response, '1 élément sélectionné.')

        response = self.client.get(filtre_url, {'dossier': self.dossier.pk})
        self.assertEqual(response.status_code, 200)

        other = Source.objects.exclude(pk=self.source.pk).get()
        self.post_form(selection_add_filtre_sources=str(other.pk))
        self.assertEqual(self.dossier.dossierfiltresource_set.filter(
            source=other).count(), 1)
        self.post_form(selection_remove_filtre_sources=str(other.pk))
        self.assertQuerySetEqual(self.refreshed().filtre_sources.all(),
                                 [self.source])
        # The manual selection of sources is a different field.
        self.assertQuerySetEqual(self.refreshed().sources.all(), [self.source])

    def test_every_selection_chooser_opens(self):
        for field_name in SELECTION_FIELDS:
            with self.subTest(field_name=field_name):
                response = self.client.get(
                    reverse(f'dossier_selection_{field_name}:choose'),
                    {'dossier': self.dossier.pk})
                self.assertEqual(response.status_code, 200)

    def test_panel_previews_the_first_five_names(self):
        html = self.get_edit_html()
        self.assertRegex(html, r'data-dossier-selection-preview="lieux"[^>]*>'
                               r'\s*<li>Rouen</li>\s*</ul>')
        # Nothing to list: the container stays, hidden, for the script.
        self.assertRegex(html, r'data-dossier-selection-preview="saisons" '
                               r'hidden>\s*</ul>')

        for i in range(6):
            self.dossier.genres.add(GenreDOeuvre.objects.create(
                nom=f'Genre {i}', slug=f'genre-{i}'))
        html = self.get_edit_html()
        self.assertRegex(html, r'data-dossier-selection-preview="genres">'
                               r'(\s*<li>Genre \d</li>){5}\s*<li>…</li>')
        self.assertEqual(html.count('Genre 5'), 0)

    def test_selection_chooser_is_scoped_to_the_owner(self):
        User = get_user_model()
        other = User.objects.create_user('autre', 'autre@b.com', 'pw',
                                         is_staff=True)
        other.user_permissions.add(
            Permission.objects.get(content_type__app_label='wagtailadmin',
                                   codename='access_admin'),
            Permission.objects.get(content_type__app_label='dossiers',
                                   codename='change_dossier'))
        self.client.force_login(other)
        self.assertEqual(self.client.get(
            self.CHOOSER_URL, {'dossier': self.dossier.pk}).status_code, 404)
        self.assertEqual(self.client.post(
            self.url('edit'), {'selection_add_oeuvres': self.oeuvre.pk}
        ).status_code, 404)
        self.assertFalse(self.refreshed().oeuvres.exists())
