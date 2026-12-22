from django.utils.translation import gettext_lazy as _
from wagtail import hooks
from wagtail.admin.rich_text.editors.draftail.features import EntityFeature

from .conversion import CONTENTSTATE_RULE


@hooks.register('register_rich_text_features')
def register_table_feature(features):
    features.register_editor_plugin(
        'draftail',
        'table',
        EntityFeature(
            {
                'type': 'TABLE',
                'icon': 'table',
                'description': _('Table'),
            },
            js=['wagtail_draftail_tables/table.js'],
            css={'all': ['wagtail_draftail_tables/table.css']},
        ),
    )
    features.register_converter_rule('contentstate', 'table', CONTENTSTATE_RULE)
