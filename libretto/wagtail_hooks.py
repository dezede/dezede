from typing import List
from django.contrib import messages
from django.contrib.admin.utils import quote
from django.forms import NumberInput
from django.http import Http404
from django.templatetags.static import static
from django.urls import path, reverse
from django.utils.functional import cached_property
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _
from django_filters import ChoiceFilter, RangeFilter
from django_filters.filterset import filterset_factory
from wagtail import hooks
from wagtail.log_actions import LogFormatter
from wagtail.admin.filters import SuffixedMultiWidget, WagtailFilterSet
from wagtail.admin.ui.tables import BaseColumn, BooleanColumn, Column
from wagtail.admin.widgets import Button
from wagtail.models import ReferenceIndex
from wagtail.snippets.models import register_snippet
from wagtail.snippets.views.chooser import SnippetChooserViewSet
from wagtail.snippets.views.snippets import (
    CreateView, EditView, DeleteView, CopyView, SnippetViewSet,
    SnippetViewSetGroup,
)
from wagtail_linksnippet.richtext_utils import (
    make_editor_js, register_model_feature_)

from common.utils.text import capfirst
from dezede.reversion_history import (
    ACTION_CREATE, ACTION_EDIT, ACTION_TODAY, doubtful_entry,
    doubtful_message,
    reason_label, readable_comment,
)
from dezede.views import CommonIndexView
from libretto.autocomplete import autocomplete_charfield
from libretto.models.base import CommonModel, gone_targets

from .forms import (
    IndividuForm, OeuvreForm, SourceForm, PartieForm, SaisonForm, LieuForm,
    ElementDeDistributionForm, ElementDeProgrammeForm,
)
from .models import (
    Auteur,
    Individu, Lieu, Oeuvre, Evenement, Partie, Ensemble, Source,
    NatureDeLieu, Etat, CaracteristiqueDeProgramme, GenreDOeuvre,
    Profession, Saison, Audio, Video,
    TypeDEnsemble, TypeDeCaracteristiqueDeProgramme, TypeDeParenteDIndividus,
    TypeDeParenteDOeuvres, TypeDeSource,
    ElementDeDistribution, ElementDeProgramme,
)


# The libretto edit forms carry cross-field validation and custom fields that
# Wagtail does not infer from the panels. Wiring them as ``base_form_class``
# here (rather than on the models) avoids a models <-> forms circular import.
Individu.base_form_class = IndividuForm
Oeuvre.base_form_class = OeuvreForm
Source.base_form_class = SourceForm  # inherited by Audio and Video
Partie.base_form_class = PartieForm
Saison.base_form_class = SaisonForm
Lieu.base_form_class = LieuForm
ElementDeDistribution.base_form_class = ElementDeDistributionForm
ElementDeProgramme.base_form_class = ElementDeProgrammeForm


@hooks.register('register_admin_urls')
def register_autocomplete_url():
    return [
        path('libretto/autocomplete/', autocomplete_charfield,
             name='libretto_charfield_autocomplete'),
    ]


@hooks.register('insert_global_admin_js')
def autocomplete_admin_js():
    return format_html(
        '<script src="{}"></script>',
        static('libretto/js/admin_autocomplete.js'),
    )


def add_snippet_link_button(chooser_viewset, feature_name=None, icon=None):
    # Same as wagtail_linksnippet's, but without querying ContentType: this
    # runs at import time, which fails on a database that is not migrated yet.
    opts = chooser_viewset.model._meta.concrete_model._meta
    feature_name = feature_name or opts.model_name
    model_config = {
        'feature_name': feature_name.lower(),
        'view_name': f'{chooser_viewset.url_namespace}:choose',
        'type': feature_name.upper(),
        'icon': icon or chooser_viewset.icon or 'link-external',
        'app_label': opts.app_label,
        'model_name': opts.model_name,
    }

    @hooks.register('insert_editor_js')
    def register_editor_js():
        return make_editor_js(model_config)()

    @hooks.register('register_rich_text_features')
    def register_model_feature(features):
        register_model_feature_(features, model_config)


@hooks.register('register_icons')
def register_icons(icons):
    return icons + [
        'wagtailfontawesomesvg/solid/calendar-day.svg',
        'wagtailfontawesomesvg/solid/child.svg',
        'wagtailfontawesomesvg/solid/location-dot.svg',
        'wagtailfontawesomesvg/solid/book.svg',
        'wagtailfontawesomesvg/solid/book-open.svg',
        'wagtailfontawesomesvg/solid/guitar.svg',
        'wagtailfontawesomesvg/solid/people-group.svg',
        'wagtailfontawesomesvg/solid/book-open.svg',
        'wagtailfontawesomesvg/solid/tools.svg',
        'wagtailfontawesomesvg/solid/file-audio.svg',
        'wagtailfontawesomesvg/solid/file-video.svg',
    ]


# FIXME: Replace with the one from wagtail.admin.filters in >=7.4
class NumberRangeWidget(SuffixedMultiWidget):
    template_name = "wagtailadmin/widgets/range_input.html"
    suffixes = ["min", "max"]

    def __init__(self, attrs=None):
        widgets = (
            NumberInput(attrs={"placeholder": _("Minimum"), "min": "0"}),
            NumberInput(attrs={"placeholder": _("Maximum"), "min": "0"}),
        )
        super().__init__(widgets, attrs)

    def decompress(self, value):
        if value:
            return [value.start, value.stop]
        return [None, None]


class CommonFilterSet(WagtailFilterSet):
    usage_count = RangeFilter(
        field_name="usage_count",
        label=_("Usage count"),
        widget=NumberRangeWidget(),
    )


class IsniFilterSet(CommonFilterSet):
    has_isni = ChoiceFilter(
        label=_('possède un ISNI'),
        method='filter_has_isni',
        choices=(
            ('1', _('Oui')),
            ('0', _('Non')),
            ('2', _('À déterminer')),
        ),
        empty_label=_('Tous'),
    )

    def filter_has_isni(self, queryset, name, value):
        if value == '1':
            return queryset.filter(sans_isni=False).exclude(isni='')
        if value == '0':
            return queryset.filter(sans_isni=True)
        if value == '2':
            return queryset.filter(sans_isni=False, isni='')
        return queryset


def scope_to_owner(qs, user):
    """Objects owned by `user` or one of their hierarchic descendants"""
    if user.is_superuser:
        return qs
    if not user.is_authenticated:
        # The public pages ask for it too, and an anonymous user has neither
        # an owner nor a place in the user tree.
        return qs.none()
    return qs.filter(owner__in=user.get_descendants(include_self=True))


class OwnershipScopedMixin:
    """404 on instances the user may not edit/delete (SingleObjectMixin-based views)."""
    def get_queryset(self):
        return scope_to_owner(super().get_queryset(), self.request.user)


class CommonEditView(OwnershipScopedMixin, EditView):
    pass


class CommonDeleteView(OwnershipScopedMixin, DeleteView):
    pass


class CommonCopyView(CopyView):
    def get_object(self, queryset=None):
        obj = super().get_object(queryset)
        if not scope_to_owner(
            type(obj).objects.all(), self.request.user
        ).filter(pk=obj.pk).exists():
            raise Http404
        return obj


class CommonCreateView(CreateView):
    def get_initial_form_instance(self):
        # super().get_initial_form_instance returns None unless it is locale-
        # aware (ex: a page)
        instance = super().get_initial_form_instance() or self.model()
        if isinstance(instance, CommonModel):
            instance.owner = self.request.user
        return instance

class ReversionImportFormatter(LogFormatter):
    """Reads everything from the log entry data: no query per History row."""
    verb = ''

    def format_message(self, log_entry):
        data = log_entry.data
        if data.get('reason') == 'empty_snapshot':
            note = ', version vide'
        elif data.get('snapshot_unreadable'):
            note = ', version illisible'
        elif data.get('doubtful'):
            note = ', douteuse'
        elif data.get('uncertain'):
            note = ', incertaine'
        else:
            note = ''
        return '%s (ancien historique%s)' % (self.verb, note)

    def format_comment(self, log_entry):
        data = log_entry.data
        parts = [readable_comment(data.get('comment'))]
        if not data.get('snapshot_unreadable'):
            for word, key in (
                    ('douteuse', 'doubtful_reasons'),
                    ('incertaine', 'uncertain_reasons')):
                reasons = sorted({reason_label(r) for r in data.get(key, ())})
                if reasons:
                    parts.append('%s : %s' % (word, ', '.join(reasons)))
        return ' — '.join(filter(None, parts))


class ReversionTodayFormatter(LogFormatter):
    label = 'État au moment du passage à Wagtail'

    def format_message(self, log_entry):
        return self.label

    def format_comment(self, log_entry):
        return (
            'Données d’aujourd’hui, qui ne figurent pas telles quelles dans '
            'l’ancien historique.')


@hooks.register('register_log_actions')
def register_reversion_log_actions(actions):
    actions.register_action(ACTION_TODAY)(ReversionTodayFormatter)
    for action, verb in ((ACTION_EDIT, 'Modifié'), (ACTION_CREATE, 'Créé')):
        actions.register_action(action)(type(
            'ReversionImport' + verb, (ReversionImportFormatter,),
            {'label': '%s (ancien historique)' % verb, 'verb': verb}))


GONE_LINKS_MESSAGE = _(
    'Cette version renvoie à des objets supprimés depuis (%s). On peut la '
    'consulter et la comparer, mais pas la restaurer.'
)


class RefuseDoubtfulRevisionMixin:
    """
    A revision imported from the old history may be incomplete, and a revision
    may link to objects deleted since. It can be viewed and compared, but not
    restored: that would silently delete rows or links.
    """
    @cached_property
    def doubtful(self):
        return doubtful_entry(self.revision_id)

    @cached_property
    def refusal(self):
        """The message that says why the revision cannot be restored."""
        if self.doubtful:
            return doubtful_message(self.doubtful)
        gone = gone_targets(
            self.revision.content_type.model_class(), self.revision.content)
        if gone:
            names = ', '.join(
                f'{target._meta.verbose_name} {pk}'
                for target, pk in gone[:8])
            return GONE_LINKS_MESSAGE % (names + (' …' if len(gone) > 8 else ''))
        return None

    def get(self, request, *args, **kwargs):
        response = super().get(request, *args, **kwargs)
        if self.refusal:
            # After Wagtail's own warning: on a phone the menu button hides
            # the beginning of the first message.
            messages.error(request, self.refusal)
        return response

    def post(self, request, *args, **kwargs):
        if not self.refusal:
            return super().post(request, *args, **kwargs)
        response = self.get(request, *args, **kwargs)
        response.status_code = 403
        return response

    def _get_action_menu(self):
        menu = super()._get_action_menu()
        if self.refusal:
            # No "save" button on a version that cannot be restored.
            menu.menu_items = []
            menu.default_item = None
        return menu


class CommonViewSet(SnippetViewSet):
    index_view_class = CommonIndexView
    add_view_class = CommonCreateView
    edit_view_class = CommonEditView
    copy_view_class = CommonCopyView
    delete_view_class = CommonDeleteView
    list_display = ['owner']
    filterset_fields = ['owner']
    # Subclasses set it; the chooser lists pass it to `select_related`.
    chooser_select_related = []

    @property
    def revisions_revert_view_class(self):
        return type(
            '_DoubtfulSafeRevertView',
            (RefuseDoubtfulRevisionMixin, super().revisions_revert_view_class),
            {})

    @property
    def filterset_class(self):
        return filterset_factory(
            self.model, filterset=CommonFilterSet, fields=self.filterset_fields,
        )

    # used by IndexView only
    def get_queryset(self, request):
        return scope_to_owner(self.model.objects.all(), request.user).annotate(
            usage_count=ReferenceIndex.usage_count_subquery(self.model)
        )
        return qs

    def get_chooser_extra_columns(self):
        return []

    def get_chooser_publication_columns(self):
        return []

    def get_chooser_columns(self, original_columns: List[BaseColumn]):
        return [
            Column('id', 'ID'),
            *original_columns,
            *self.get_chooser_extra_columns(),
            *self.get_chooser_publication_columns(),
            Column('link', label=_('Lien')),
        ]

    @property
    def chooser_viewset_class(self):
        get_columns = self.get_chooser_columns
        select_related = self.chooser_select_related

        class WithRelated:
            def get_object_list(self):
                objects = super().get_object_list()
                # With no argument, select_related() would follow every foreign key.
                if select_related:
                    objects = objects.select_related(*select_related)
                return objects

        class CustomChooseView(WithRelated, SnippetChooserViewSet.choose_view_class):
            @property
            def columns(self):
                return get_columns([self.title_column])


        class CustomChooseResultsView(WithRelated, SnippetChooserViewSet.choose_results_view_class):
            @property
            def columns(self):
                return get_columns([self.title_column])

        class CustomChooserViewSet(SnippetChooserViewSet):
            choose_view_class = CustomChooseView
            choose_results_view_class = CustomChooseResultsView

        return CustomChooserViewSet

    @property
    def chooser_viewset(self):
        viewset = super().chooser_viewset
        add_snippet_link_button(viewset, feature_name=f'{self.model._meta.model_name}-link')
        return viewset


class PublishedViewSet(CommonViewSet):
    list_display = ['etat', *CommonViewSet.list_display]
    filterset_fields = ['etat', *CommonViewSet.filterset_fields]
    chooser_select_related = ['etat']

    def get_chooser_publication_columns(self):
        return [
            Column('etat', label=_('État'), accessor='etat.nom'),
            BooleanColumn(
                'publie', label=_('Publié'), accessor='etat.public'),
        ]


class AutoriteViewSet(PublishedViewSet):
    list_display = ['link', *PublishedViewSet.list_display]


class EvenementViewSet(AutoriteViewSet):
    model = Evenement
    icon = 'calendar-day'
    list_display = [
        '__str__', 'relache', 'circonstance', 'has_source', 'has_program',
        *AutoriteViewSet.list_display,
    ]
    filterset_fields = ['relache', *AutoriteViewSet.filterset_fields]

    def get_queryset(self, request):
        return super().get_queryset(request).select_related(
            'debut_lieu', 'debut_lieu__nature',
            'debut_lieu__parent', 'debut_lieu__parent__nature',
        ).annotate_has_program_and_source()


class IndividuViewSet(AutoriteViewSet):
    model = Individu
    icon = 'child'
    list_display = [
        '__str__', 'naissance', 'deces', 'calc_professions',
        *AutoriteViewSet.list_display,
    ]
    filterset_fields = ['titre', *AutoriteViewSet.filterset_fields]

    @property
    def filterset_class(self):
        return filterset_factory(
            self.model, filterset=IsniFilterSet, fields=self.filterset_fields,
        )

    def get_queryset(self, request):
        return super().get_queryset(request).select_related(
            'naissance_lieu', 'deces_lieu',
        ).prefetch_related('professions')

    def get_chooser_extra_columns(self):
        return [
            Column('prenoms', label=capfirst(_('prénoms'))),
            Column('naissance', label=capfirst(_('naissance'))),
        ]


class LieuViewSet(AutoriteViewSet):
    model = Lieu
    icon = 'location-dot'
    list_display = ['__str__', 'nature', *AutoriteViewSet.list_display]
    filterset_fields = ['nature', *AutoriteViewSet.filterset_fields]

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('nature')

    def get_chooser_extra_columns(self):
        return [Column('nature', label=capfirst(_('nature')))]


class OeuvreCreateView(CommonCreateView):
    def get_initial_form_instance(self):
        instance = super().get_initial_form_instance()
        # when creating an extract (``?extrait_de=<pk>``), preset the parent
        # work and copy over its authors so the user only has to tweak them
        # in the cases where they differ from the parent (e.g. an opera
        # overture whose librettist is not an author).
        extrait_de = Oeuvre.objects.filter(
            pk=self.request.GET.get('extrait_de'),
        ).first()
        if extrait_de is not None:
            instance.extrait_de = extrait_de
            instance.auteurs.set([
                Auteur(
                    individu_id=auteur.individu_id,
                    ensemble_id=auteur.ensemble_id,
                    profession_id=auteur.profession_id,
                )
                for auteur in extrait_de.auteurs.all()
            ])
        return instance


class OeuvreEditView(CommonEditView):
    # Injected by ``OeuvreViewSet.get_edit_view_kwargs`` so we can link to the
    # add view; the generic ``EditView`` only knows about edit/delete/copy URLs.
    add_url_name = None

    def get_header_more_buttons(self):
        buttons = super().get_header_more_buttons()
        if self.add_url_name and self.user_has_permission('add'):
            add_url = reverse(self.add_url_name)
            buttons.append(Button(
                _('Ajouter un extrait'),
                url=f'{add_url}?extrait_de={quote(self.object.pk)}',
                icon_name='book-open',
                priority=15,
            ))
        return sorted(buttons)


class OeuvreViewSet(AutoriteViewSet):
    model = Oeuvre
    icon = 'book'
    add_view_class = OeuvreCreateView
    edit_view_class = OeuvreEditView

    def get_edit_view_kwargs(self, **kwargs):
        return super().get_edit_view_kwargs(
            add_url_name=self.get_url_name('add'), **kwargs,
        )

    list_display = [
        '__str__', 'auteurs_html', 'creation', *AutoriteViewSet.list_display,
    ]
    filterset_fields = [
        'genre', 'tonalite', 'arrangement', 'type_extrait', *AutoriteViewSet.filterset_fields,
    ]

    def get_queryset(self, request):
        return super().get_queryset(request).select_related(
            'genre', 'extrait_de__genre', 'creation_lieu',
        ).prefetch_related(
            'pupitres__partie',
            'auteurs__individu',
            'auteurs__profession',
            'extrait_de__pupitres__partie',
        )

    def get_chooser_extra_columns(self):
        return [
            Column('auteurs_html', label=_('Auteurs')),
            Column('creation', label=_('Création')),
        ]


class PartieViewSet(AutoriteViewSet):
    model = Partie
    icon = 'guitar'
    list_display = [
        '__str__', 'parent', 'oeuvre', 'classement',
        'premier_interprete', *AutoriteViewSet.list_display,
    ]
    filterset_fields = ['type', *AutoriteViewSet.filterset_fields]

    def get_queryset(self, request):
        return super().get_queryset(request).select_related(
            'parent', 'oeuvre', 'premier_interprete'
        )


class EnsembleViewSet(AutoriteViewSet):
    model = Ensemble
    icon = 'people-group'
    list_display = [
        '__str__', 'type', 'membres_count', *AutoriteViewSet.list_display
    ]
    filterset_fields = ['type', *AutoriteViewSet.filterset_fields]

    @property
    def filterset_class(self):
        return filterset_factory(
            self.model, filterset=IsniFilterSet, fields=self.filterset_fields,
        )

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('type')


class SourceViewSet(AutoriteViewSet):
    model = Source
    icon = 'book-open'
    list_display = [
        'titre', 'parent', 'position', 'date', 'type', 'has_events',
        'has_program', 'link', *AutoriteViewSet.list_display,
    ]
    filterset_fields = ['type', *AutoriteViewSet.filterset_fields]

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('type')

    def get_chooser_extra_columns(self):
        return [Column('type', label=capfirst(_('type')))]


class EtatViewSet(CommonViewSet):
    model = Etat
    icon = 'view'
    list_display = ['nom', 'nom_pluriel', 'public', *CommonViewSet.list_display]


class CaracteristiqueDeProgrammeViewSet(CommonViewSet):
    model = CaracteristiqueDeProgramme
    icon = 'book-open'
    list_display = ['__str__', 'classement', *CommonViewSet.list_display]


class GenreDOeuvreViewSet(CommonViewSet):
    model = GenreDOeuvre
    icon = 'book'
    list_display = [
        '__str__', 'nom_pluriel', 'has_related_objects', *CommonViewSet.list_display,
    ]


class NatureDeLieuViewSet(CommonViewSet):
    model = NatureDeLieu
    icon = 'location-dot'
    list_display = ['nom', 'nom_pluriel', 'referent', *CommonViewSet.list_display]
    filterset_fields = ['referent', *CommonViewSet.filterset_fields]


class ProfessionViewSet(AutoriteViewSet):
    model = Profession
    icon = 'tools'
    list_display = [
        'nom', 'nom_pluriel', 'nom_feminin', 'nom_feminin_pluriel', 'parent',
        'classement', *AutoriteViewSet.list_display,
    ]


class SaisonViewSet(CommonViewSet):
    model = Saison
    list_display = [
        '__str__', 'lieu', 'ensemble', 'debut', 'fin', 'evenements_count',
        *CommonViewSet.list_display,
    ]


class TypeDEnsembleViewSet(CommonViewSet):
    model = TypeDEnsemble
    icon = 'people-group'
    list_display = ['nom', 'nom_pluriel', 'parent', *CommonViewSet.list_display]


class TypeDeSourceViewSet(CommonViewSet):
    model = TypeDeSource
    icon = 'book-open'
    list_display = ['nom', 'nom_pluriel', *CommonViewSet.list_display]


class TypeDeCaracteristiqueDeProgrammeViewSet(CommonViewSet):
    model = TypeDeCaracteristiqueDeProgramme
    icon = 'book-open'
    list_display = [
        'nom', 'nom_pluriel', 'classement', *CommonViewSet.list_display,
    ]


class TypeDeParenteDIndividuViewSet(CommonViewSet):
    model = TypeDeParenteDIndividus
    icon = 'child'
    list_display = [
        'nom', 'nom_pluriel', 'nom_relatif', 'nom_relatif_pluriel',
        'classement', *CommonViewSet.list_display,
    ]


class TypeDeParenteDOeuvreViewSet(CommonViewSet):
    model = TypeDeParenteDOeuvres
    icon = 'book'
    list_display = [
        'nom', 'nom_pluriel', 'nom_relatif', 'nom_relatif_pluriel',
        'classement', *CommonViewSet.list_display,
    ]


class AudioViewSet(SourceViewSet):
    model = Audio
    icon = 'file-audio'


class VideoViewSet(SourceViewSet):
    model = Video
    icon = 'file-video'


@register_snippet
class EverydayInputViewSetGroup(SnippetViewSetGroup):
    menu_label = _('Saisie courante')
    add_to_admin_menu = True
    items = [
        SourceViewSet, EvenementViewSet, IndividuViewSet, EnsembleViewSet,
        LieuViewSet, OeuvreViewSet,
    ]


@register_snippet
class OccasionalInputSnippetViewSetGroup(SnippetViewSetGroup):
    menu_label = _('Saisie occasionnelle')
    add_to_admin_menu = True
    items = [
        EtatViewSet, CaracteristiqueDeProgrammeViewSet, GenreDOeuvreViewSet,
        PartieViewSet, NatureDeLieuViewSet, ProfessionViewSet, SaisonViewSet,
        TypeDeSourceViewSet, TypeDEnsembleViewSet,
        TypeDeCaracteristiqueDeProgrammeViewSet,
        TypeDeParenteDIndividuViewSet, TypeDeParenteDOeuvreViewSet,
        AudioViewSet, VideoViewSet,
    ]
