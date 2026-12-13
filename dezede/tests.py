from io import BytesIO
from tempfile import TemporaryDirectory

from django.apps import apps
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import SimpleTestCase, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from PIL import Image
from wagtail.images.models import Image as WagtailImage
from wagtail.models import Collection
from wagtail.admin.icons import get_icons
from wagtail.admin.panels import MultiFieldPanel
from wagtail.admin.rich_text import DraftailRichTextArea
from wagtail.admin.rich_text.converters.contentstate import ContentstateConverter
from wagtail.snippets.models import get_snippet_models

from libretto.models import Etat, Individu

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

    def test_only_the_default_editor_has_it(self):
        self.assertIn('STRIKETHROUGH', self._inline_styles('default'))
        for name in ('transcription', 'edition'):
            with self.subTest(editor=name):
                self.assertNotIn('STRIKETHROUGH', self._inline_styles(name))

    def test_strikethrough_survives_the_contentstate_round_trip(self):
        converter = ContentstateConverter(editor_features('default'))
        state = converter.from_database_format('<p>Froh : <s>Gaston Dubois</s> Nansen</p>')
        self.assertIn('<s>Gaston Dubois</s>', converter.to_database_format(state))


class IndentFeatureTestCase(SimpleTestCase):
    LEVELS = range(1, 12)

    def _options(self, name):
        return DraftailRichTextArea(features=editor_features(name)).options

    def test_default_editor_has_the_block_types_and_controls(self):
        widget = DraftailRichTextArea(features=editor_features('default'))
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
        for name in ('transcription', 'edition'):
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
