from django import forms
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import path, reverse
from django.utils.translation import gettext_lazy as _
from django.views.generic import View
from wagtail import hooks
from wagtail.admin.ui.tables import BaseColumn, TitleColumn
from wagtail.admin.views.generic.base import WagtailAdminTemplateMixin
from wagtail.admin.widgets import Button
from wagtail.log_actions import log
from wagtail.snippets.models import register_snippet
from wagtail.snippets.views.snippets import SnippetViewSetGroup

from common.utils.text import capfirst
from libretto.wagtail_hooks import (
    CommonEditView, PublishedViewSet, scope_to_owner,
)

from .forms import DossierWagtailForm, parse_pks
from .models import CategorieDeDossiers, Dossier, SELECTION_FIELDS


# ``DossierWagtailForm`` redeclares ``types_de_donnees`` (a postgres ``ArrayField``
# of choices) as a checkbox multi-select; wire it here rather than on the model
# to avoid a models <-> forms circular import (same pattern as libretto).
Dossier.base_form_class = DossierWagtailForm


ACTION_CONVERT_TO_STATIC = 'dossiers.convert_to_static'
ACTION_CONVERT_TO_DYNAMIC = 'dossiers.convert_to_dynamic'


@hooks.register('register_log_actions')
def register_conversion_log_actions(actions):
    actions.register_action(
        ACTION_CONVERT_TO_STATIC, _('Converti en dossier statique'),
        _('Dossier converti en dossier statique'))
    actions.register_action(
        ACTION_CONVERT_TO_DYNAMIC, _('Reconverti en dossier dynamique'),
        _('Dossier reconverti en dossier dynamique'))


@hooks.register('register_icons')
def register_dossier_icons(icons):
    return icons + [
        'wagtailfontawesomesvg/solid/folder-open.svg',
    ]


def get_changeable_dossier(user, pk):
    dossier = get_object_or_404(
        scope_to_owner(Dossier.objects.all(), user), pk=pk)
    if not Dossier.snippet_viewset.permission_policy \
            .user_has_permission_for_instance(user, 'change', dossier):
        raise PermissionDenied
    return dossier


class DossierConversionView(WagtailAdminTemplateMixin, View):
    """Confirmation page + action for the static <-> dynamic conversions.

    The behaviour itself lives on ``Dossier``; this handles permissions, the
    confirmation page, the messages and the revision. The revision is made
    here because it needs the user, which the model methods do not know.
    """
    header_icon = 'folder-open'
    # All injected by ``DossierViewSet.get_conversion_view_kwargs()``.
    edit_url_name = None
    index_url_name = None

    def dispatch(self, request, *args, pk=None, **kwargs):
        self.object = self.get_object(pk)
        return super().dispatch(request, *args, **kwargs)

    def get_object(self, pk):
        dossier = get_changeable_dossier(self.request.user, pk)
        if not dossier.active_kinds:
            raise Http404
        return dossier

    def get_edit_url(self):
        return reverse(self.edit_url_name, args=(self.object.pk,))

    def get_breadcrumbs_items(self):
        return self.breadcrumbs_items + [
            {'url': reverse(self.index_url_name),
             'label': capfirst(Dossier._meta.verbose_name_plural)},
            {'url': self.get_edit_url(), 'label': str(self.object)},
            {'url': '', 'label': self.get_page_title()},
        ]

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            object=self.object,
            rows=self.object.conversion_rows(),
            edit_url=self.get_edit_url(),
            **kwargs)

    def get(self, request, *args, **kwargs):
        return self.render_to_response(self.get_context_data())

    def post(self, request, *args, **kwargs):
        # One transaction: a conversion never lands without its revision.
        with transaction.atomic():
            self.convert()
            # ``clean=False``: a legacy dossier may fail validation, and the
            # revision must record the state that was just written anyway.
            revision = self.object.save_revision(
                user=request.user, clean=False)
            log(self.object, self.log_action, user=request.user,
                revision=revision, content_changed=True)
        messages.success(request, self.success_message % self.object)
        return redirect(self.get_edit_url())


class ConvertToStaticView(DossierConversionView):
    page_title = _('Convertir en dossier statique')
    template_name = 'wagtailadmin/dossiers/dossier/convert_to_static.html'
    success_message = _('« %s » a été converti en dossier statique.')
    log_action = ACTION_CONVERT_TO_STATIC

    def get(self, request, *args, **kwargs):
        if self.object.is_fully_static:
            # Reached by URL although the button is hidden: nothing to do.
            messages.info(
                request,
                _('« %s » est déjà un dossier statique.') % self.object)
            return redirect(self.get_edit_url())
        return super().get(request, *args, **kwargs)

    def convert(self):
        self.object.convert_to_static()


class ConvertToDynamicView(DossierConversionView):
    page_title = _('Reconvertir en dossier dynamique')
    template_name = 'wagtailadmin/dossiers/dossier/convert_to_dynamic.html'
    success_message = _('« %s » a été reconverti en dossier dynamique.')
    log_action = ACTION_CONVERT_TO_DYNAMIC

    def convert(self):
        self.object.convert_to_dynamic()


# -- Selections, edited in the chooser modal ----------------------------------
# Each selection (``SELECTION_FIELDS``) has its target model's own chooser,
# opened with ``?dossier=<pk>``: a checkbox per row and a filter on the
# selection. The ticks write nothing. The page keeps them as pending changes
# against the saved state (``pending_add`` / ``pending_remove``: pks, comma
# separated) and sends them on every chooser request, so the rows, their
# checkboxes and the filter show the pending state. Only the conversion views
# below write a selection from here.

def pending_pks(request, name):
    # A garbled list is a stale or hand-made URL: read it as no change.
    try:
        return set(parse_pks(request.GET.get(name)))
    except ValueError:
        return set()


class SelectionCheckboxColumn(BaseColumn):
    cell_template_name = 'wagtailadmin/dossiers/chooser/selection_cell.html'

    def __init__(self, *args, page_saved_pks, pending_add, pending_remove,
                 field_name, **kwargs):
        super().__init__(*args, **kwargs)
        self.page_saved_pks = page_saved_pks
        self.pending_add = pending_add
        self.pending_remove = pending_remove
        self.field_name = field_name

    def get_cell_context_data(self, instance, parent_context):
        pk = instance.pk
        saved = pk in self.page_saved_pks
        return {
            **super().get_cell_context_data(instance, parent_context),
            'saved': saved,
            'checked': (saved or pk in self.pending_add)
                       and pk not in self.pending_remove,
            'field_name': self.field_name,
        }


SELECTION_IN, SELECTION_OUT, SELECTION_ALL = 'in', 'out', 'all'


class SelectionFilterWidget(forms.RadioSelect):
    template_name = 'wagtailadmin/dossiers/chooser/selection_filter.html'
    legend = _('Sélection')

    def __init__(self, *args, **kwargs):
        # On every radio: Wagtail's chooser reloads the results when one changes.
        super().__init__(*args, attrs={'data-chooser-modal-search-filter': True},
                         **kwargs)

    def get_context(self, *args, **kwargs):
        context = super().get_context(*args, **kwargs)
        context['widget']['legend'] = self.legend
        return context

    def format_value(self, value):
        # A request without the parameter is filtered as "all" (see ``filter``).
        return super().format_value(value or SELECTION_ALL)


class SelectionFilterMixin(forms.Form):
    dossier = forms.IntegerField(widget=forms.HiddenInput)
    # Inputs of the search form so that its own reloads carry the pending
    # state; the script keeps their values current.
    pending_add = forms.CharField(required=False, widget=forms.HiddenInput)
    pending_remove = forms.CharField(required=False, widget=forms.HiddenInput)
    # No label: the widget has its own screen-reader legend and a visible label
    # would cost a row of height.
    selection = forms.ChoiceField(
        label='',
        choices=[(SELECTION_ALL, _('Tout')),
                 (SELECTION_IN, _('Dans la sélection')),
                 (SELECTION_OUT, _('Hors de la sélection'))],
        required=False,
        widget=SelectionFilterWidget)

    def __init__(self, *args, saved_pks, pending_add, pending_remove,
                 **kwargs):
        super().__init__(*args, **kwargs)
        self.saved_pks = saved_pks
        self.pending_add = pending_add
        self.pending_remove = pending_remove

    def filter(self, objects):
        # Before the search, which returns results rather than a queryset.
        choice = self.cleaned_data.get('selection') or SELECTION_ALL
        # In the selection once the pending changes are applied: saved or
        # added, and not removed.
        in_saved_or_added = (Q(pk__in=self.saved_pks)
                             | Q(pk__in=self.pending_add))
        if choice == SELECTION_IN:
            objects = objects.filter(in_saved_or_added).exclude(
                pk__in=self.pending_remove)
        elif choice == SELECTION_OUT:
            objects = objects.filter(
                ~in_saved_or_added | Q(pk__in=self.pending_remove))
        return super().filter(objects)


class SelectionChooserMixin:
    field_name = None  # Set by ``register_selection_choosers``.

    def get(self, request):
        self.dossier = get_changeable_dossier(
            request.user, request.GET.get('dossier'))
        self.target_field = Dossier.selection_target_field(self.field_name)
        self.rows = self.dossier.selection_rows(self.field_name)
        self.pending_add = pending_pks(request, 'pending_add')
        self.pending_remove = pending_pks(request, 'pending_remove')
        return super().get(request)

    def get_filter_form(self):
        FilterForm = type('SelectionFilterForm', (
            SelectionFilterMixin, self.get_filter_form_class()), {})
        return FilterForm(
            self.request.GET,
            saved_pks=self.rows.values(self.target_field),
            pending_add=self.pending_add,
            pending_remove=self.pending_remove)

    def get_results_page(self, request):
        page = super().get_results_page(request)
        self.page_saved_pks = set(self.rows.filter(**{
            f'{self.target_field}__in': [obj.pk for obj in page],
        }).values_list(f'{self.target_field}_id', flat=True))
        return page

    @property
    def title_column(self):
        # In single-choice mode Wagtail's title is a link that "chooses" the
        # object and closes the modal. Here it is a label for the row's
        # checkbox (`dossier-selection-<pk>`), so a click ticks the row.
        return TitleColumn('title', label=_('Title'), accessor=str,
                           label_prefix='dossier-selection')

    @property
    def columns(self):
        return [
            SelectionCheckboxColumn(
                'selection', label=_('Sélection'), width='1%',
                page_saved_pks=self.page_saved_pks,
                pending_add=self.pending_add,
                pending_remove=self.pending_remove,
                field_name=self.field_name),
            *super().columns,
        ]


@hooks.register('register_admin_viewset')
def register_selection_choosers():
    viewsets = []
    for field_name in SELECTION_FIELDS:
        model = Dossier._meta.get_field(field_name).related_model
        snippet_viewset = model.snippet_viewset
        base = snippet_viewset.chooser_viewset_class
        name = model.__name__
        choose_view_class = type(
            f'{name}SelectionChooseView',
            (SelectionChooserMixin, base.choose_view_class),
            {'field_name': field_name})
        choose_results_view_class = type(
            f'{name}SelectionChooseResultsView',
            (SelectionChooserMixin, base.choose_results_view_class),
            {'field_name': field_name})
        viewset_class = type(f'{name}SelectionChooserViewSet', (base,), {
            'preserve_url_parameters': [*base.preserve_url_parameters,
                                        'dossier'],
            'choose_view_class': choose_view_class,
            'choose_results_view_class': choose_results_view_class,
        })
        viewsets.append(viewset_class(
            f'dossier_selection_{field_name}', model=model,
            url_prefix=f'dossiers/selection/{field_name}',
            icon=snippet_viewset.icon,
            per_page=snippet_viewset.chooser_per_page))
    return viewsets


class DossierEditView(CommonEditView):
    # Injected by ``DossierViewSet.get_edit_view_kwargs()``.
    convert_static_url_name = None
    convert_dynamic_url_name = None

    def get_header_more_buttons(self):
        buttons = super().get_header_more_buttons()
        dossier = self.object
        if dossier.active_kinds and self.user_has_permission('change'):
            if not dossier.is_fully_static:
                buttons.append(Button(
                    _('Convertir en dossier statique'),
                    url=reverse(self.convert_static_url_name,
                                args=(dossier.pk,)),
                    icon_name='folder-open',
                    priority=20))
            if dossier.has_static_selection:
                buttons.append(Button(
                    _('Reconvertir en dossier dynamique'),
                    url=reverse(self.convert_dynamic_url_name,
                                args=(dossier.pk,)),
                    icon_name='folder-open',
                    priority=25))
        return sorted(buttons)


class CategorieDeDossiersViewSet(PublishedViewSet):
    model = CategorieDeDossiers
    icon = 'folder-open'
    list_display = ['nom', 'position', *PublishedViewSet.list_display]


class DossierViewSet(PublishedViewSet):
    model = Dossier
    icon = 'folder-open'
    edit_view_class = DossierEditView
    list_display = ['__str__', 'categorie', *PublishedViewSet.list_display]

    def get_conversion_view_kwargs(self):
        return {
            'edit_url_name': self.get_url_name('edit'),
            'index_url_name': self.get_url_name('list'),
        }

    def get_edit_view_kwargs(self, **kwargs):
        return super().get_edit_view_kwargs(
            convert_static_url_name=self.get_url_name('convert_static'),
            convert_dynamic_url_name=self.get_url_name('convert_dynamic'),
            **kwargs,
        )

    def get_urlpatterns(self):
        conversion_kwargs = self.get_conversion_view_kwargs()
        return super().get_urlpatterns() + [
            path('convertir-statique/<int:pk>/',
                 ConvertToStaticView.as_view(**conversion_kwargs),
                 name='convert_static'),
            path('reconvertir-dynamique/<int:pk>/',
                 ConvertToDynamicView.as_view(**conversion_kwargs),
                 name='convert_dynamic'),
        ]


@register_snippet
class DossierViewSetGroup(SnippetViewSetGroup):
    menu_label = _('Dossiers')
    add_to_admin_menu = True
    items = [DossierViewSet, CategorieDeDossiersViewSet]
