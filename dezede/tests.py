import json
import shutil
import tempfile
from datetime import date, datetime
from email.utils import parsedate_to_datetime
from io import BytesIO
from tempfile import TemporaryDirectory
from urllib.parse import urlparse
from xml.etree import ElementTree

from django.apps import apps
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import SimpleTestCase, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from PIL import Image
from wagtail.admin.icons import get_icons
from wagtail.admin.panels import MultiFieldPanel
from wagtail.admin.rich_text import (
    DraftailRichTextArea, get_rich_text_editor_widget,
)
from wagtail.admin.rich_text.converters.contentstate import ContentstateConverter
from wagtail.images.models import Image as WagtailImage
from wagtail.models import Collection
from wagtail.snippets.models import get_snippet_models

from dossiers.models import Dossier
from libretto.models import (
    Auteur, ElementDeDistribution, ElementDeProgramme, Ensemble, Etat,
    Evenement, Individu, Lieu, NatureDeLieu, Oeuvre, Partie, Profession,
    Source, TypeDeSource,
)

from .constants import LINKABLE_MODELS
from .forms import LinkedObjectTypeSelect
from .models import Diapositive


class DiapositiveViewSetTestCase(TestCase):
    def setUp(self):
        # The uploaded images and their thumbnails must not land in the real
        # media folder.
        media = TemporaryDirectory()
        self.addCleanup(media.cleanup)
        media_settings = override_settings(MEDIA_ROOT=media.name)
        media_settings.enable()
        self.addCleanup(media_settings.disable)

        # The test database may have no root collection, which images need.
        if Collection.get_first_root_node() is None:
            Collection.add_root(name='Root')
        self.client.force_login(get_user_model().objects.create_superuser(
            'super', 's@x.fr', 'pw'))
        self.etat = Etat.objects.create(nom='test public', public=True)
        self.individu = Individu.objects.create(nom='Individu lié', etat=self.etat)

    def _image(self, width=40, height=30):
        content = BytesIO()
        Image.new('RGB', (width, height)).save(content, 'PNG')
        return WagtailImage.objects.create(
            title='diapositive', width=width, height=height,
            file=SimpleUploadedFile(
                'diapositive.png', content.getvalue(), 'image/png'))

    def _diapositive(self, **kwargs):
        kwargs = {'title': 'Titre test', **kwargs}
        return Diapositive.objects.create(
            content_type=ContentType.objects.get_for_model(Individu),
            related_object_id=self.individu.pk,
            image=self._image(), etat=self.etat, **kwargs)

    def testTheImageWidthIsFullByDefault(self):
        self.assertEqual(self._diapositive().image_width, 'full')

    def testAFullSlideFillsTheWholeSliderWidth(self):
        diapositive = self._diapositive()
        self.assertEqual(
            [diapositive.rendition_lg().filter_spec,
             diapositive.rendition_md().filter_spec,
             diapositive.rendition_sm().filter_spec],
            ['fill-1140x450-c100', 'fill-940x450-c100', 'fill-720x450-c100'])

    def testAHalfSlideFillsHalfOfTheSliderWidth(self):
        diapositive = self._diapositive(image_width='half')
        self.assertEqual(
            [diapositive.rendition_lg().filter_spec,
             diapositive.rendition_md().filter_spec,
             diapositive.rendition_sm().filter_spec],
            ['fill-570x450-c100', 'fill-470x450-c100', 'fill-360x450-c100'])

    def testTheRenditionHasTheRequestedSize(self):
        diapositive = self._diapositive(image_width='half')
        diapositive.image = self._image(1200, 900)
        rendition = diapositive.rendition_lg()
        self.assertEqual((rendition.width, rendition.height), (570, 450))

    def testTheHomePageShowsTheThreeRenditions(self):
        diapositive = self._diapositive()
        response = self.client.get(reverse('home'))
        self.assertEqual(response.status_code, 200)
        for rendition in (diapositive.rendition_lg(), diapositive.rendition_md(),
                          diapositive.rendition_sm()):
            self.assertContains(response, f'<img src="{rendition.url}" />')

    def testTheHomePageLoadsTheRenditionsOnce(self):
        # Render once so that the renditions exist, then count.
        for number in range(3):
            self._diapositive(title=f'Titre {number}')
        self.client.get(reverse('home'))
        with CaptureQueriesContext(connection) as queries:
            self.client.get(reverse('home'))
        rendition_queries = [
            query for query in queries.captured_queries
            if 'FROM "wagtailimages_rendition"' in query['sql']]
        self.assertEqual(len(rendition_queries), 1)

    def testTheContentIsGroupedInSections(self):
        content = Diapositive.edit_handler.children[0]
        sections = [str(panel.heading) for panel in content.children
                    if isinstance(panel, MultiFieldPanel)]
        self.assertEqual(sections, ['Objet lié', 'Texte', 'Arrière-plan'])

    def testNoFieldIsLeftOutOfTheForm(self):
        response = self.client.get(
            reverse('wagtailsnippets_dezede_diapositive:add'))
        # The owner is shown, but read-only, so it is not a form field. The
        # id of the linked object is set from the chooser of its type.
        champs = {field.name for field in Diapositive._meta.concrete_fields
                  if field.editable and not field.primary_key
                  } - {'owner', 'related_object_id'}
        self.assertLessEqual(champs, set(response.context['form'].fields))

    def testTheLabelsAreCapitalisedLikeTheOtherFields(self):
        response = self.client.get(
            reverse('wagtailsnippets_dezede_diapositive:add'))
        fields = response.context['form'].fields
        self.assertEqual(fields['content_type'].label, 'Type d’objet lié')
        self.assertEqual(fields['objet_oeuvre'].label, 'Œuvre')

    def testTheAddPageOpens(self):
        response = self.client.get(
            reverse('wagtailsnippets_dezede_diapositive:add'))
        self.assertEqual(response.status_code, 200)

    def _data(self):
        return {
            'content_type': ContentType.objects.get_for_model(Individu).pk,
            'objet_individu': self.individu.pk,
            'title': 'Titre test',
            'text_align': 'text-left',
            'image': self._image().pk,
            'image_width': 'full',
            'image_align': 'text-right',
            'opacity': '0.6',
            'position': 0,
            'etat': self.etat.pk,
        }

    def testAddingASlide(self):
        response = self.client.post(
            reverse('wagtailsnippets_dezede_diapositive:add'), self._data())
        if response.status_code != 302:
            self.fail(response.context['form'].errors.as_text())
        diapositive = Diapositive.objects.get()
        self.assertEqual(diapositive.content_object, self.individu)
        self.assertEqual(diapositive.image_width, 'full')

    def testTheListShowsTheSlide(self):
        self._diapositive()
        response = self.client.get(
            reverse('wagtailsnippets_dezede_diapositive:list'))
        self.assertContains(response, 'Titre test')
        self.assertContains(response, str(self.individu))

    def testTheListShowsTheEtatColumn(self):
        self._diapositive()
        response = self.client.get(
            reverse('wagtailsnippets_dezede_diapositive:list'))
        self.assertContains(response, '?ordering=etat')

    def testTheEditPageOpens(self):
        diapositive = self._diapositive()
        response = self.client.get(reverse(
            'wagtailsnippets_dezede_diapositive:edit', args=(diapositive.pk,)))
        self.assertEqual(response.status_code, 200)

    def testAddingASlideWithoutItsObjectFails(self):
        data = self._data()
        del data['objet_individu']
        response = self.client.post(
            reverse('wagtailsnippets_dezede_diapositive:add'), data)
        self.assertEqual(response.status_code, 200)
        self.assertIn('objet_individu', response.context['form'].errors)
        self.assertFalse(Diapositive.objects.exists())

    def testEditingShowsTheLinkedObject(self):
        diapositive = self._diapositive()
        response = self.client.get(reverse(
            'wagtailsnippets_dezede_diapositive:edit', args=(diapositive.pk,)))
        form = response.context['form']
        self.assertEqual(form.initial['objet_individu'], self.individu.pk)

    def testTheLinkableTypesAreTheSnippetsWithALink(self):
        # Every snippet has a chooser. The other types that can be linked,
        # such as users, are left out on purpose.
        linkable = {apps.get_model(label) for label in LINKABLE_MODELS.values()}
        snippets_with_a_link = {
            model for model in get_snippet_models() if hasattr(model, 'link')}
        self.assertEqual(snippets_with_a_link, linkable)

    def testTheListDoesNotQueryEachLinkedObject(self):
        for number in range(3):
            individu = Individu.objects.create(
                nom=f'Individu {number}', etat=self.etat)
            Diapositive.objects.create(
                content_type=ContentType.objects.get_for_model(Individu),
                related_object_id=individu.pk, title=f'Titre {number}',
                image=self._image(), etat=self.etat)
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(
                reverse('wagtailsnippets_dezede_diapositive:list'))
        self.assertEqual(response.status_code, 200)
        individu_queries = [
            query for query in queries.captured_queries
            if 'FROM "libretto_individu"' in query['sql']]
        self.assertLessEqual(len(individu_queries), 1)

    def _revisions_with_a_deleted_image(self):
        image_a = self._image()
        diapositive = self._diapositive()
        diapositive.image = image_a
        diapositive.save()
        first = diapositive.save_revision(clean=False)
        diapositive.image = self._image()
        diapositive.save()
        diapositive.save_revision(clean=False)
        image_a.delete()
        return diapositive, first

    def _url(self, name, *args):
        return reverse(
            f'wagtailsnippets_dezede_diapositive:{name}', args=args)

    def testAVersionWithADeletedImageCanBeRevertedAndCompared(self):
        diapositive, first = self._revisions_with_a_deleted_image()
        for url in (
                self._url('revisions_revert', diapositive.pk, first.pk),
                self._url(
                    'revisions_compare', diapositive.pk, first.pk, 'latest')):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def testAVersionWithADeletedImageCannotBeRestored(self):
        diapositive, first = self._revisions_with_a_deleted_image()
        image_b = diapositive.image
        url = self._url('revisions_revert', diapositive.pk, first.pk)
        response = self.client.get(url)
        self.assertContains(response, 'objets supprimés depuis (image ')
        self.assertContains(response, 'pas la restaurer')
        self.assertNotContains(response, 'action-save')

        response = self.client.post(url, self._data())
        self.assertEqual(response.status_code, 403)
        diapositive.refresh_from_db()
        self.assertEqual(diapositive.image, image_b)

    def testAVersionWhoseLinksExistCanBeRestored(self):
        diapositive = self._diapositive()
        first = diapositive.save_revision(clean=False)
        diapositive.title = 'Autre titre'
        diapositive.save()
        diapositive.save_revision(clean=False)
        url = self._url('revisions_revert', diapositive.pk, first.pk)
        response = self.client.get(url)
        self.assertNotContains(response, 'pas la restaurer')
        self.assertContains(response, 'action-save')

        data = {**self._data(), 'image': diapositive.image.pk}
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302)
        diapositive.refresh_from_db()
        self.assertEqual(diapositive.title, 'Titre test')


class LinkedObjectTypeSelectTestCase(SimpleTestCase):
    def testItsScriptCannotBeClosedByItsData(self):
        widget = LinkedObjectTypeSelect()
        widget.chooser_fields = {'1': '</script><b>'}
        html = widget.render(
            'content_type', '', attrs={'id': 'id_content_type'})
        self.assertNotIn('</script><b>', html)
        self.assertIn('\\u003C/script\\u003E', html)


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


class StrikethroughFeatureTestCase(SimpleTestCase):
    def _inline_styles(self, name):
        widget = DraftailRichTextArea(features=editor_features(name))
        return [style['type'] for style in widget.options.get('inlineStyles', [])]

    def test_editors_that_have_it(self):
        for name in ('default', 'transcription', 'notes', 'examens'):
            with self.subTest(editor=name):
                self.assertIn('STRIKETHROUGH', self._inline_styles(name))
        for name in ('edition', 'presentation'):
            with self.subTest(editor=name):
                self.assertNotIn('STRIKETHROUGH', self._inline_styles(name))

    def test_strikethrough_survives_the_contentstate_round_trip(self):
        converter = ContentstateConverter(editor_features('default'))
        state = converter.from_database_format('<p>Froh : <s>Gaston Dubois</s> Nansen</p>')
        self.assertIn('<s>Gaston Dubois</s>', converter.to_database_format(state))


class BoldItalicFeatureTestCase(SimpleTestCase):
    # feature: (input, expected output)
    CASES = {
        'bold': ('<strong>one</strong> <b>two</b>', '<strong>one</strong> <strong>two</strong>'),
        'italic': ('<em>three</em> <i>four</i>', '<em>three</em> <em>four</em>'),
    }

    def _content(self, features):
        cases = [case for feature, case in self.CASES.items() if feature in features]
        return (' '.join(html for html, _ in cases), ' '.join(expected for _, expected in cases))

    def test_every_editor_saves_strong_and_em(self):
        for name, editor in settings.WAGTAILADMIN_RICH_TEXT_EDITORS.items():
            features = editor['OPTIONS']['features']
            html, expected = self._content(features)
            if not html:
                continue
            with self.subTest(editor=name):
                source = f'<p>{html}</p>'
                if 'table' in features:
                    cell_html, cell_expected = self._content(editor['OPTIONS']['table_cell_features'])
                    source += f'<table><tbody><tr><td>{cell_html}</td></tr></tbody></table>'
                widget = get_rich_text_editor_widget(name)
                value = widget.format_value(source)
                output = widget.value_from_datadict({'f': value}, {}, 'f')
                self.assertIn(f'>{expected}</p>', output)
                if 'table' in features:
                    self.assertIn(f'<td>{cell_expected}</td>', output)


class IndentFeatureTestCase(SimpleTestCase):
    LEVELS = range(1, 12)

    def _options(self, name):
        return DraftailRichTextArea(features=editor_features(name)).options

    def test_indent_editors_have_the_block_types_and_controls(self):
        for name in ('default', 'transcription', 'examens'):
            with self.subTest(editor=name):
                widget = DraftailRichTextArea(features=editor_features(name))
                block_types = [block['type'] for block in widget.options['blockTypes']]
                controls = [control['type'] for control in widget.options['controls']]
                for level in self.LEVELS:
                    self.assertIn(f'indent-{level}', block_types)
                self.assertNotIn('indent-12', block_types)
                self.assertIn('indent-increase', controls)
                self.assertIn('indent-decrease', controls)
                self.assertIn('dezede/draftail_indent.', str(widget.media))

    def test_level_block_types_get_no_toolbar_button(self):
        for block in self._options('default')['blockTypes']:
            if block['type'].startswith('indent-'):
                self.assertNotIn('icon', block)
                self.assertNotIn('label', block)

    def test_other_editors_have_none_of_it(self):
        for name in ('edition', 'notes', 'presentation'):
            with self.subTest(editor=name):
                widget = DraftailRichTextArea(features=editor_features(name))
                block_types = [block['type'] for block in widget.options.get('blockTypes', [])]
                controls = [control['type'] for control in widget.options.get('controls', [])]
                self.assertFalse([t for t in block_types if t.startswith('indent-')])
                self.assertNotIn('indent-increase', controls)
                self.assertNotIn('indent-decrease', controls)
                self.assertNotIn('draftail_indent', str(widget.media))

    def test_indent_survives_the_contentstate_round_trip(self):
        converter = ContentstateConverter(editor_features('default'))
        state = converter.from_database_format('<p class="indent-3">x</p>')
        self.assertIn('indent-3', state)
        # Wagtail adds a random data-block-key to each paragraph.
        self.assertIn('class="indent-3"', converter.to_database_format(state))

    def test_every_level_round_trips(self):
        converter = ContentstateConverter(editor_features('default'))
        for level in self.LEVELS:
            with self.subTest(level=level):
                state = converter.from_database_format(f'<p class="indent-{level}">x</p>')
                self.assertIn(f'class="indent-{level}"', converter.to_database_format(state))

    def test_unknown_level_becomes_a_plain_paragraph(self):
        converter = ContentstateConverter(editor_features('default'))
        state = converter.from_database_format('<p class="indent-12">x</p>')
        html = converter.to_database_format(state)
        self.assertNotIn('indent-12', html)
        self.assertNotIn('class=', html)
        self.assertIn('>x</p>', html)

    def test_both_icons_are_registered(self):
        icons = get_icons()
        self.assertIn('id="icon-indent"', icons)
        self.assertIn('id="icon-outdent"', icons)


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
        # The test database may have no root collection, which images need.
        if Collection.get_first_root_node() is None:
            Collection.add_root(name='Root')
        cls.dossier = Dossier.objects.create(
            titre='Un dossier', slug='un-dossier', etat=cls.public,
            date_publication=date(2000, 1, 2),
            presentation=(
                '<p>Présentation avec <a href="/ailleurs">un lien</a>'
                '<script>alert(1)</script>.</p>'))
        cls.individu = Individu.objects.create(nom='Dupont', etat=cls.public)

    def setUp(self):
        cache.clear()

    def diapositive(self, objet, titre, **champs):
        contenu = BytesIO()
        Image.new('RGB', (1200, 600), 'red').save(contenu, 'PNG')
        image = WagtailImage.objects.create(
            title=titre, width=1200, height=600,
            file=ContentFile(contenu.getvalue(), name='diapositive.png'))
        champs.setdefault('etat', self.public)
        return Diapositive.objects.create(
            content_object=objet, title=titre, image=image, **champs)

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
        publie = Dossier.objects.create(
            titre='Publié', slug='publie', etat=self.public,
            presentation='x')
        masque = Dossier.objects.create(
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
        dossier = Dossier.objects.create(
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
