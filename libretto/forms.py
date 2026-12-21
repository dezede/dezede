from operator import xor
from urllib.parse import urlencode

from ajax_select import registry
from ajax_select.fields import AutoCompleteSelectMultipleField, \
    AutoCompleteSelectMultipleWidget, AutoCompleteWidget
from crispy_forms.helper import FormHelper
from crispy_forms.layout import Layout, Submit, Field, HTML
from datetime import timedelta

from django.contrib.gis.geos import Point
from django.contrib.postgres.forms import RangeWidget, BaseRangeField
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db.models import Q, ForeignKey
from django.forms import (
    ValidationError, ModelForm, Form, CharField, TextInput, BooleanField,
    FloatField, IntegerField, MultiValueField, MultiWidget, NumberInput,
    Select, ModelChoiceField,
)
from django.forms.models import ModelChoiceIterator
from django.urls import reverse
from django.utils.html import format_html
from django.utils.safestring import mark_safe
from django.utils.translation import gettext_lazy as _
from psycopg.types.range import Int4Range
from wagtail.admin.forms import WagtailAdminModelForm

from common.utils.text import capfirst, str_list_w_last
from .models import (
    Lieu, Oeuvre, Source, Individu, ElementDeProgramme, ElementDeDistribution,
    Ensemble, Saison, Partie)
from .models.oeuvre import Pitch, make_range_include_bounds
from range_slider.fields import RangeSliderField


__all__ = ('IndividuForm', 'EnsembleForm', 'OeuvreForm', 'PartieForm',
           'ElementDeDistributionForm', 'ElementDeProgrammeForm',
           'SourceForm', 'SaisonForm', 'LieuForm', 'EvenementListForm')


class FasterModelChoiceIterator(ModelChoiceIterator):
    _cache = {}

    @classmethod
    def register_cleanup_signal(cls):
        from django.core.signals import request_started

        def clear_model_choice_cache(sender, **kwargs):
            cls._cache = {}

        # Signals hold receivers weakly by default, and this local function
        # would be garbage-collected, so the cache would never clear.
        request_started.connect(clear_model_choice_cache, weak=False)

    def __iter__(self):
        cache_key = str(self.queryset.query)
        if cache_key not in self._cache:
            self._cache[cache_key] = [
                choice for choice in super().__iter__()
            ]
        return iter(self._cache[cache_key])


class FasterModelChoiceField(ModelChoiceField):
    iterator = FasterModelChoiceIterator


def formfield_for_dbfield(db_field, **kwargs):
    if isinstance(db_field, ForeignKey):
        kwargs['form_class'] = FasterModelChoiceField
    return db_field.formfield(**kwargs)


class AjaxAutocompleteInput(TextInput):
    """
    Text input whose free-text suggestions are fetched over AJAX as you type.

    Replaces the legacy ajax_select autocompletion (which relied on the Django
    admin's jQuery stack and lookup URLs) with a dependency-free widget usable
    in the Wagtail admin. It renders the input plus an initially-empty HTML5
    ``<datalist>``; ``admin_autocomplete.js`` (loaded globally via the
    ``insert_global_admin_js`` hook) listens for input and fills the datalist
    from ``libretto_charfield_autocomplete``, so only the top matches for the
    typed prefix are ever loaded — suited to high-cardinality fields too.
    """
    def __init__(self, model_label, field_name, attrs=None):
        self.model_label = model_label
        self.field_name = field_name
        super().__init__(attrs)

    def render(self, name, value, attrs=None, renderer=None):
        list_id = '%s__datalist' % name
        url = reverse('libretto_charfield_autocomplete') + '?' + urlencode(
            {'model': self.model_label, 'field': self.field_name})
        attrs = {
            **(attrs or {}),
            'list': list_id,
            'autocomplete': 'off',
            'data-autocomplete-url': url,
        }
        input_html = super().render(name, value, attrs, renderer)
        return input_html + format_html('<datalist id="{}"></datalist>', list_id)


class ConstrainedModelForm(WagtailAdminModelForm):
    REQUIRED_BY = ()
    INCOMPATIBLES = ()
    # CharFields offering previously-entered values via AJAX autocompletion.
    AUTOCOMPLETE_FIELDS = ()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        model_label = self._meta.model._meta.label_lower
        for fieldname in self.AUTOCOMPLETE_FIELDS:
            field = self.fields.get(fieldname)
            if field is not None:
                field.widget = AjaxAutocompleteInput(
                    model_label, fieldname, attrs=field.widget.attrs)

    def get_field_verbose(self, fieldname):
        return capfirst(
            self._meta.model._meta.get_field(fieldname).verbose_name)

    def clean(self):
        data = super(ConstrainedModelForm, self).clean()

        for required_fieldnames, fieldnames in self.REQUIRED_BY:
            for required_fieldname in required_fieldnames:
                verbose_required = self.get_field_verbose(required_fieldname)
                for fieldname in fieldnames:
                    verbose = self.get_field_verbose(fieldname)
                    if data.get(fieldname) and not data.get(required_fieldname):
                        msg = _('« %(field)s » ne peut être saisi '
                                'sans « %(required)s ».') % {
                            'field': verbose,
                            'required': verbose_required}
                        for k in (fieldname, required_fieldname):
                            self.add_error(k, msg)

        for fieldnames in self.INCOMPATIBLES:
            if all(data.get(fieldname) for fieldname in fieldnames):
                for fieldname in fieldnames:
                    verbose = self.get_field_verbose(fieldname)
                    other_fields = [_('« %s »') % self.get_field_verbose(k)
                                    for k in fieldnames if k != fieldname]
                    msg = _('« %(field)s » ne peut être saisi '
                            'avec %(other_fields)s.') % {
                        'field': verbose,
                        'other_fields': str_list_w_last(other_fields)}
                    self.add_error(fieldname, msg)

        return data


class IndividuForm(ConstrainedModelForm):
    REQUIRED_BY = (
        (('naissance_date',), ('naissance_date_approx',)),
        (('deces_date',), ('deces_date_approx',)),
    )
    AUTOCOMPLETE_FIELDS = ('prenoms',)

    class Meta(ConstrainedModelForm.Meta):
        model = Individu
        exclude = ()

    def clean_designation(self):
        # Anticipe si la désignation donnera un résultat nul.
        data = self.cleaned_data
        designation = data['designation']
        if designation == 'P' and not data['pseudonyme'] \
            or designation == 'B' and not data['nom_naissance'] \
                or designation == 'F' and not data['prenoms']:
            raise ValidationError(_('Il manque des données pour pouvoir '
                                    'choisir cette désignation.'))
        return designation


class EnsembleForm(ModelForm):
    class Meta(object):
        model = Ensemble
        exclude = ()
        widgets = {
            'particule_nom':
                AutoCompleteWidget('ensemble__particule_nom',
                                   attrs={'style': 'width: 50px;'})
        }
        formfield_callback = formfield_for_dbfield


class PartieForm(ConstrainedModelForm):
    def clean(self):
        data = super(PartieForm, self).clean()

        type = data.get('type')

        if data.get('oeuvre') and type == Partie.INSTRUMENT:
            self.add_error(
                'oeuvre',
                _('« Œuvre » ne peut être saisi que pour les rôles.'))

        if data.get('professions') and type == Partie.ROLE:
            self.add_error(
                'professions',
                _('« Professions » ne peut être saisi '
                  'que pour les instruments.'))

        return data

    class Meta(ConstrainedModelForm.Meta):
        model = Partie
        exclude = ()


class PitchWidget(MultiWidget):
    def __init__(self, *args, **kwargs):
        choices = [('', '---------')] + [
            (str(n), s) for n, s in enumerate(Pitch.OCTAVE_NOTES)
        ]
        widgets = [
            Select(choices=choices),
            NumberInput(attrs={'placeholder': _('octave')}),
        ]
        super().__init__(*args, widgets=widgets, **kwargs)

    def decompress(self, value):
        if not isinstance(value, int):
            return '', None
        return Pitch.database_to_form_values(value)


PITCH_HELP_TEXT = _(
    '<strong>Do 4 est le do central d’un piano</strong>. '
    'Suivent ré 4, mi 4… Jusqu’à si 4 (cf. '
    '<a href="https://en.wikipedia.org/wiki/Scientific_pitch_notation" '
    'target="_blank"><strong>notation scientifique internationale</strong></a>).'
    '<br /><strong>Attention :</strong> nous n’utilisons pas la notation '
    'française (do 3).'
)


class PitchField(MultiValueField):
    widget = PitchWidget

    def __init__(self, **kwargs):
        fields = [
            IntegerField(validators=[
                MinValueValidator(0),
                MaxValueValidator(Pitch.OCTAVE_LENGTH - 1),
            ]),
            IntegerField(validators=[
                MinValueValidator(-5),
                MaxValueValidator(15),
            ]),
        ]
        super().__init__(fields, **kwargs, help_text=mark_safe(PITCH_HELP_TEXT))

    def compress(self, data_list):
        try:
            note, octave = data_list
        except ValueError:
            return None

        empty_values = self.empty_values
        if note in empty_values:
            if octave in empty_values:
                return None
            raise ValidationError(_('Il manque la note.'))
        if octave in empty_values:
            raise ValidationError(_('Il manque le numéro d’octave.'))
        return Pitch.form_to_database_value(note, octave)


class AmbitusWidget(RangeWidget):
    template_name = 'admin/ambitus_widget.html'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, base_widget=PitchWidget(), **kwargs)

    def decompress(self, value):
        return super().decompress(make_range_include_bounds(value))


class AmbitusField(BaseRangeField):
    base_field = PitchField
    range_type = Int4Range

    def __init__(self, *args, **kwargs):
        # We force pass the widget here, otherwise it is ignored when
        # specified as a class attribute.
        super().__init__(
            *args, widget=AmbitusWidget, help_text=mark_safe(PITCH_HELP_TEXT),
            **kwargs,
        )

    def prepare_value(self, value):
        return super().prepare_value(make_range_include_bounds(value))

    def clean(self, value):
        value = super().clean(value)
        if value and xor(value.upper is None, value.lower is None):
            raise ValidationError(
                _('Veuillez saisir les deux extrémités de l’ambitus.'),
            )
        return value

    def compress(self, values):
        if values and all(v is None for v in values):
            # Both ends empty means no ambitus, not an unbounded range.
            return None
        value = super().compress(values=values)
        if isinstance(value, Int4Range) and not (
            value.lower_inc and value.upper_inc  # bounds are not '[]'
        ):
            # We force the range to be fully inclusive.
            value = Int4Range(
                lower=value.lower, upper=value.upper, bounds='[]',
                empty=value.isempty,
            )
        return value


class OeuvreForm(ConstrainedModelForm):
    REQUIRED_BY = (
        (('titre',), ('prefixe_titre', 'coordination',
                      'prefixe_titre_secondaire', 'titre_secondaire')),
        (('titre_secondaire',), ('prefixe_titre_secondaire',
                                 'coordination')),
        (('coordination',), ('prefixe_titre_secondaire',
                             'titre_secondaire')),
        (('genre',), ('numero', 'coupe')),
        (('extrait_de', 'numero_extrait',
          'type_extrait'), ('numero_extrait', 'type_extrait')),
        (('creation_date',), ('creation_date_approx',)),
    )
    INCOMPATIBLES = (
        ('coupe', 'numero'),
    )
    AUTOCOMPLETE_FIELDS = (
        'prefixe_titre', 'coordination', 'prefixe_titre_secondaire',
        'coupe', 'tempo',
    )

    ambitus = AmbitusField(label=_('ambitus'), required=False)

    def clean(self):
        data = super(OeuvreForm, self).clean()

        # Ensures title look like "Le Tartuffe, ou l’Imposteur.".
        data['prefixe_titre'] = capfirst(data.get('prefixe_titre', ''))
        data['titre'] = capfirst(data.get('titre', ''))
        data['prefixe_titre_secondaire'] = data.get(
            'prefixe_titre_secondaire', '').lower()
        data['titre_secondaire'] = capfirst(data.get('titre_secondaire', ''))

        type_extrait = data.get('type_extrait')
        type_extrait_affiche = (
            type_extrait and type_extrait not in Oeuvre.TYPES_EXTRAIT_CACHES)

        if type_extrait_affiche:
            for fieldname in ('genre', 'tempo'):
                if data.get(fieldname):
                    msg = _('« %s » ne peut être saisi avec ce type '
                            'd’extrait.') % self.get_field_verbose(fieldname)
                    self.add_error(fieldname, msg)
                    self.add_error('type_extrait', msg)
        elif not (data.get('titre') or data.get('genre') or data.get('tempo')):
            msg = _('Un titre, un genre ou un tempo '
                    'doit au moins être précisé.')
            self.add_error('titre', msg)
            self.add_error('genre', msg)
            self.add_error('tempo', msg)

        if data.get('creation_type') is None and any(
            data.get(k) for k in (
                    'creation_date', 'creation_date_approx',
                    'creation_heure', 'creation_heure_approx',
                    'creation_lieu', 'creation_lieu_approx')):
            self.add_error('creation_type',
                           _('« Type de création » doit être rempli '
                             'lorsqu’on remplit la création.'))

        return data

    class Meta(ConstrainedModelForm.Meta):
        model = Oeuvre
        exclude = ()


class ElementDeDistributionForm(ConstrainedModelForm):
    INCOMPATIBLES = (
        ('individu', 'ensemble'),
        ('partie', 'profession'),
    )

    class Meta(ConstrainedModelForm.Meta):
        model = ElementDeDistribution
        exclude = ()

    def clean(self):
        data = super(ElementDeDistributionForm, self).clean()

        if not (data.get('individu') or data.get('ensemble')):
            msg = _('Vous devez remplir « Individu » ou « Ensemble ».')
            self.add_error('individu', msg)
            self.add_error('ensemble', msg)
        if data.get('partie', '') != '' \
                and data.get('profession') \
                and data['profession'].parties.exists():
            self.add_error(
                'profession',
                _('Au moins un rôle ou instrument est lié à cette profession. '
                  'Remplissez donc « Rôle ou instrument » à la place.'))

        return data


class ElementDeProgrammeForm(ConstrainedModelForm):
    INCOMPATIBLES = (('oeuvre', 'autre'),)

    class Meta(ConstrainedModelForm.Meta):
        model = ElementDeProgramme
        exclude = ()
        # FIXME: Rendre fonctionnel ce qui suit.
        # widgets = {
        #     b'autre': AutoCompleteWidget('elementdeprogramme__autre',
        #                                  attrs={'style': 'width: 600px;'}),
        # }


class SourceForm(ConstrainedModelForm):
    REQUIRED_BY = (
        (('date',), ('date_approx',)),
        (('lieu_conservation', 'cote'), ('lieu_conservation', 'cote')),
    )
    AUTOCOMPLETE_FIELDS = ('titre', 'lieu_conservation')

    class Meta(ConstrainedModelForm.Meta):
        model = Source
        exclude = ()

    def clean(self):
        data = super(SourceForm, self).clean()

        if not (
            (data.get('parent') and data.get('position')) or data.get('titre')
            or (data.get('lieu_conservation') and data.get('cote'))
        ):
            msg = _('Vous devez remplir « Titre » ou '
                    '« Lieu de conservation » et « Cote » '
                    'ou « Parent » et « Position ».')
            for field in (
                'parent', 'position', 'titre', 'lieu_conservation', 'cote'
            ):
                if not data.get(field):
                    self.add_error(field, msg)

        return data


class SaisonForm(WagtailAdminModelForm):
    class Meta(WagtailAdminModelForm.Meta):
        model = Saison
        exclude = ()

    def clean(self):
        data = super(SaisonForm, self).clean()

        debut = data.get('debut')
        fin = data.get('fin')
        ensemble = data.get('ensemble')
        lieu = data.get('lieu')

        if not ((ensemble is None) ^ (lieu is None)):
            raise ValidationError(
                _('Vous devez remplir « Ensemble » '
                  'ou « Lieu ou Institution »'))

        if debut and fin:
            if debut > fin:
                raise ValidationError(_('La fin ne peut précéder le début.'))
            elif fin - debut > timedelta(365):
                raise ValidationError(
                    _('La durée d’une saison ne peut excéder un an.'))

        if not (debut and fin):
            return data

        overlapping_seasons = Saison.objects.exclude(
            pk=self.instance.pk
        ).filter(
            Q(debut__range=(debut, fin)) | Q(fin__range=(debut, fin))
            | Q(debut__lt=debut, fin__gt=fin),
            ensemble=ensemble, lieu=lieu)
        if overlapping_seasons.exists():
            raise ValidationError(
                _('Une saison existe déjà sur cette période pour « %s ».')
                % (ensemble or lieu))
        return data


class VisibleAutoCompleteSelectMultipleWidget(
        AutoCompleteSelectMultipleWidget):
    # `LookupChannel.get_objects` has no request, so the selected objects are
    # filtered here, or an unpublished name would be written into the page.
    request = None

    def render(self, name, value, *args, **kwargs):
        if value:
            model = registry.get(self.channel).model
            value = list(model._default_manager.filter(
                pk__in=[v for v in value if str(v).isdigit()]
            ).published(self.request))
        return super().render(name, value, *args, **kwargs)


class VisibleAutoCompleteSelectMultipleField(AutoCompleteSelectMultipleField):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.widget = VisibleAutoCompleteSelectMultipleWidget(
            channel=self.channel, help_text=self.widget.help_text,
            show_help_text=self.widget.show_help_text,
            plugin_options=self.widget.plugin_options)


class EvenementListForm(Form):
    q = CharField(label=_('Recherche libre'), required=False)
    dates = RangeSliderField(required=False)
    par_saison = BooleanField(required=False, initial=False)
    lieu = VisibleAutoCompleteSelectMultipleField(
        'lieu', label=_('Lieu'), required=False, help_text='')
    oeuvre = VisibleAutoCompleteSelectMultipleField(
        'oeuvre', required=False, label=_('Œuvre'), help_text='')
    individu = VisibleAutoCompleteSelectMultipleField(
        'individu', required=False, label=_('Individu'), help_text='')
    ensemble = VisibleAutoCompleteSelectMultipleField(
        'ensemble', required=False, label=_('Ensemble'), help_text='')

    def __init__(self, *args, **kwargs):
        saison_select = """
            <div class="form-group btn-group btn-group-justified" data-toggle="buttons">
              <label class="radio-inline btn btn-default{%% if not by_season %%} active{%% endif %%}">
                <input name="par_saison" type="radio" autocomplete="off" disabled />
                %s
              </label>
              <label class="radio-inline btn btn-default{%% if by_season %%} active{%% endif %%}">
                <input name="par_saison", type="radio"
                autocomplete="off" value="True" {%% if by_season %%}checked {%% endif %%}/>
                %s
              </label>
            </div>
            """ % (_('Par année civile'), _('Par saison'))

        queryset = kwargs.pop('queryset')
        request = kwargs.pop('request', None)

        self.helper = FormHelper()
        self.helper.form_method = 'GET'
        self.helper.form_class = 'well well-sm'
        self.helper.layout = Layout(
            Field('q', css_class='input-lg'),
            HTML('<hr/>'),
            'dates',
            HTML(saison_select),
            HTML('<hr/>'),
            'lieu', 'oeuvre', 'individu', 'ensemble',
            HTML('<hr/>'),
            Submit('', _('Filtrer'), css_class='btn-lg btn-block',
                   data_loading_text=_('Chargement…')),
        )

        super(EvenementListForm, self).__init__(*args, **kwargs)

        for field in self.fields.values():
            if isinstance(field.widget,
                          VisibleAutoCompleteSelectMultipleWidget):
                field.widget.request = request
            field.widget.attrs['placeholder'] = (field.label or '') + '…'
            field.label = ''

        self.fields['dates'].widget.queryset = queryset


class LieuForm(WagtailAdminModelForm):
    latitude = FloatField(
        min_value=-90, max_value=90, required=False, label=_('latitude'))
    longitude = FloatField(
        min_value=-180, max_value=180, required=False, label=_('longitude'))

    class Meta(WagtailAdminModelForm.Meta):
        model = Lieu
        exclude = []

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        geometry = self.initial.get('geometry', None)
        if isinstance(geometry, Point):
            self.initial['longitude'], self.initial['latitude'] = \
                geometry.tuple

    def clean(self):
        data = super().clean()
        latitude = data.get('latitude')
        longitude = data.get('longitude')
        geometry = data.get('geometry')
        geometry_changed = geometry != self.initial.get('geometry')
        latlon_changed = (latitude != self.initial.get('latitude')
                          or longitude != self.initial.get('longitude'))
        if latitude and longitude and latlon_changed \
                and (not geometry or not geometry_changed):
            data['geometry'] = Point(longitude, latitude)
        return data
