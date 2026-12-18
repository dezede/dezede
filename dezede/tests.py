from django.conf import settings
from django.test import SimpleTestCase
from wagtail.admin.icons import get_icons
from wagtail.admin.rich_text import DraftailRichTextArea
from wagtail.admin.rich_text.converters.contentstate import ContentstateConverter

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
