import datetime
import json
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db.models import (
    Model, CharField, ForeignKey, ManyToManyField, PROTECT, URLField,
    CASCADE, PositiveSmallIntegerField, FileField, BooleanField, DateField,
    TextField, Q, PositiveIntegerField, OuterRef, Exists, Index
)
from django.urls import reverse
from django.utils.functional import cached_property
from django.utils.html import format_html, strip_tags
from django.utils.safestring import mark_safe
from django.utils.translation import gettext, gettext_lazy as _
from easy_thumbnails.alias import aliases
from easy_thumbnails.files import get_thumbnailer
from modelcluster.models import ClusterableModel, ParentalKey
from tinymce.models import HTMLField
from tinymce.widgets import TinyMCE
from wagtail.search.index import AutocompleteField, Indexed, RelatedFields, SearchField
from wagtail.admin.panels import FieldPanel, FieldRowPanel, InlinePanel, MultiFieldPanel, MultipleChooserPanel

from dezede.utils import html_field_value_to_text
from libretto.constants import SOURCE_RELATED_SEARCH_FIELDS
from libretto.panels import ChildrenLinksPanel

from .base import (
    CommonModel, AutoriteModel, LOWER_MSG, PLURAL_MSG, calc_pluriel,
    SlugModel, PublishedManager, PublishedQuerySet, SpaceTimeFields,
    NumberCharField, RevisionModel,
)

from common.utils.base import OrderedDefaultDict
from common.utils.file import FileAnalyzer
from common.utils.html import cite, href, small, hlp
from common.utils.text import ex, str_list
from typography.models import TypographicModel


__all__ = (
    'TypeDeSource', 'Source', 'Audio', 'Video',
    'SourceEvenement', 'SourceOeuvre', 'SourceIndividu', 'SourceEnsemble',
    'SourceLieu', 'SourcePartie'
)


class TypeDeSource(Indexed, RevisionModel, CommonModel, SlugModel):
    nom = CharField(_('nom'), max_length=200, help_text=LOWER_MSG, unique=True,
                    db_index=True)
    nom_pluriel = CharField(_('nom (au pluriel)'), max_length=230, blank=True,
                            db_index=True, help_text=PLURAL_MSG)
    # TODO: Ajouter un classement et changer ordering en conséquence.

    search_fields = [
        SearchField('title', boost=10),
        SearchField('nom_pluriel', boost=10),
        AutocompleteField('title'),
        AutocompleteField('nom_pluriel'),
    ]

    class Meta(CommonModel.Meta):
        verbose_name = _('type de source')
        verbose_name_plural = _('types de source')
        ordering = ('slug',)

    def pluriel(self):
        return calc_pluriel(self)

    def __str__(self):
        return self.nom


class SourceQuerySet(PublishedQuerySet):
    def order_by_date(self):
        return self.order_by('date')

    def group_by_type(self):
        sources = OrderedDefaultDict()
        for source in self:
            sources[source.type].append(source)
        return sources.items()

    def prefetch(self):
        return self.select_related('type', 'parent').annotate(
            has_children_images=Exists(self.model.objects.filter(
                parent=OuterRef('pk'), type_fichier=FileAnalyzer.IMAGE
            )),
        ).only(
            'titre', 'numero', 'folio', 'page', 'lieu_conservation',
            'cote', 'url', 'transcription', 'date', 'date_approx',
            'type__nom', 'type__nom_pluriel', 'fichier', 'type_fichier',
            'parent',
        )

    def with_video(self):
        return self.filter(type_fichier=FileAnalyzer.VIDEO)

    def with_audio(self):
        return self.filter(type_fichier=FileAnalyzer.AUDIO)

    def with_image(self):
        return self.filter(type_fichier=FileAnalyzer.IMAGE)

    def with_other(self):
        return self.filter(type_fichier=FileAnalyzer.OTHER)

    def with_text(self):
        return self.exclude(transcription='')

    def with_link(self):
        return self.exclude(url='')

    def with_data_type(self, data_type):
        if data_type == Source.VIDEO:
            return self.with_video()
        if data_type == Source.AUDIO:
            return self.with_audio()
        if data_type == Source.IMAGE:
            return self.with_image()
        if data_type == Source.OTHER:
            return self.with_other()
        if data_type == Source.TEXT:
            return self.with_text()
        if data_type == Source.LINK:
            return self.with_link()
        raise ValueError('Unknown data type.')


class SourceManager(PublishedManager):
    queryset_class = SourceQuerySet

    def group_by_type(self):
        return self.get_queryset().group_by_type()

    def prefetch(self):
        return self.get_queryset().prefetch()

    def with_video(self):
        return self.get_queryset().with_video()

    def with_audio(self):
        return self.get_queryset().with_audio()

    def with_image(self):
        return self.get_queryset().with_image()

    def with_other(self):
        return self.get_queryset().with_other()

    def with_text(self):
        return self.get_queryset().with_text()

    def with_link(self):
        return self.get_queryset().with_link()

    def with_data_type(self, data_type):
        return self.get_queryset().with_data_type(data_type)


class Source(Indexed, ClusterableModel, AutoriteModel):
    parent = ForeignKey(
        'self', related_name='children', verbose_name=_('parent'),
        null=True, blank=True, on_delete=CASCADE,
        help_text=_(
            'À remplir par exemple si la source est une page d’un recueil '
            'déjà existant ou un tome d’une série.'
        ),
    )
    position = PositiveIntegerField(
        _('position'), null=True, blank=True,
        help_text=_('Position au sein de son parent.')
    )
    est_promu = BooleanField(_('est dans la bibliothèque'), default=False, db_index=True)

    type = ForeignKey('TypeDeSource', related_name='sources',
                      help_text=ex(_('compte rendu')), verbose_name=_('type'),
                      on_delete=PROTECT)
    titre = CharField(_('titre'), max_length=200, blank=True, db_index=True,
                      help_text=ex(_('Journal de Rouen')))
    legende = CharField(_('légende'), max_length=600, blank=True,
                        help_text=_('Recommandée pour les images.'))

    ancrage = SpaceTimeFields(has_heure=False, has_lieu=False)
    numero = NumberCharField(
        _('numéro'), max_length=50, blank=True, db_index=True,
        help_text=_('Sans « № ». Exemple : « 52 »'),
    )
    folio = CharField(_('folio'), max_length=15, blank=True,
                      help_text=_('Sans « f. ». Exemple : « 3 ».'))
    page = CharField(_('page'), max_length=15, blank=True, db_index=True,
                     help_text=_('Sans « p. ». Exemple : « 3 »'))
    lieu_conservation = CharField(_('lieu de conservation'), max_length=75,
                                  blank=True, db_index=True)
    cote = CharField(_('cote'), max_length=60, blank=True, db_index=True)
    url = URLField(_('URL'), blank=True,
                   help_text=_('Uniquement un permalien extérieur à Dezède.'))

    transcription = HTMLField(
        _('transcription'), blank=True,
        help_text=mark_safe(_('Recopier la source ou un extrait en suivant les règles '
                    'définies dans '  # FIXME: Don’t hardcode the URL.
                    '<a href="/examens/source">le didacticiel.</a>')),
    )

    fichier = FileField(_('fichier'), upload_to='files/', blank=True)
    TYPES = (
        (FileAnalyzer.OTHER, _('autre')),
        (FileAnalyzer.IMAGE, _('image')),
        (FileAnalyzer.AUDIO, _('audio')),
        (FileAnalyzer.VIDEO, _('vidéo')),
    )
    type_fichier = PositiveSmallIntegerField(
        choices=TYPES, null=True, blank=True, editable=False, db_index=True,
    )
    telechargement_autorise = BooleanField(
        _('téléchargement autorisé'), default=True,
    )

    evenements = ManyToManyField(
        'Evenement', through='SourceEvenement', related_name='sources',
        verbose_name=_('événements'))
    oeuvres = ManyToManyField('Oeuvre', through='SourceOeuvre',
                              related_name='sources', verbose_name=_('œuvres'))
    individus = ManyToManyField(
        'Individu', through='SourceIndividu', related_name='sources',
        verbose_name=_('individus'))
    ensembles = ManyToManyField(
        'Ensemble', through='SourceEnsemble', related_name='sources',
        verbose_name=_('ensembles'))
    lieux = ManyToManyField('Lieu', through='SourceLieu',
                            related_name='sources', verbose_name=_('lieux'))
    parties = ManyToManyField(
        'Partie', through='SourcePartie', related_name='sources',
        verbose_name=_('sources'))

    #
    # Dossier
    #

    # Métadonnées
    editeurs_scientifiques = ManyToManyField(
        settings.AUTH_USER_MODEL, through='SourceUser',
        related_name='sources_editees', blank=True,
        verbose_name=_('éditeurs scientifiques'),
    )
    date_publication = DateField(_('date de publication'),
                                 default=datetime.datetime.now)
    publications = TextField(_('publication(s) associée(s)'), blank=True)
    developpements = TextField(_('développements envisagés'), blank=True)

    # Article
    presentation = TextField(_('présentation'), blank=True)
    contexte = TextField(_('contexte historique'), blank=True)
    sources_et_protocole = TextField(_('sources et protocole'), blank=True)
    bibliographie = TextField(_('bibliographie indicative'), blank=True)

    objects = SourceManager()

    panels = [
        FieldRowPanel(['parent', 'position', 'est_promu']),
        FieldRowPanel(['type', 'titre', 'legende']),
        MultiFieldPanel([
            FieldRowPanel(['date', 'date_approx']),
            FieldRowPanel(['numero', 'page', 'folio']),
            FieldRowPanel(['lieu_conservation', 'cote']),
            'url',
        ]),
        FieldPanel('transcription', classname='collapsed'),
        FieldRowPanel(['fichier', 'telechargement_autorise']),
        InlinePanel('auteurs'),
        MultipleChooserPanel('sourceoeuvre_set', 'oeuvre', heading=_('Œuvres liées')),
        MultipleChooserPanel('sourcepartie_set', 'partie', heading=_('Parties liées')),
        MultipleChooserPanel('sourcelieu_set', 'lieu', heading=_('Lieux liés')),
        MultipleChooserPanel('sourceevenement_set', 'evenement', heading=_('Événements liés')),
        MultipleChooserPanel('sourceensemble_set', 'ensemble', heading=_('Ensembles liés')),
        ChildrenLinksPanel(heading=_('Enfants')),
        MultiFieldPanel([
            MultipleChooserPanel('sourceuser_set', 'user', heading=_('Éditeurs scientifiques')),
            'date_publication',
            FieldPanel('publications', widget=TinyMCE),
            FieldPanel('developpements', widget=TinyMCE),
            FieldPanel('presentation', widget=TinyMCE),
            FieldPanel('contexte', widget=TinyMCE),
            FieldPanel('sources_et_protocole', widget=TinyMCE),
            FieldPanel('bibliographie', widget=TinyMCE),
        ], heading=_('Présentation'), classname='collapsed'),
    ]
    search_fields = [
        RelatedFields('parent', SOURCE_RELATED_SEARCH_FIELDS),
        RelatedFields('type', [
            SearchField('title'),
            SearchField('nom_pluriel'),
            AutocompleteField('title'),
            AutocompleteField('nom_pluriel'),
        ]),
        SearchField('title', boost=10),
        SearchField('transcription_text', boost=0.1),
        SearchField('notes_publiques_text', boost=0.1),
        AutocompleteField('title'),
    ]

    class Meta(AutoriteModel.Meta):
        verbose_name = _('source')
        verbose_name_plural = _('sources')
        ordering = (
            'date', 'titre', 'numero',
            'parent__date', 'parent__titre', 'parent__numero',
            'position', 'page',
            'lieu_conservation', 'cote',
        )
        permissions = (('can_change_status', _('Peut changer l’état')),)
        indexes = [
            Index(fields=['position', 'page']),
        ]

    def __str__(self):
        return strip_tags(self.html(False))

    @property
    def transcription_text(self) -> str:
        return html_field_value_to_text(self.transcription)

    def has_presentation_tab(self):
        def iterator():
            yield self.editeurs_scientifiques.exists()
            yield self.publications
            yield self.developpements
            yield self.presentation
            yield self.contexte
            yield self.sources_et_protocole
            yield self.bibliographie

        return any(iterator())

    def has_index_tab(self):
        def iterator():
            yield self.parent
            yield self.auteurs_html()
            yield self.nested_individus()
            yield self.nested_oeuvres()
            yield self.nested_parties()
            yield self.nested_evenements()
            yield self.nested_ensembles()
            yield self.notes_publiques

        return any(iterator())

    @cached_property
    def specific(self):
        if self.type_fichier == FileAnalyzer.AUDIO:
            return Audio.objects.get(pk=self.pk)
        if self.type_fichier == FileAnalyzer.VIDEO:
            return Video.objects.get(pk=self.pk)
        return self

    def get_absolute_url(self):
        return reverse('source_permanent_detail', args=(self.pk,))

    def get_change_url(self):
        meta = self.specific._meta
        return reverse(
            f'admin:{meta.app_label}_{meta.model_name}_change',
            args=(self.pk,),
        )

    def permalien(self):
        return self.get_absolute_url()

    def link(self):
        return self.html()
    link.short_description = _('Lien')

    def auteurs_html(self, tags=True):
        return self.auteurs.html(tags)

    def no(self):
        return gettext('n° %s') % self.numero

    def f(self):
        return gettext('f. %s') % self.folio

    def p(self):
        return gettext('p. %s') % self.page

    def html(self, tags=True, pretty_title=False, link=True):
        url = None if not tags else self.get_absolute_url()
        conservation = hlp(self.lieu_conservation,
                           gettext('Lieu de conservation'), tags)
        if self.ancrage.date or self.ancrage.date_approx:
            ancrage = hlp(self.ancrage.html(tags, caps=False), gettext('date'))
        else:
            ancrage = None
        if self.cote:
            conservation += f", {hlp(self.cote, 'cote', tags)}"
        if self.titre:
            l = [cite(self.titre, tags)]
            if self.numero:
                l.append(self.no())
            if ancrage is not None:
                l.append(ancrage)
            if self.lieu_conservation:
                l[-1] += f' ({conservation})'
        else:
            l = [conservation]
            if ancrage is not None:
                l.append(ancrage)
        if self.folio:
            l.append(hlp(self.f(), gettext('folio'), tags))
        if self.page:
            l.append(hlp(self.p(), gettext('page'), tags))
        if self.parent is not None:
            l.insert(
                0, self.parent.html(tags=tags, pretty_title=pretty_title,
                                    link=pretty_title)
            )
        l = (l[0], small(str_list(l[1:]), tags=tags)) if pretty_title else l
        out = str_list(l)
        if link:
            return mark_safe(href(url, out, tags))
        return out
    html.short_description = _('rendu HTML')

    def pretty_title(self):
        return self.html(pretty_title=True, link=False)

    def has_events(self):
        if hasattr(self, '_has_events'):
            return self._has_events
        return self.evenements.exists()
    has_events.short_description = _('événements')
    has_events.boolean = True
    has_events.admin_order_field = 'evenements'

    def has_program(self):
        if hasattr(self, '_has_program'):
            return self._has_program
        return self.evenements.with_program().exists()
    has_program.short_description = _('programme')
    has_program.boolean = True

    def is_other(self):
        return self.type_fichier == FileAnalyzer.OTHER

    def is_pdf(self):
        return self.is_other() and self.fichier.name.endswith('.pdf')

    def is_image(self):
        return self.type_fichier == FileAnalyzer.IMAGE

    def is_audio(self):
        return self.type_fichier == FileAnalyzer.AUDIO

    def is_video(self):
        return self.type_fichier == FileAnalyzer.VIDEO

    @cached_property
    def has_children_images(self):
        return self.children.filter(type_fichier=FileAnalyzer.IMAGE).exists()

    def has_images(self):
        return (
            self.type_fichier == FileAnalyzer.IMAGE
            or self.has_children_images
        )

    def has_fichiers(self):
        return (
            self.is_other() or self.is_audio() or self.is_video()
            or self.has_images()
        )

    def children_images(self, limit=None):
        return Source.objects.filter(
            Q(parent=self) | Q(parent__parent=self),
            type_fichier=FileAnalyzer.IMAGE,
        ).order_by('position', 'page')[:limit]

    def images_iterator(self, limit=None):
        if self.is_image():
            yield self
        for child in self.children_images(limit=limit):
            yield child

    @cached_property
    def images(self):
        return list(self.images_iterator())

    @cached_property
    def preview_image(self):
        for image in self.images_iterator(limit=1):
            return image

    @cached_property
    def is_collection(self):
        return Source.objects.filter(parent__parent=self).exists()

    def is_empty(self):
        return not (self.transcription or self.url or self.has_fichiers())

    DATA_TYPES = ('video', 'audio', 'image', 'other', 'text', 'link')
    VIDEO, AUDIO, IMAGE, OTHER, TEXT, LINK = DATA_TYPES

    @property
    def data_types(self):
        data_types = []
        if self.is_video():
            data_types.append(self.VIDEO)
        if self.is_audio():
            data_types.append(self.AUDIO)
        if self.has_images():
            data_types.append(self.IMAGE)
        if self.is_other():
            data_types.append(self.OTHER)
        if self.transcription:
            data_types.append(self.TEXT)
        if self.url:
            data_types.append(self.LINK)
        return data_types

    ICONS = {
        VIDEO: '<i class="fa fa-fw fa-video-camera"></i>',
        AUDIO: '<i class="fa fa-fw fa-volume-up"></i>',
        IMAGE: '<i class="fa fa-fw fa-photo"></i>',
        OTHER: '<i class="fa fa-fw fa-paperclip"></i>',
        TEXT: '<i class="fa fa-fw fa-file-text-o"></i>',
        LINK: '<i class="fa fa-fw fa-external-link"></i>',
    }

    DATA_TYPES_WITH_ICONS = (
        (VIDEO, _('%(icon)s Vidéo') % {'icon': ICONS[VIDEO]}),
        (AUDIO, _('%(icon)s Audio') % {'icon': ICONS[AUDIO]}),
        (IMAGE, _('%(icon)s Image') % {'icon': ICONS[IMAGE]}),
        (OTHER, _('%(icon)s Autre') % {'icon': ICONS[OTHER]}),
        (TEXT, _('%(icon)s Texte') % {'icon': ICONS[TEXT]}),
        (LINK, _('%(icon)s Lien') % {'icon': ICONS[LINK]}),
    )

    @property
    def icons(self):
        return ''.join([self.ICONS[data_type]
                        for data_type in self.data_types])

    def update_media_info(self):
        if self.fichier:
            file_analyzer = FileAnalyzer(self, 'fichier')
            self.type_fichier = file_analyzer.type
        else:
            self.type_fichier = None

    def clean(self):
        super().clean()
        if not getattr(self, 'updated_media_info', False):
            self.update_media_info()
            self.updated_media_info = True
        if self.is_audio() and not isinstance(self, Audio):
            raise ValidationError({
                'fichier': format_html(
                    _('Impossible de mettre un fichier audio dans une source. '
                      '<a href="{url}">Créez un audio</a> à la place.'),
                    url=reverse('wagtailsnippets_libretto_audio:add'),
                ),
            })
        if self.is_video() and not isinstance(self, Video):
            raise ValidationError({
                'fichier': format_html(
                    _('Impossible de mettre un fichier vidéo dans une source. '
                      '<a href="{url}">Créez une vidéo</a> à la place.'),
                    url=reverse('wagtailsnippets_libretto_video:add'),
                ),
            })

    @cached_property
    def first_page(self):
        return self.children.order_by('position').first()

    @cached_property
    def prev_page(self):
        if self.parent is not None and self.position is not None:
            return self.parent.children.exclude(pk=self.pk).filter(
                position__lte=self.position,
            ).order_by('-position').first()

    @cached_property
    def next_page(self):
        if self.parent is not None and self.position is not None:
            return self.parent.children.exclude(pk=self.pk).filter(
                position__gte=self.position,
            ).order_by('position').first()

    @property
    def filename(self):
        return Path(self.fichier.path).name

    @cached_property
    def linked_individus(self):
        return self.individus.distinct()

    @cached_property
    def linked_evenements(self):
        return self.evenements.distinct()

    @cached_property
    def linked_oeuvres(self):
        return self.oeuvres.distinct()

    @cached_property
    def linked_ensembles(self):
        return self.ensembles.distinct()

    @cached_property
    def linked_lieux(self):
        return self.lieux.distinct()

    @cached_property
    def linked_parties(self):
        return self.parties.distinct()

    def get_linked_objects(self):
        return [
            *self.auteurs.all(),
            *self.linked_individus,
            *self.linked_evenements,
            *self.linked_oeuvres,
            *self.linked_ensembles,
            *self.linked_lieux,
            *self.linked_parties,
        ]

    def get_linked_objects_json(self):
        return json.dumps([
            {
                'url': obj.get_absolute_url(), 'label': str(obj),
                'model': obj.class_name().lower(),
            }
            for obj in self.get_linked_objects()
        ])

    def nested_evenements(self):
        return apps.get_model('libretto.Evenement').objects.filter(
            sources__in=self.children.all() | Source.objects.filter(pk=self.pk)
        ).distinct()

    def nested_oeuvres(self):
        return apps.get_model('libretto.Oeuvre').objects.filter(
            sources__in=self.children.all() | Source.objects.filter(pk=self.pk)
        ).distinct()

    def nested_individus(self):
        return apps.get_model('libretto.Individu').objects.filter(
            sources__in=self.children.all() | Source.objects.filter(pk=self.pk)
        ).distinct()

    def nested_ensembles(self):
        return apps.get_model('libretto.Ensemble').objects.filter(
            sources__in=self.children.all() | Source.objects.filter(pk=self.pk)
        ).distinct()

    def nested_lieux(self):
        return apps.get_model('libretto.Lieu').objects.filter(
            sources__in=self.children.all() | Source.objects.filter(pk=self.pk)
        ).distinct()

    def nested_parties(self):
        return apps.get_model('libretto.Partie').objects.filter(
            sources__in=self.children.all() | Source.objects.filter(pk=self.pk)
        ).distinct()

    @property
    def small_thumbnail(self):
        if self.is_image():
            thumbnailer = get_thumbnailer(self.fichier)
            return thumbnailer.get_thumbnail(aliases.get('small')).url

    @property
    def medium_thumbnail_object(self):
        if self.is_image():
            thumbnailer = get_thumbnailer(self.fichier)
            return thumbnailer.get_thumbnail(aliases.get('medium'))

    @property
    def medium_thumbnail(self):
        thumbnail = self.medium_thumbnail_object
        return thumbnail.url if thumbnail is not None else None


class AudioVideoAbstract(Source):
    fichier_ogg = FileField(
        _('fichier (OGG)'), upload_to='files/ogg/', blank=True, editable=False,
    )
    fichier_mpeg = FileField(
        _('fichier (MPEG)'), upload_to='files/mpeg/', blank=True,
        editable=False,
    )
    extrait = FileField(_('extrait'), upload_to='files/extraits/', blank=True)
    extrait_ogg = FileField(
        _('extrait (OGG)'), upload_to='files/extraits/ogg/', blank=True,
        editable=False,
    )
    extrait_mpeg = FileField(
        _('extrait (MPEG)'), upload_to='files/extraits/mpeg/', blank=True,
        editable=False,
    )
    format = CharField(_('format'), max_length=10, blank=True, editable=False)
    format_extrait = CharField(
        _('format de l’extrait'), max_length=10, blank=True, editable=False,
    )
    duree = PositiveSmallIntegerField(
        _('durée (en secondes)'), null=True, blank=True,
        editable=False,
    )
    duree_extrait = PositiveSmallIntegerField(
        _('durée de l’extrait (en secondes)'), null=True, blank=True,
        editable=False,
    )

    type_fichier_attendu = None
    format_ogg_attendu = 'ogg'
    format_mpeg_attendu = 'mpeg'

    class Meta:
        abstract = True

    def update_media_info(self):
        if (
            (self.fichier_ogg and self.fichier_mpeg)
            and (self.extrait_ogg and self.extrait_mpeg)
        ):
            return
        elif not self.fichier and not self.extrait:
            message = _(
                'Vous devez remplir au moins « fichier » ou « extrait ».'
            )
            raise ValidationError({'fichier': message, 'extrait': message})

        if self.fichier:
            file_analyzer = FileAnalyzer(self, 'fichier')
            file_analyzer.validate(expected_type=self.type_fichier_attendu)

            self.format = file_analyzer.format_name
            self.duree = file_analyzer.avprobe_info.duration
            if isinstance(self, Video):
                self.largeur = file_analyzer.avprobe_info.width
                self.hauteur = file_analyzer.avprobe_info.height

            if self.fichier_ogg:
                file_analyzer = FileAnalyzer(self, 'fichier_ogg')
                file_analyzer.validate(
                    expected_type=self.type_fichier_attendu,
                    expected_format=self.format_ogg_attendu,
                )
            if self.fichier_mpeg:
                file_analyzer = FileAnalyzer(self, 'fichier_mpeg')
                file_analyzer.validate(
                    expected_type=self.type_fichier_attendu,
                    expected_format=self.format_mpeg_attendu,
                )

        if self.extrait:
            file_analyzer = FileAnalyzer(self, 'extrait')
            file_analyzer.validate(expected_type=self.type_fichier_attendu)

            self.format_extrait = file_analyzer.format_name
            self.duree_extrait = file_analyzer.avprobe_info.duration
            if isinstance(self, Video):
                self.largeur_extrait = file_analyzer.avprobe_info.width
                self.hauteur_extrait = file_analyzer.avprobe_info.height

            if self.extrait_ogg:
                file_analyzer = FileAnalyzer(self, 'extrait_ogg')
                file_analyzer.validate(
                    expected_type=self.type_fichier_attendu,
                    expected_format=self.format_ogg_attendu,
                )
            if self.extrait_mpeg:
                file_analyzer = FileAnalyzer(self, 'extrait_mpeg')
                file_analyzer.validate(
                    expected_type=self.type_fichier_attendu,
                    expected_format=self.format_mpeg_attendu,
                )

        self.type_fichier = self.type_fichier_attendu


class Audio(AudioVideoAbstract):
    type_fichier_attendu = FileAnalyzer.AUDIO
    format_mpeg_attendu = 'mp3'

    class Meta:
        verbose_name = _('audio')
        verbose_name_plural = _('audios')


class Video(AudioVideoAbstract):
    largeur = PositiveSmallIntegerField(_('largeur'), null=True, blank=True,
                                        editable=False)
    hauteur = PositiveSmallIntegerField(_('hauteur'), null=True, blank=True,
                                        editable=False)
    largeur_extrait = PositiveSmallIntegerField(
        _('largeur de l’extrait'), null=True, blank=True, editable=False,
    )
    hauteur_extrait = PositiveSmallIntegerField(
        _('hauteur de l’extrait'), null=True, blank=True, editable=False,
    )

    type_fichier_attendu = FileAnalyzer.VIDEO
    format_mpeg_attendu = 'mp4'

    class Meta:
        verbose_name = _('vidéo')
        verbose_name_plural = _('vidéos')


class SourceEvenement(TypographicModel):
    source = ParentalKey(Source, related_name='sourceevenement_set',
                        on_delete=CASCADE)
    evenement = ForeignKey('Evenement', verbose_name=_('événement'),
                           related_name='sourceevenement_set',
                           on_delete=CASCADE)

    class Meta(object):
        db_table = 'libretto_source_evenements'
        unique_together = ('source', 'evenement')
        verbose_name = _('événement')
        verbose_name_plural = _('événements')


class SourceOeuvre(TypographicModel):
    source = ParentalKey(Source, related_name='sourceoeuvre_set',
                        on_delete=CASCADE)
    oeuvre = ForeignKey('Oeuvre', verbose_name=_('œuvre'),
                        related_name='sourceoeuvre_set',
                        on_delete=CASCADE)

    class Meta(object):
        db_table = 'libretto_source_oeuvres'
        unique_together = ('source', 'oeuvre')
        verbose_name = _('œuvre')
        verbose_name_plural = _('œuvres')


class SourceIndividu(TypographicModel):
    source = ParentalKey(Source, related_name='sourceindividu_set',
                        on_delete=CASCADE)
    individu = ForeignKey('Individu', verbose_name=_('individu'),
                          related_name='sourceindividu_set',
                          on_delete=CASCADE)

    class Meta(object):
        db_table = 'libretto_source_individus'
        unique_together = ('source', 'individu')
        verbose_name = _('individu')
        verbose_name_plural = _('individus')


class SourceEnsemble(TypographicModel):
    source = ParentalKey(Source, related_name='sourceensemble_set',
                        on_delete=CASCADE)
    ensemble = ForeignKey('Ensemble', verbose_name=_('ensemble'),
                          related_name='sourceensemble_set',
                          on_delete=CASCADE)

    class Meta(object):
        db_table = 'libretto_source_ensembles'
        unique_together = ('source', 'ensemble')
        verbose_name = _('individu')
        verbose_name_plural = _('individus')


class SourceLieu(TypographicModel):
    source = ParentalKey(Source, related_name='sourcelieu_set',
                        on_delete=CASCADE)
    lieu = ForeignKey('Lieu', verbose_name=_('lieu'),
                      related_name='sourcelieu_set',
                      on_delete=CASCADE)

    class Meta(object):
        db_table = 'libretto_source_lieux'
        unique_together = ('source', 'lieu')
        verbose_name = _('lieu')
        verbose_name_plural = _('lieux')


class SourcePartie(TypographicModel):
    source = ParentalKey(Source, related_name='sourcepartie_set',
                        on_delete=CASCADE)
    partie = ForeignKey('Partie', verbose_name=_('rôle ou instrument'),
                        related_name='sourcepartie_set', on_delete=CASCADE)

    class Meta(object):
        db_table = 'libretto_source_parties'
        unique_together = ('source', 'partie')
        verbose_name = _('partie')
        verbose_name_plural = _('parties')


class SourceUser(Model):
    source = ParentalKey('Source', related_name='sourceuser_set', on_delete=CASCADE)
    user = ForeignKey(settings.AUTH_USER_MODEL, related_name='sourceuser_set', on_delete=CASCADE)

    panels = ['user']

    class Meta(object):
        verbose_name = _('user')
        verbose_name_plural = _('users')
        ordering = ('source', 'user')
        unique_together = ('source', 'user')
