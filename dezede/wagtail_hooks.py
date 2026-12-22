from functools import wraps
from django.templatetags.static import static
from django.utils.html import format_html
from django.utils.translation import gettext, gettext_lazy as _
from wagtail import hooks
from wagtail.admin.rich_text.converters.html_to_contentstate import (
    BlockElementHandler, InlineStyleElementHandler,
)
import wagtail.admin.rich_text.editors.draftail.features as draftail_features
from wagtail.fields import RichTextField
from wagtail.snippets.models import register_snippet
from wagtail.snippets.wagtail_hooks import SnippetsMenuItem

from dezede.utils import richtext_to_text
from libretto.wagtail_hooks import PublishedViewSet

from .models import Diapositive


class SearchableRichTextField(RichTextField):
    """
    This class is here to fix the naive way that Wagtail does not add space between HTML tags
    apart from just the few ones that it knows.
    It prevents us from having something like “Reber<align-right>Le 3 septembre</align-right>”
    be transformed into the lexeme “reberle”.
    """

    @wraps(RichTextField.get_searchable_content)
    def get_searchable_content(self, value):
        return richtext_to_text(str(value))


RichTextField.get_searchable_content = SearchableRichTextField.get_searchable_content


@hooks.register('insert_global_admin_css')
def global_admin_css():
    return format_html(
        '<link rel="stylesheet" href="{}">', static('dezede/admin.css'),
    )


@hooks.register('register_icons')
def register_icons(icons):
    return icons + [
        'wagtailfontawesomesvg/solid/align-center.svg',
        'wagtailfontawesomesvg/solid/align-right.svg',
        'wagtailfontawesomesvg/solid/underline.svg',
        'dezede/icons/nbsp.svg',
        'dezede/icons/narrow-nbsp.svg',
        'wagtailfontawesomesvg/solid/indent.svg',
        'wagtailfontawesomesvg/solid/outdent.svg',
    ]


@hooks.register('register_rich_text_features')
def register_align_features(features):
    for align, description in [
        ('center', gettext('Centrer')),
        ('right', gettext('Aligner à droite')),
    ]:
        feature_name = f'align-{align}'
        type_ = feature_name
        element = feature_name

        control = {
            'type': type_,
            'icon': feature_name,
            'description': description,
            'element': element,
        }

        features.register_editor_plugin(
            'draftail', feature_name, draftail_features.BlockFeature(control)
        )

        features.register_converter_rule('contentstate', feature_name, {
            'from_database_format': {element: BlockElementHandler(type_)},
            'to_database_format': {'block_map': {type_: {'element': element, 'props': {}}}},
        })


class NbspFeature(draftail_features.Feature):
    """
    The feature needs two toolbar controls, a decorator and a key plugin, but the
    stock feature classes each add only one entry to one options list.
    """

    def construct_options(self, options):
        for option_name in ('controls', 'decorators', 'plugins'):
            options.setdefault(option_name, []).append({'type': 'nbsp'})
        # Wagtail matches a JS plugin by `type`, so the second button needs its own entry.
        options['controls'].append({'type': 'narrow-nbsp'})


@hooks.register('register_rich_text_features')
def register_nbsp_feature(features):
    features.register_editor_plugin(
        'draftail', 'nbsp', NbspFeature(js=['dezede/draftail_nbsp.js']),
    )


INDENT_LEVELS = range(1, 12)


class IndentFeature(draftail_features.Feature):
    def construct_options(self, options):
        # Draftail drops block types it does not know from pasted content, so each level
        # must be a block type. Draftail draws a toolbar button only for a block
        # type that has an icon or a label, so these entries have neither and stay hidden.
        # The two buttons are controls (see draftail_indent.js).
        block_types = options.setdefault('blockTypes', [])
        block_types.extend({'type': f'indent-{level}'} for level in INDENT_LEVELS)
        controls = options.setdefault('controls', [])
        controls.extend([{'type': 'indent-increase'}, {'type': 'indent-decrease'}])


@hooks.register('register_rich_text_features')
def register_indent_feature(features):
    features.register_editor_plugin(
        'draftail', 'indent', IndentFeature(js=['dezede/draftail_indent.js']),
    )
    features.register_converter_rule('contentstate', 'indent', {
        'from_database_format': {
            f'p[class=indent-{level}]': BlockElementHandler(f'indent-{level}')
            for level in INDENT_LEVELS
        },
        'to_database_format': {'block_map': {
            f'indent-{level}': {'element': 'p', 'props': {'class': f'indent-{level}'}}
            for level in INDENT_LEVELS
        }},
    })


@hooks.register('register_rich_text_features')
def register_small_caps_feature(features):
    feature_name = 'small-caps'
    type_ = 'SMALL_CAPS'
    control = {
        'type': type_,
        'label': 'Cᴀᴘ',
        'description': gettext('Petites capitales'),
        'style': {
            'font-variant': 'small-caps',
        }
    }
    features.register_editor_plugin(
        'draftail', feature_name, draftail_features.InlineStyleFeature(control),
    )
    db_conversion = {
        'from_database_format': {'span[class=sc]': InlineStyleElementHandler(type_)},
        'to_database_format': {'style_map': {type_: {'element': 'span', 'props': {'class': 'sc'}}}},
    }
    features.register_converter_rule('contentstate', feature_name, db_conversion)


@hooks.register('register_rich_text_features')
def register_underline_feature(features):
    feature_name = 'underline'
    type_ = 'UNDERLINE'
    tag = 'u'
    control = {
        'type': type_,
        'icon': 'underline',
        'description': gettext('Souligné'),
        'element': 'underline',
    }
    features.register_editor_plugin('draftail', feature_name, draftail_features.InlineStyleFeature(control))
    db_conversion = {
        'from_database_format': {tag: InlineStyleElementHandler(type_)},
        'to_database_format': {'style_map': {type_: tag}},
    }
    features.register_converter_rule('contentstate', feature_name, db_conversion)


@hooks.register('register_rich_text_features', order=1)  # after Wagtail's own
def register_semantic_bold_italic(features):
    """
    Wagtail saves <b> and <i>, but the stored legacy HTML, exam grading and
    `sanitize_html` use <strong> and <em>. All four tags are still read.
    """
    for name, style, tags in (('bold', 'BOLD', ('strong', 'b')),
                              ('italic', 'ITALIC', ('em', 'i'))):
        features.register_converter_rule('contentstate', name, {
            'from_database_format': {tag: InlineStyleElementHandler(style) for tag in tags},
            'to_database_format': {'style_map': {style: tags[0]}},
        })


# FIXME: replace with WAGTAILSNIPPETS_MENU_SHOW_ALL = False when upgrading to Wagtail 7.0.
@hooks.register('construct_main_menu')
def hide_snippets_menu_item(request, menu_items):
    menu_items[:] = [item for item in menu_items if not isinstance(item, SnippetsMenuItem)]


@register_snippet
class DiapositiveViewSet(PublishedViewSet):
    model = Diapositive
    icon = 'image'
    menu_label = _('Diapositives')
    add_to_admin_menu = True
    list_display = [
        'content_object', 'title', 'subtitle', 'thumbnail', 'position',
        *PublishedViewSet.list_display,
    ]

    def get_queryset(self, request):
        # Without it, each row of the list queries its linked object.
        return super().get_queryset(request).prefetch_related('content_object')


@hooks.register('before_delete_user')
def refuse_deleting_page_owner(request, user):
    from django.contrib import messages
    from django.shortcuts import redirect
    from django.urls import reverse
    from django.utils.translation import ngettext
    from accounts.models import pages_orphaned_by_deleting

    count = pages_orphaned_by_deleting([user]).count()
    if not count:
        return None
    messages.error(request, ngettext(
        'Impossible de supprimer cet utilisateur : lui ou un de ses '
        'disciples est propriétaire d’une page. Attribuez-la d’abord à un '
        'autre utilisateur.',
        'Impossible de supprimer cet utilisateur : lui ou un de ses '
        'disciples est propriétaire de %(count)d pages. Attribuez-les '
        'd’abord à un autre utilisateur.',
        count) % {'count': count})
    return redirect(reverse('wagtailusers_users:edit', args=[user.pk]))


# Wagtail's bulk delete never calls `before_delete_user`. This hook only
# runs on POST, so the confirmation page is still shown.
@hooks.register('before_bulk_action')
def refuse_bulk_deleting_page_owners(request, action_type, objects, action):
    from django.contrib import messages
    from django.contrib.auth import get_user_model
    from django.shortcuts import redirect
    from django.utils.translation import ngettext
    from accounts.models import pages_orphaned_by_deleting

    if action_type != 'delete' or action.model is not get_user_model():
        return None
    count = pages_orphaned_by_deleting(objects).count()
    if not count:
        return None
    messages.error(request, ngettext(
        'Impossible de supprimer ces utilisateurs : l’un d’eux ou un de '
        'leurs disciples est propriétaire d’une page. Attribuez-la d’abord '
        'à un autre utilisateur.',
        'Impossible de supprimer ces utilisateurs : l’un d’eux ou un de '
        'leurs disciples est propriétaire de %(count)d pages. Attribuez-les '
        'd’abord à un autre utilisateur.',
        count) % {'count': count})
    return redirect(action.next_url)
