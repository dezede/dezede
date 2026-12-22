"""
The editors of the test project. The Python tests set them too, so that they
also pass under the settings of a host project.
"""

WAGTAILADMIN_RICH_TEXT_EDITORS = {
    'default': {
        'WIDGET': 'wagtail_draftail_tables.widgets.TableDraftailRichTextArea',
        'OPTIONS': {
            'features': ['h2', 'bold', 'italic', 'ol', 'ul', 'link', 'superscript', 'table'],
            'table_cell_features': ['bold', 'italic', 'superscript', 'link'],
        },
    },
    # The editor of the test page, for the browser tests. The two decorator
    # features are on each side of `table`, so their scripts load before and
    # after the one of the package.
    'browser': {
        'WIDGET': 'wagtail_draftail_tables.widgets.TableDraftailRichTextArea',
        'OPTIONS': {
            'features': [
                'h2', 'bold', 'italic', 'strikethrough', 'superscript', 'highlight',
                'ol', 'ul', 'link', 'document-link',
                'exclamation', 'table', 'hashtag',
            ],
            'table_cell_features': [
                'bold', 'italic', 'strikethrough', 'superscript', 'highlight',
                'link', 'document-link', 'exclamation', 'hashtag',
            ],
        },
    },
    'no_table': {
        'WIDGET': 'wagtail_draftail_tables.widgets.TableDraftailRichTextArea',
        'OPTIONS': {'features': ['h2', 'bold', 'italic', 'ol', 'ul', 'link']},
    },
}
