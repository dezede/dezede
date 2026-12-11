from decimal import Decimal

from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db.models import (
    CharField, FloatField, DecimalField, BooleanField, ForeignKey, Model, OneToOneField,
    PositiveIntegerField, PositiveSmallIntegerField, Max, CASCADE, PROTECT)
from django.utils.functional import classproperty
from django.utils.safestring import mark_safe
from django.utils.translation import gettext_lazy as _
from wagtail.admin.panels import FieldPanel, FieldRowPanel, MultiFieldPanel
from wagtail.search.index import AutocompleteField, Indexed, SearchField
from accounts.models import _get_valid_modelnames_func
from libretto.models.base import PublishedModel, RevisionModel
from .constants import LINKABLE_MODELS


def get_default_position():
    max_pos = Diapositive.objects.aggregate(max_pos=Max('position'))['max_pos']
    if max_pos is None:
        return 0
    return max_pos + 1


class Diapositive(Indexed, RevisionModel, PublishedModel):
    # TODO: Pouvoir paramétrer :
    #       couleur de fond, placement vertical, largeur du texte.
    # TODO: Ajuster automatiquement h1, h2, h3, ou h4 en fonction
    #       du nombre de caractères du titre court.

    # Objet lié
    content_type = ForeignKey(
        ContentType, limit_choices_to={
            'model__in': _get_valid_modelnames_func(autorites_only=False)},
        verbose_name=_('type d’objet lié'), on_delete=CASCADE)
    related_object_id = PositiveIntegerField(_('identifiant de l’objet lié'))
    content_object = GenericForeignKey(fk_field='related_object_id')
    content_object.short_description = _('objet lié')
    # Contenu
    title = CharField(_('titre'), max_length=70)
    subtitle = CharField(_('sous-titre'), max_length=100, blank=True)
    ALIGNEMENT_CHOICES = (
        ('text-left', _('Gauche')),
        ('text-center', _('Centre')),
        ('text-right', _('Droite')),
    )
    text_align = CharField(_('alignement du texte'), max_length=11,
                           choices=ALIGNEMENT_CHOICES, default='text-left')
    text_background = BooleanField(
        _('cadre derrière le texte'), default=False,
        help_text=_('Ajoute un cadre semi-transparent derrière le texte '
                    'pour faciliter la lecture.'))
    image = ForeignKey(
        'wagtailimages.Image', on_delete=PROTECT, related_name='+',
        verbose_name=_('image'),
        help_text=_('Le cadrage se règle avec la zone d’intérêt, sur la page '
                    'de modification de l’image elle-même.'))
    IMAGE_WIDTH_CHOICES = (
        ('full', _('Toute la diapositive')),
        ('half', _('Moitié de la diapositive')),
    )
    image_width = CharField(
        _('largeur de l’image'), max_length=4, choices=IMAGE_WIDTH_CHOICES,
        default='full')
    image_align = CharField(_('alignement de l’image'), max_length=11,
                            choices=ALIGNEMENT_CHOICES, default='text-right')
    OPACITIES = [(Decimal(str(k)), v) for k, v in (
        (1.0, _('Opaque')),
        (0.9, _('90 %')),
        (0.8, _('80 %')),
        (0.7, _('70 %')),
        (0.6, _('60 %')),
        (0.5, _('50 %')),
        (0.4, _('40 %')),
        (0.3, _('30 %')),
        (0.2, _('20 %')),
        (0.1, _('10 %')),
    )]
    opacity = DecimalField(_('opacité'), max_digits=2, decimal_places=1,
                           default=0.6, choices=OPACITIES)
    position = PositiveSmallIntegerField(
        _('position'), default=get_default_position)

    panels = [
        MultiFieldPanel([
            'content_type', *(FieldPanel(name) for name in LINKABLE_MODELS),
        ], heading=_('Objet lié'), help_text=_(
            'La diapositive renverra à l’objet que vous devez choisir de '
            'lier ici.')),
        MultiFieldPanel([
            'title', 'subtitle',
            FieldRowPanel(['text_align', 'text_background']),
        ], heading=_('Texte')),
        MultiFieldPanel([
            'image',
            FieldRowPanel(['image_width', 'image_align', 'opacity']),
        ], heading=_('Arrière-plan')),
        'position',
    ]

    @classproperty
    def base_form_class(cls):
        # Imported here: the form file needs every model, which are not all
        # loaded when this one is.
        from .forms import DiapositiveForm
        return DiapositiveForm

    search_fields = [
        SearchField('title', boost=10),
        SearchField('subtitle', boost=2),
        AutocompleteField('title'),
        AutocompleteField('subtitle'),
    ]

    SLIDER_LG_WIDTH = 1140
    SLIDER_MD_WIDTH = 940
    SLIDER_SM_WIDTH = 720
    SLIDER_HEIGHT = 450

    class Meta(PublishedModel.Meta):
        verbose_name = _('diapositive')
        verbose_name_plural = _('diapositives')
        ordering = ('position',)

    def __str__(self):
        return self.title

    def rendition(self, slider_width):
        width = slider_width // 2 if self.image_width == 'half' else slider_width
        return self.image.get_rendition(f'fill-{width}x{self.SLIDER_HEIGHT}-c100')

    def rendition_lg(self):
        return self.rendition(self.SLIDER_LG_WIDTH)

    def rendition_md(self):
        return self.rendition(self.SLIDER_MD_WIDTH)

    def rendition_sm(self):
        return self.rendition(self.SLIDER_SM_WIDTH)

    def thumbnail(self):
        rendition = self.image.get_rendition('max-150x150')
        return mark_safe(
            f'<img src="{rendition.url}" '
            f'style="width: {rendition.width}px; '
            f'height: {rendition.height}px;" />'
        )
    thumbnail.short_description = _('miniature')


class IndexEntryExtension(Model):
    index_entry_ptr = OneToOneField('wagtailsearch.IndexEntry', related_name='extension', on_delete=CASCADE, primary_key=True)
    boost = FloatField(default=1.0)
    # Copied from the indexed object so that searching IndexEntry can hide
    # what the user may not see. Closed by default: an entry whose visibility
    # was never computed stays hidden.
    public = BooleanField(default=False)
    owner_pk = PositiveIntegerField(null=True, blank=True)
