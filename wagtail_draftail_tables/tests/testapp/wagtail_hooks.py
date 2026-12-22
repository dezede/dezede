"""Features of a project, which the package knows nothing about."""

from wagtail import hooks
from wagtail.admin.rich_text.converters.html_to_contentstate import (
    InlineStyleElementHandler,
)
from wagtail.admin.rich_text.editors.draftail import features as draftail_features


class DecoratorFeature(draftail_features.Feature):
    def __init__(self, type_, **kwargs):
        super().__init__(**kwargs)
        self.type = type_

    def construct_options(self, options):
        options.setdefault('decorators', []).append({'type': self.type})


@hooks.register('register_rich_text_features')
def register_highlight_feature(features):
    features.register_editor_plugin(
        'draftail', 'highlight', draftail_features.InlineStyleFeature({
            'type': 'HIGHLIGHT',
            'label': 'Hl',
            'description': 'Highlight',
            'style': {'color': 'rgb(128, 0, 128)', 'font-variant': 'small-caps'},
        }),
    )
    features.register_converter_rule('contentstate', 'highlight', {
        'from_database_format': {
            'span[class=highlight]': InlineStyleElementHandler('HIGHLIGHT'),
        },
        'to_database_format': {'style_map': {
            'HIGHLIGHT': {'element': 'span', 'props': {'class': 'highlight'}},
        }},
    })


@hooks.register('register_rich_text_features')
def register_decorator_features(features):
    for name in ('hashtag', 'exclamation'):
        features.register_editor_plugin(
            'draftail', name, DecoratorFeature(name, js=[f'testapp/{name}.js']),
        )
