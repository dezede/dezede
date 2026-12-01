from django import forms
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import path, reverse
from django.utils.translation import gettext_lazy as _
from django.views.decorators.http import require_POST
from django.views.generic import View
from wagtail import hooks
from wagtail.admin.ui.tables import BaseColumn, TitleColumn
from wagtail.admin.views.generic.base import WagtailAdminTemplateMixin
from wagtail.admin.widgets import Button
from wagtail.snippets.models import register_snippet
from wagtail.snippets.views.snippets import SnippetViewSetGroup

from common.utils.text import capfirst
from libretto.wagtail_hooks import (
    CommonEditView, PublishedViewSet, scope_to_owner,
)

from .forms import DossierWagtailForm
from .models import CategorieDeDossiers, Dossier, SELECTION_FIELDS
from .panels import (
    render_selection_totals, selection_count_label, selection_preview,
)


# ``DossierWagtailForm`` redeclares ``types_de_donnees`` (a postgres ``ArrayField``
# of choices) as a checkbox multi-select; wire it here rather than on the model
# to avoid a models <-> forms circular import (same pattern as libretto).
Dossier.base_form_class = DossierWagtailForm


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

    The behaviour itself lives on ``Dossier``; this only handles permissions,
    the confirmation page and the messages.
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
        self.convert()
        messages.success(request, self.success_message % self.object)
        return redirect(self.get_edit_url())


class ConvertToStaticView(DossierConversionView):
    page_title = _('Convertir en dossier statique')
    template_name = 'wagtailadmin/dossiers/dossier/convert_to_static.html'
    success_message = _('« %s » a été converti en dossier statique.')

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

    def convert(self):
        self.object.convert_to_dynamic()


# -- Selections, edited in the chooser modal ----------------------------------
# Each selection (``SELECTION_FIELDS``) has its target model's own chooser,
# opened with ``?dossier=<pk>``: a checkbox per row, ticked when the object is
# in that field of the dossier, and a filter on the selection. Each tick is
# saved at once by ``toggle_selection``, since the modal reloads its rows on
# every page change and would lose pending ticks.

def selection_field(field_name):
    return Dossier._meta.get_field(field_name)


def selection_rows(dossier, field):
    return field.remote_field.through.objects.filter(dossier=dossier)


class SelectionCheckboxColumn(BaseColumn):
    cell_template_name = 'wagtailadmin/dossiers/chooser/selection_cell.html'

    def __init__(self, *args, selected_pks, toggle_url, field_name, **kwargs):
        super().__init__(*args, **kwargs)
        self.selected_pks = selected_pks
        self.toggle_url = toggle_url
        self.field_name = field_name

    def get_cell_context_data(self, instance, parent_context):
        return {
            **super().get_cell_context_data(instance, parent_context),
            'checked': instance.pk in self.selected_pks,
            'toggle_url': self.toggle_url,
            'field_name': self.field_name,
        }


SELECTION_IN, SELECTION_OUT, SELECTION_ALL = 'in', 'out', 'all'


class SelectionToggleWidget(forms.RadioSelect):
    template_name = 'wagtailadmin/dossiers/chooser/selection_toggle.html'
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
        # A request without the parameter is filtered as "in" (see ``filter``).
        return super().format_value(value or SELECTION_IN)


class SelectionFilterMixin(forms.Form):
    dossier = forms.IntegerField(widget=forms.HiddenInput)
    # No label: the widget has its own screen-reader legend and a visible label
    # would cost a row of height.
    selection = forms.ChoiceField(
        label='',
        choices=[(SELECTION_IN, _('Dans la sélection')),
                 (SELECTION_OUT, _('Hors de la sélection')),
                 (SELECTION_ALL, _('Tous'))],
        required=False,
        widget=SelectionToggleWidget)

    def __init__(self, *args, selection_pks, **kwargs):
        super().__init__(*args, **kwargs)
        self.selection_pks = selection_pks

    def filter(self, objects):
        # Before the search, which returns results rather than a queryset.
        choice = self.cleaned_data.get('selection') or SELECTION_IN
        if choice == SELECTION_IN:
            objects = objects.filter(pk__in=self.selection_pks)
        elif choice == SELECTION_OUT:
            objects = objects.exclude(pk__in=self.selection_pks)
        return super().filter(objects)


class SelectionChooserMixin:
    field_name = None  # Set by ``register_selection_choosers``.

    def get(self, request):
        self.dossier = get_changeable_dossier(
            request.user, request.GET.get('dossier'))
        field = selection_field(self.field_name)
        self.target_field = field.m2m_reverse_field_name()
        self.rows = selection_rows(self.dossier, field)
        return super().get(request)

    def get_filter_form(self):
        FilterForm = type('SelectionFilterForm', (
            SelectionFilterMixin, self.get_filter_form_class()), {})
        return FilterForm(self.request.GET, selection_pks=self.rows.values(
            self.target_field))

    def get_results_page(self, request):
        page = super().get_results_page(request)
        self.selected_pks = set(self.rows.filter(**{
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
                selected_pks=self.selected_pks,
                field_name=self.field_name,
                toggle_url=reverse(
                    'wagtailsnippets_dossiers_dossier:selection_toggle',
                    args=(self.dossier.pk, self.field_name))),
            *super().columns,
        ]


@require_POST
def toggle_selection(request, pk, field_name):
    if field_name not in SELECTION_FIELDS:
        raise Http404
    dossier = get_changeable_dossier(request.user, pk)
    field = selection_field(field_name)
    through = field.remote_field.through
    target_field = field.m2m_reverse_field_name()
    rows = selection_rows(dossier, field)
    target_model = field.related_model
    try:
        target = target_model._default_manager.get(
            pk=request.POST.get('target'))
    except (target_model.DoesNotExist, ValueError, ValidationError):
        return JsonResponse({'error': _('Élément introuvable.')}, status=400)
    if request.POST.get('checked') == '1':
        through.objects.get_or_create(dossier=dossier,
                                      **{target_field: target})
    else:
        rows.filter(**{target_field: target}).delete()
    preview, more = selection_preview(dossier, field_name)
    return JsonResponse({
        'count_label': selection_count_label(rows.count()),
        'preview': preview,
        'more': more,
        'totals_html': render_selection_totals(dossier),
    })


@hooks.register('register_admin_viewset')
def register_selection_choosers():
    viewsets = []
    for field_name in SELECTION_FIELDS:
        model = selection_field(field_name).related_model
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
            path('selection/<int:pk>/<str:field_name>/',
                 toggle_selection, name='selection_toggle'),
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
