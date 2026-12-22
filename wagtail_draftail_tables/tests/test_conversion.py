import json
import re

from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import translation
from wagtail.admin.rich_text import DraftailRichTextArea, get_rich_text_editor_widget

from wagtail_draftail_tables.conversion import find_top_level_tables
from wagtail_draftail_tables.tests.editors import WAGTAILADMIN_RICH_TEXT_EDITORS

with_test_editors = override_settings(
    WAGTAILADMIN_RICH_TEXT_EDITORS=WAGTAILADMIN_RICH_TEXT_EDITORS,
)


def to_editor(widget, html):
    return json.loads(widget.format_value(html))


def to_database(widget, contentstate):
    html = widget.value_from_datadict({'f': json.dumps(contentstate)}, {}, 'f')
    # A host project may save <strong> and <em> instead of Wagtail's <b> and <i>.
    return re.sub(r'<(/?)(strong|em)>', lambda m: f'<{m[1]}{"b" if m[2] == "strong" else "i"}>', html)


def round_trip(widget, html):
    return to_database(widget, to_editor(widget, html))


def table_entities(contentstate):
    return [e for e in contentstate['entityMap'].values() if e['type'] == 'TABLE']


def cell_text(cell):
    return '\n'.join(block['text'] for block in cell['blocks'])


def normalize_keys(html):
    html = re.sub(r'data-block-key="[^"]*"', 'data-block-key="K"', html)
    return re.sub(r'"key": "[^"]*"', '"key": "K"', html)


# Draft.js needs a paragraph after a last atomic block, and Wagtail adds an
# empty one, as it does after an image. A closing paragraph keeps the tests
# about the table itself.
END = '<p data-block-key="zzzzz">end</p>'


@with_test_editors
class WidgetTestCase(SimpleTestCase):
    def setUp(self):
        self.widget = get_rich_text_editor_widget('default')

    def assertRoundTrip(self, html, expected=None):
        self.assertEqual(
            round_trip(self.widget, html + END),
            (html if expected is None else expected) + END,
        )


class FindTablesTests(SimpleTestCase):
    def test_top_level_only(self):
        source = 'a<table><tr><td><table></table></td></tr></table>b<TABLE></TABLE>c'
        spans = find_top_level_tables(source)
        self.assertEqual(
            [source[s:e] for s, e in spans],
            ['<table><tr><td><table></table></td></tr></table>', '<TABLE></TABLE>'],
        )

    def test_no_table(self):
        self.assertEqual(find_top_level_tables('<p>x</p><tablet>'), [])

    def test_stray_end_tag(self):
        self.assertEqual(find_top_level_tables('</table><p>x</p>'), [])


class HeaderTests(WidgetTestCase):
    def test_none(self):
        html = (
            '<p data-block-key="aaaaa">x</p>'
            '<table><tbody><tr><td>A</td><td>B</td></tr><tr><td>1</td><td>2</td></tr></tbody></table>'
            '<p data-block-key="bbbbb">y</p>'
        )
        self.assertEqual(table_entities(to_editor(self.widget, html))[0]['data']['header'], 'none')
        self.assertRoundTrip(html)

    def test_row(self):
        html = (
            '<table><thead><tr><th scope="col">A</th><th scope="col">B</th></tr></thead>'
            '<tbody><tr><td>1</td><td>2</td></tr></tbody></table>'
        )
        self.assertEqual(table_entities(to_editor(self.widget, html))[0]['data']['header'], 'row')
        self.assertEqual(
            normalize_keys(round_trip(self.widget, html + END)),
            '<p data-block-key="K"></p>' + html + normalize_keys(END),
        )

    def test_column(self):
        html = (
            '<p data-block-key="aaaaa">x</p>'
            '<table><tbody><tr><th scope="row">A</th><td>B</td></tr>'
            '<tr><th scope="row">1</th><td>2</td></tr></tbody></table>'
        )
        self.assertEqual(table_entities(to_editor(self.widget, html))[0]['data']['header'], 'column')
        self.assertRoundTrip(html)

    def test_both(self):
        html = (
            '<p data-block-key="aaaaa">x</p>'
            '<table><thead><tr><th scope="col">A</th><th scope="col">B</th></tr></thead>'
            '<tbody><tr><th scope="row">1</th><td>2</td></tr></tbody></table>'
        )
        self.assertEqual(table_entities(to_editor(self.widget, html))[0]['data']['header'], 'both')
        self.assertRoundTrip(html)

    def test_header_row_without_thead(self):
        html = (
            '<p data-block-key="aaaaa">x</p>'
            '<table><tr><th>A</th><th>B</th></tr><tr><td>1</td><td>2</td></tr></table>'
        )
        self.assertRoundTrip(html, (
            '<p data-block-key="aaaaa">x</p>'
            '<table><thead><tr><th scope="col">A</th><th scope="col">B</th></tr></thead>'
            '<tbody><tr><td>1</td><td>2</td></tr></tbody></table>'
        ))

    def test_only_header_row(self):
        html = '<p data-block-key="aaaaa">x</p><table><thead><tr><th>A</th></tr></thead></table>'
        self.assertRoundTrip(
            html,
            '<p data-block-key="aaaaa">x</p><table><thead><tr><th scope="col">A</th></tr></thead></table>',
        )

    def test_scope_is_written_by_the_package(self):
        html = (
            '<p data-block-key="aaaaa">x</p>'
            '<table><thead><tr><th scope="row">A</th><th>B</th></tr></thead>'
            '<tbody><tr><th scope="col">1</th><td>2</td></tr></tbody></table>'
        )
        self.assertRoundTrip(html, (
            '<p data-block-key="aaaaa">x</p>'
            '<table><thead><tr><th scope="col">A</th><th scope="col">B</th></tr></thead>'
            '<tbody><tr><th scope="row">1</th><td>2</td></tr></tbody></table>'
        ))

    def test_header_choice_changed_in_the_editor(self):
        html = '<p data-block-key="aaaaa">x</p><table><tbody><tr><td>A</td><td>B</td></tr><tr><td>1</td><td>2</td></tr></tbody></table>'
        contentstate = to_editor(self.widget, html)
        for header, expected in [
            ('row', '<table><thead><tr><th scope="col">A</th><th scope="col">B</th></tr></thead>'
                    '<tbody><tr><td>1</td><td>2</td></tr></tbody></table>'),
            ('column', '<table><tbody><tr><th scope="row">A</th><td>B</td></tr>'
                       '<tr><th scope="row">1</th><td>2</td></tr></tbody></table>'),
            ('both', '<table><thead><tr><th scope="col">A</th><th scope="col">B</th></tr></thead>'
                     '<tbody><tr><th scope="row">1</th><td>2</td></tr></tbody></table>'),
            ('none', '<table><tbody><tr><td>A</td><td>B</td></tr><tr><td>1</td><td>2</td></tr></tbody></table>'),
        ]:
            table_entities(contentstate)[0]['data']['header'] = header
            self.assertEqual(
                normalize_keys(to_database(self.widget, contentstate)),
                '<p data-block-key="K">x</p>' + expected + '<p data-block-key="K"></p>',
            )


class CellTests(WidgetTestCase):
    def test_entity_shape(self):
        html = '<p data-block-key="aaaaa">x</p><table><tbody><tr><td>A</td><td>B</td></tr></tbody></table>'
        contentstate = to_editor(self.widget, html)
        atomic = [b for b in contentstate['blocks'] if b['type'] == 'atomic']
        self.assertEqual(len(atomic), 1)
        (entity,) = table_entities(contentstate)
        self.assertEqual(entity['mutability'], 'IMMUTABLE')
        rows = entity['data']['rows']
        self.assertEqual([[cell_text(c) for c in row] for row in rows], [['A', 'B']])
        self.assertIn('blocks', rows[0][0])
        self.assertIn('entityMap', rows[0][0])

    def test_inline_formatting_and_links_survive(self):
        html = (
            '<p data-block-key="aaaaa">x</p>'
            '<table><tbody><tr>'
            '<td><b>bold</b> and <i>italic</i> x<sup>2</sup></td>'
            '<td>see <a href="https://example.com/a?b=1&amp;c=2">the <i>link</i></a>.</td>'
            '</tr></tbody></table>'
        )
        self.assertRoundTrip(html)

    def test_entities_and_nbsp(self):
        html = (
            '<p data-block-key="aaaaa">x</p>'
            '<table><tbody><tr><td>a\u00a0&amp; b &lt;c&gt;</td><td>l1<br/>l2</td></tr></tbody></table>'
        )
        self.assertRoundTrip(html)

    def test_empty_cells(self):
        html = '<p data-block-key="aaaaa">x</p><table><tbody><tr><td></td><td>A</td></tr></tbody></table>'
        self.assertRoundTrip(html)

    def test_single_wrapping_paragraph_is_removed(self):
        html = '<p data-block-key="aaaaa">x</p><table><tbody><tr><td><p>A</p></td><td><p><b>B</b></p></td></tr></tbody></table>'
        self.assertRoundTrip(html, (
            '<p data-block-key="aaaaa">x</p><table><tbody><tr><td>A</td><td><b>B</b></td></tr></tbody></table>'
        ))

    def test_several_paragraphs_become_line_breaks(self):
        html = '<p data-block-key="aaaaa">x</p><table><tbody><tr><td><p>A</p><p><i>B</i></p></td></tr></tbody></table>'
        self.assertRoundTrip(html, (
            '<p data-block-key="aaaaa">x</p><table><tbody><tr><td>A<br/><i>B</i></td></tr></tbody></table>'
        ))

    def test_trailing_empty_paragraph_is_dropped(self):
        html = '<p data-block-key="aaaaa">x</p><table><tbody><tr><td><p>A</p><p></p></td></tr></tbody></table>'
        self.assertRoundTrip(html, (
            '<p data-block-key="aaaaa">x</p><table><tbody><tr><td>A</td></tr></tbody></table>'
        ))

    def test_list_in_cell_loses_its_structure(self):
        html = '<p data-block-key="aaaaa">x</p><table><tbody><tr><td><ul><li>A</li><li>B</li></ul></td></tr></tbody></table>'
        output = round_trip(self.widget, html)
        self.assertNotIn('<li>', output)
        self.assertIn('A', output)
        self.assertIn('B', output)

    def test_other_attributes_and_caption_are_dropped(self):
        html = (
            '<p data-block-key="aaaaa">x</p>'
            '<table class="big" border="1"><caption>Cap</caption>'
            '<tbody><tr><td class="c" colspan="2" style="color:red">A</td></tr></tbody></table>'
        )
        self.assertRoundTrip(html, (
            '<p data-block-key="aaaaa">x</p><table><tbody><tr><td>A</td></tr></tbody></table>'
        ))

    def test_ragged_rows_are_padded(self):
        html = '<p data-block-key="aaaaa">x</p><table><tbody><tr><td>A</td><td>B</td></tr><tr><td>1</td></tr></tbody></table>'
        self.assertRoundTrip(html, (
            '<p data-block-key="aaaaa">x</p><table><tbody><tr><td>A</td><td>B</td></tr><tr><td>1</td><td></td></tr></tbody></table>'
        ))

    def test_tfoot_rows_become_body_rows(self):
        html = (
            '<p data-block-key="aaaaa">x</p>'
            '<table><tbody><tr><td>A</td></tr></tbody><tfoot><tr><td>F</td></tr></tfoot></table>'
        )
        self.assertRoundTrip(html, (
            '<p data-block-key="aaaaa">x</p><table><tbody><tr><td>A</td></tr><tr><td>F</td></tr></tbody></table>'
        ))


@with_test_editors
class InternalLinkTests(TestCase):
    def test_internal_link_survives(self):
        # Page 1 is the root page that Wagtail's migrations create.
        widget = get_rich_text_editor_widget('default')
        html = (
            '<p data-block-key="aaaaa">x</p>'
            '<table><tbody><tr><td><a linktype="page" id="1">here</a></td></tr></tbody></table>'
            + END
        )
        self.assertEqual(round_trip(widget, html), html)


class SurroundingContentTests(WidgetTestCase):
    def test_content_around_the_table_is_unchanged(self):
        before = (
            '<h2 data-block-key="a1">Title</h2>'
            '<p data-block-key="a2">Some <b>bold</b> and <a href="https://example.com/">a link</a>.</p>'
            '<ul><li data-block-key="a3">one</li><li data-block-key="a4">two</li></ul>'
        )
        after = '<p data-block-key="b1">End</p><ol><li data-block-key="b2">first</li></ol>'
        table = '<table><tbody><tr><td>A</td></tr></tbody></table>'
        self.assertRoundTrip(before + table + after)
        self.assertEqual(
            round_trip(self.widget, before + after), before + after,
        )

    def test_two_tables(self):
        table_1 = '<table><tbody><tr><td>A</td></tr></tbody></table>'
        table_2 = (
            '<table><thead><tr><th scope="col">B</th></tr></thead>'
            '<tbody><tr><td>C</td></tr></tbody></table>'
        )
        html = f'<p data-block-key="a1">x</p>{table_1}<p data-block-key="a2">y</p>{table_2}<p data-block-key="a3">z</p>'
        self.assertEqual(len(table_entities(to_editor(self.widget, html))), 2)
        self.assertRoundTrip(html)

    def test_table_at_the_start_gets_a_spacer_paragraph(self):
        # Wagtail does the same for an image at the start.
        html = '<table><tbody><tr><td>A</td></tr></tbody></table>'
        self.assertEqual(
            normalize_keys(round_trip(self.widget, html + END)),
            '<p data-block-key="K"></p>' + html + normalize_keys(END),
        )

    def test_table_at_the_end_gets_an_empty_paragraph(self):
        html = '<p data-block-key="aaaaa">x</p><table><tbody><tr><td>A</td></tr></tbody></table>'
        self.assertEqual(
            normalize_keys(round_trip(self.widget, html)),
            normalize_keys(html) + '<p data-block-key="K"></p>',
        )

    def test_empty_value(self):
        self.assertEqual(
            normalize_keys(round_trip(self.widget, '')),
            normalize_keys(round_trip(DraftailRichTextArea(features=self.widget.features), '')),
        )


@with_test_editors
class WithoutTablesTests(SimpleTestCase):
    HTML = (
        '<h2 data-block-key="a1">Title</h2>'
        '<p data-block-key="a2">Some <b>bold</b>, <i>italic</i> and <a href="https://example.com/">a link</a>.</p>'
        '<ul><li data-block-key="a3">one</li><li data-block-key="a4">two<br/>three</li></ul>'
        '<p data-block-key="a5">a\u00a0&amp; b</p>'
    )

    def test_same_as_the_stock_widget(self):
        widget = get_rich_text_editor_widget('default')
        stock = DraftailRichTextArea(features=widget.features)
        self.assertEqual(
            normalize_keys(widget.format_value(self.HTML)),
            normalize_keys(stock.format_value(self.HTML)),
        )
        self.assertEqual(round_trip(widget, self.HTML), self.HTML)
        self.assertEqual(round_trip(widget, self.HTML), round_trip(stock, self.HTML))

    def test_feature_off_leaves_tables_to_the_stock_behavior(self):
        widget = get_rich_text_editor_widget('no_table')
        stock = DraftailRichTextArea(features=widget.features)
        html = self.HTML + '<table><tbody><tr><td>A</td><td>B</td></tr></tbody></table>'
        self.assertEqual(
            normalize_keys(widget.format_value(html)), normalize_keys(stock.format_value(html)),
        )
        self.assertEqual(
            normalize_keys(round_trip(widget, html)), normalize_keys(round_trip(stock, html)),
        )
        self.assertIsNone(widget.cell_widget)


@with_test_editors
class OptionsTests(SimpleTestCase):
    def table_entity_type(self, widget):
        (entity_type,) = [e for e in widget.options['entityTypes'] if e['type'] == 'TABLE']
        return entity_type

    def test_cell_options_only_have_cell_features(self):
        widget = get_rich_text_editor_widget('default')
        cell_options = self.table_entity_type(widget)['cellOptions']
        self.assertEqual(
            sorted(s['type'] for s in cell_options['inlineStyles']),
            ['BOLD', 'ITALIC', 'SUPERSCRIPT'],
        )
        self.assertEqual([e['type'] for e in cell_options['entityTypes']], ['LINK'])
        self.assertNotIn('blockTypes', cell_options)
        # The field keeps its own options.
        self.assertTrue(widget.options['blockTypes'])

    @translation.override('en')
    def test_labels_are_serializable(self):
        from django.core.serializers.json import DjangoJSONEncoder
        widget = get_rich_text_editor_widget('default')
        labels = json.loads(json.dumps(self.table_entity_type(widget)['labels'], cls=DjangoJSONEncoder))
        self.assertEqual(labels['save'], 'Confirm')

    def test_default_cell_features(self):
        options = {
            'features': ['h2', 'bold', 'link', 'ul', 'table'],
        }
        with override_settings(WAGTAILADMIN_RICH_TEXT_EDITORS={'default': {
            'WIDGET': 'wagtail_draftail_tables.widgets.TableDraftailRichTextArea',
            'OPTIONS': options,
        }}):
            widget = get_rich_text_editor_widget('default')
        self.assertEqual(widget.cell_widget.features, ['bold', 'link'])

    def test_default_cell_features_are_those_of_wagtail(self):
        options = {'features': ['bold', 'highlight', 'hashtag', 'table']}
        with override_settings(WAGTAILADMIN_RICH_TEXT_EDITORS={'default': {
            'WIDGET': 'wagtail_draftail_tables.widgets.TableDraftailRichTextArea',
            'OPTIONS': options,
        }}):
            widget = get_rich_text_editor_widget('default')
        self.assertEqual(widget.cell_widget.features, ['bold'])

    def test_entity_type_is_not_shared_between_widgets(self):
        first = get_rich_text_editor_widget('default')
        second = DraftailRichTextArea(features=['table'])
        self.assertIn('cellOptions', self.table_entity_type(first))
        self.assertNotIn('cellOptions', self.table_entity_type(second))
