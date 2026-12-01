from django import forms
from django.db import transaction
from django.utils.text import capfirst
from django.utils.translation import gettext_lazy as _
from wagtail.admin.forms import WagtailAdminModelForm

from tree.forms import TreeChoiceField

from .models import Dossier, KIND_CHOICES, SELECTION_FIELDS


def parse_pks(value):
    """The distinct integers of a comma-separated string, in order.

    Raises ``ValueError`` on anything else, ``''`` giving an empty list. A pk
    beyond a 32-bit integer is refused: the database would fail on it."""
    pks = {}
    for token in (value or '').split(','):
        token = token.strip()
        if not token:
            continue
        pk = int(token)
        if not 0 <= pk < 2 ** 31:
            raise ValueError(token)
        pks[pk] = None
    return list(pks)


def selection_input_name(action, field_name):
    """Name of the hidden input holding the pending ``action`` (``'add'`` or
    ``'remove'``) pks of a selection."""
    return f'selection_{action}_{field_name}'


class DossierForm(forms.ModelForm):
    # Unlike model fields (whose ``formfield()`` capfirsts the verbose name),
    # an explicitly declared form field shows its label as-is.
    types_de_donnees = forms.MultipleChoiceField(
        choices=KIND_CHOICES, required=False,
        widget=forms.CheckboxSelectMultiple,
        label=capfirst(_('types de données')),
        help_text=_('Types de données présentés par ce dossier.'))

    class Meta(object):
        model = Dossier
        exclude = ()
        field_classes = {
            'parent': TreeChoiceField,
        }

    class Media(object):
        css = {
            'all': ('css/custom_admin.css',),
        }
        js = ('js/dossier_admin.js',)


class DossierWagtailForm(WagtailAdminModelForm):
    types_de_donnees = forms.MultipleChoiceField(
        choices=KIND_CHOICES, required=False,
        widget=forms.CheckboxSelectMultiple,
        label=capfirst(_('types de données')),
        help_text=_('Types de données présentés par ce dossier.'))

    class Meta(WagtailAdminModelForm.Meta):
        model = Dossier
        exclude = ()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Pending changes of the selections, as pks in one hidden input each:
        # a dossier can hold tens of thousands of rows, far more than
        # ``DATA_UPLOAD_MAX_NUMBER_FIELDS`` allows as one input per pk. Only
        # the differences with the saved state are posted, so two editors do
        # not overwrite each other.
        for field_name in SELECTION_FIELDS:
            for action in ('add', 'remove'):
                self.fields[selection_input_name(action, field_name)] = \
                    forms.CharField(required=False, widget=forms.HiddenInput(
                        attrs={'data-dossier-selection-pending': action,
                               'data-field-name': field_name}))

    def _clean_selection_pks(self, action, field_name):
        name = selection_input_name(action, field_name)
        try:
            return parse_pks(self.cleaned_data.get(name))
        except ValueError:
            # A hidden input shows no error, so report it on the form. The bad
            # value is dropped from the re-rendered page: kept, it would make
            # every retry fail.
            self.data = self.data.copy()
            self.data[name] = ''
            self.add_error(None, _(
                'Les changements de la sélection « %(selection)s » n’ont pas '
                'pu être lus. Refaites-les, puis enregistrez de nouveau.'
            ) % {'selection': Dossier._meta.get_field(field_name).verbose_name})
            return []

    def clean(self):
        cleaned_data = super().clean()
        self.selection_changes = {}
        for field_name in SELECTION_FIELDS:
            additions = self._clean_selection_pks('add', field_name)
            removals = self._clean_selection_pks('remove', field_name)
            if additions or removals:
                self.selection_changes[field_name] = (additions, removals)
        return cleaned_data

    def save(self, commit=True):
        with transaction.atomic():
            instance = super().save(commit=commit)
            if commit:
                for field_name, (additions, removals) in \
                        self.selection_changes.items():
                    instance.apply_selection_changes(
                        field_name, additions, removals)
        return instance


SCENARIOS = (
    ('scenario-1', _('1. Événements : répartition chronologique')),
    ('scenario-2', _('2. Événements : répartition géographique')),
    ('scenario-3', _('3. Œuvres : répartition chronologique')),
    ('scenario-4', _('4. Œuvres : répartition géographique')),
    ('scenario-5', _('5. Auteurs : répartition chronologique')),
    ('scenario-6', _('6. Interprètes : répartition chronologique')),
    ('scenario-7', _('7. Auteurs et œuvres : répartition chronologique')),
    ('scenario-8', _('8. Recettes')),
)


class ScenarioForm(forms.Form):
    """ScenarioForm definition."""

    scenario = forms.ChoiceField(
        widget=forms.Select(attrs={'class': 'form-control'}),
        choices=SCENARIOS, required=True)


ScenarioFormSet = forms.formset_factory(ScenarioForm)
