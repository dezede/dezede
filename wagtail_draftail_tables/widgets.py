from django.forms import Media
from django.utils.functional import cached_property
from django.utils.translation import gettext_lazy as _
from wagtail.admin.rich_text.editors.draftail import DraftailRichTextArea

from .conversion import TableConverter

# Features that a cell can take when `table_cell_features` is not set. The
# default keeps only those that the field itself has.
DEFAULT_CELL_FEATURES = (
    'bold', 'italic', 'strikethrough', 'code', 'superscript', 'subscript',
    'link', 'document-link',
)


def get_labels():
    return {
        'title': _('Table'),
        'header': _('Headers'),
        'headerNone': _('No headers'),
        'headerRow': _('First row'),
        'headerColumn': _('First column'),
        'headerBoth': _('First row and first column'),
        'clear': _('Clear contents'),
        'deleteKey': _('Del'),
        'insertRowAbove': _('Insert a row above'),
        'insertRowsAbove': _('Insert {count} rows above'),
        'insertRowBelow': _('Insert a row below'),
        'insertRowsBelow': _('Insert {count} rows below'),
        'deleteRow': _('Delete row {first}'),
        'deleteRows': _('Delete rows {first} to {last}'),
        'insertColumnLeft': _('Insert a column on the left'),
        'insertColumnsLeft': _('Insert {count} columns on the left'),
        'insertColumnRight': _('Insert a column on the right'),
        'insertColumnsRight': _('Insert {count} columns on the right'),
        'deleteColumn': _('Delete column {first}'),
        'deleteColumns': _('Delete columns {first} to {last}'),
        'help': _(
            'Tab / Shift+Tab: next / previous cell · Enter: cell below · '
            'Alt+Enter: new line in the cell · '
            'Right-click: insert or delete rows and columns',
        ),
        'save': _('Confirm'),
        'cancel': _('Cancel'),
        'edit': _('Edit'),
        'delete': _('Delete'),
    }


class TableDraftailRichTextArea(DraftailRichTextArea):
    """
    A Draftail widget that edits `<table>` HTML with the `table` feature.

    Set the features allowed in cells with a `table_cell_features` key in the
    `OPTIONS` of `WAGTAILADMIN_RICH_TEXT_EDITORS`.
    """

    def __init__(self, *args, **kwargs):
        # The stock widget pops `options` and ignores it.
        options = kwargs.get('options') or {}
        super().__init__(*args, **kwargs)

        self.cell_widget = None
        if 'table' not in self.features:
            return

        cell_features = options.get('table_cell_features')
        if cell_features is None:
            cell_features = [f for f in DEFAULT_CELL_FEATURES if f in self.features]
        self.cell_widget = DraftailRichTextArea(features=list(cell_features))
        self.converter = TableConverter(self.converter, self.cell_widget.converter)

        # The JS reads the cell editor options from the entity type. Draftail
        # removes the options of an editor created from the DOM, so the cell
        # editors cannot take them from the field. The entity dict is shared
        # by all widgets, so it is copied, not changed.
        self.options['entityTypes'] = [
            {
                **entity_type,
                'cellOptions': self.cell_widget.options,
                'labels': get_labels(),
            } if entity_type.get('type') == 'TABLE' else entity_type
            for entity_type in self.options.get('entityTypes', [])
        ]

    @cached_property
    def media(self):
        media = super().media
        if self.cell_widget is not None:
            # A cell feature that the field does not have still needs its JS.
            for plugin in self.cell_widget.plugins:
                media += plugin.media
        return media
