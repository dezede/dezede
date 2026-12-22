"""
Table HTML <-> Draftail contentstate.

Wagtail's HTML parser cannot take in a subtree: feature rules only see start and
end tags, and text goes straight into blocks. So each top-level `<table>` is
swapped for one `<embed embedtype="table">` placeholder before parsing. A rule
turns the placeholder into a TABLE atomic block entity, like images do. On save,
the exporter writes the placeholder back and it is swapped for real HTML.
"""

import html
import json
import re

from bs4 import BeautifulSoup
from draftjs_exporter.dom import DOM
from wagtail.admin.rich_text.converters.contentstate_models import Entity
from wagtail.admin.rich_text.converters.html_to_contentstate import (
    AtomicBlockEntityElementHandler,
)

HEADER_CHOICES = ('none', 'row', 'column', 'both')

_TABLE_TAG_RE = re.compile(r'<(/?)table\b[^>]*>', re.IGNORECASE)
_PLACEHOLDER_RE = re.compile(r'<embed embedtype="table" data="([^"]*)"\s*/?>')
_WRAPPING_P_RE = re.compile(r'<p data-block-key="[^"]*">(.*)</p>', re.DOTALL)


def table_entity(props):
    """Exporter rule: write the placeholder that `TableConverter` swaps later."""
    data = {'header': props.get('header'), 'rows': props.get('rows')}
    return DOM.create_element('embed', {
        'embedtype': 'table',
        'data': json.dumps(data, separators=(',', ':')),
    })


class TableElementHandler(AtomicBlockEntityElementHandler):
    def create_entity(self, name, attrs, state, contentstate):
        return Entity('TABLE', 'IMMUTABLE', json.loads(attrs['data']))


CONTENTSTATE_RULE = {
    'from_database_format': {
        'embed[embedtype="table"]': TableElementHandler(),
    },
    'to_database_format': {'entity_decorators': {'TABLE': table_entity}},
}


def find_top_level_tables(source):
    """Return the (start, end) offsets of each outermost `<table>…</table>`."""
    spans = []
    depth = 0
    start = None
    for match in _TABLE_TAG_RE.finditer(source):
        if match.group(1):
            if depth == 0:
                continue
            depth -= 1
            if depth == 0:
                spans.append((start, match.end()))
        else:
            if depth == 0:
                start = match.start()
            depth += 1
    return spans


def _direct_rows(table):
    """
    Rows of a table with their `thead` flag. Not recursive, so the rows of a
    table nested in a cell are not taken. `tfoot` rows count as body rows.
    """
    rows = []
    for child in table.children:
        if child.name == 'tr':
            rows.append((child, False))
        elif child.name in ('thead', 'tbody', 'tfoot'):
            for tr in child.find_all('tr', recursive=False):
                rows.append((tr, child.name == 'thead'))
    return rows


def parse_table(table_html):
    """Return (header choice, rows of cell HTML strings) for a table."""
    table = BeautifulSoup(table_html, 'html.parser').find('table')
    rows = []
    for tr, in_thead in _direct_rows(table):
        cells = tr.find_all(['th', 'td'], recursive=False)
        rows.append((in_thead, [
            (cell.name == 'th', cell.decode_contents())
            for cell in cells
        ]))
    if not rows:
        return 'none', [['']]

    first_in_thead, first = rows[0]
    has_header_row = first_in_thead or (bool(first) and all(th for th, _ in first))
    body = rows[1:] if has_header_row else rows
    has_header_column = bool(body) and all(r and r[0][0] for _, r in body)
    if has_header_row and has_header_column:
        header = 'both'
    elif has_header_row:
        header = 'row'
    elif has_header_column:
        header = 'column'
    else:
        header = 'none'

    width = max(len(r) for _, r in rows) or 1
    return header, [
        [cell_html for _, cell_html in cells] + [''] * (width - len(cells))
        for _, cells in rows
    ]


def render_table(header, rows):
    """Write the storage format: only `scope` as an attribute."""
    has_row = header in ('row', 'both')
    has_column = header in ('column', 'both')
    header_rows, body_rows = (rows[:1], rows[1:]) if has_row else ([], rows)

    def render_row(row, is_header_row):
        cells = []
        for index, content in enumerate(row):
            if is_header_row:
                cells.append(f'<th scope="col">{content}</th>')
            elif has_column and index == 0:
                cells.append(f'<th scope="row">{content}</th>')
            else:
                cells.append(f'<td>{content}</td>')
        return '<tr>' + ''.join(cells) + '</tr>'

    parts = ['<table>']
    if header_rows:
        parts.append('<thead>')
        parts.extend(render_row(r, True) for r in header_rows)
        parts.append('</thead>')
    if body_rows:
        parts.append('<tbody>')
        parts.extend(render_row(r, False) for r in body_rows)
        parts.append('</tbody>')
    parts.append('</table>')
    return ''.join(parts)


class TableConverter:
    """
    Wraps a `ContentstateConverter` and adds tables. `cell_converter` converts
    the content of one cell, with only the cell features.
    """

    def __init__(self, converter, cell_converter):
        self.converter = converter
        self.cell_converter = cell_converter

    def cell_to_contentstate(self, cell_html):
        return json.loads(self.cell_converter.from_database_format(cell_html))

    def cell_to_html(self, raw):
        # One block at a time, because each block is wrapped in a `<p>` and a
        # cell stores no paragraphs. Several blocks become lines.
        lines = []
        for block in raw.get('blocks', []):
            rendered = self.cell_converter.to_database_format(
                json.dumps({**raw, 'blocks': [block]}),
            )
            match = _WRAPPING_P_RE.fullmatch(rendered)
            lines.append(match.group(1) if match else rendered)
        while lines and not lines[-1]:
            lines.pop()
        return '<br/>'.join(lines)

    def from_database_format(self, source):
        spans = find_top_level_tables(source)
        if not spans:
            return self.converter.from_database_format(source)
        pieces = []
        position = 0
        for start, end in spans:
            header, cells = parse_table(source[start:end])
            data = {
                'header': header,
                'rows': [[self.cell_to_contentstate(c) for c in row] for row in cells],
            }
            pieces.append(source[position:start])
            pieces.append(
                '<embed embedtype="table" data="{}"/>'.format(
                    html.escape(json.dumps(data, separators=(',', ':'))),
                ),
            )
            position = end
        pieces.append(source[position:])
        return self.converter.from_database_format(''.join(pieces))

    def to_database_format(self, contentstate_json):
        output = self.converter.to_database_format(contentstate_json)

        def replace(match):
            data = json.loads(html.unescape(match.group(1)))
            header = data.get('header')
            if header not in HEADER_CHOICES:
                header = 'none'
            rows = [[self.cell_to_html(raw) for raw in row] for row in data.get('rows') or []]
            return render_table(header, rows or [['']])

        return _PLACEHOLDER_RE.sub(replace, output)
