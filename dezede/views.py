import datetime
import json
from collections import OrderedDict
from functools import cached_property
from mimetypes import guess_type

from django.apps import apps
from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.contrib.sitemaps import Sitemap
from django.contrib.staticfiles.storage import staticfiles_storage
from django.contrib.syndication.views import Feed
from django.core.exceptions import FieldDoesNotExist
from django.db.models import (
    BooleanField, Exists, ForeignKey, OuterRef, Prefetch, Q, QuerySet,
)
from django.http import HttpResponse
from django.utils.feedgenerator import DefaultFeed, Enclosure
from django.utils.html import strip_tags
from django.utils.translation import gettext_lazy as _
from django.views.generic import ListView, TemplateView
from wagtail.admin.ui.tables import (
    BaseColumn, BooleanColumn, Column, UserColumn,
)
from wagtail.images.models import Image as WagtailImage
from wagtail.models import Page
from wagtail.query import PageQuerySet
from wagtail.search.backends import get_search_backend
from wagtail.search.backends.base import EmptySearchResults
from wagtail.search.models import IndexEntry
from wagtail.snippets.views.snippets import IndexView

from common.utils.html import sanitize_html
from common.utils.text import capfirst
from dossiers.models import CategorieDeDossiers, Dossier
from libretto.models import (
    Oeuvre, Lieu, Individu, Source, Evenement, Ensemble, Profession, Partie,
)
from libretto.models.base import PublishedModel, PublishedQuerySet
from typography.utils import replace
from .models import Diapositive, IndexEntryExtension


# Taken from https://gist.github.com/justinfx/3095246
def cache_generics(queryset):
    generics = {}
    for item in queryset:
        if item.related_object_id is not None:
            generics.setdefault(item.content_type_id, set()).add(item.related_object_id)

    content_types = ContentType.objects.in_bulk(generics.keys())

    relations = {}
    for ct, fk_list in generics.items():
        ct_model = content_types[ct].model_class()
        relations[ct] = ct_model.objects.in_bulk(list(fk_list))

    for item in queryset:
        try:
            cached_val = relations[item.content_type_id][item.related_object_id]
        except KeyError:
            cached_val = None
        setattr(item, '_content_object_cache', cached_val)


class HomeView(ListView):
    model = Diapositive
    template_name = 'home.html'

    def get_queryset(self):
        qs = super(HomeView, self).get_queryset().published(self.request)
        # Each slide asks for three renditions: load them with the image.
        qs = qs.select_related('image').prefetch_related(Prefetch(
            'image__renditions',
            queryset=WagtailImage.get_rendition_model().objects.all(),
            to_attr='prefetched_renditions'))
        cache_generics(qs)
        return qs


def filter_visible_entries(qs, user):
    if user.is_superuser:
        return qs
    visible = Q(public=True)
    if user.is_authenticated:
        visible |= Q(owner_pk=user.pk)
    # A subquery, not a join on `extension`: filtering through the join makes
    # PostgreSQL scan the whole extension table when a term has many matches.
    return qs.filter(Exists(
        IndexEntryExtension.objects.filter(
            visible, index_entry_ptr_id=OuterRef('pk'))))


class SearchView(ListView):
    model = IndexEntry
    template_name = 'search/search.html'
    content_models = [
        Dossier, Ensemble, Individu, Lieu, Oeuvre, Profession, Partie, Source, Evenement,
    ]

    def get_model_choices(self):
        return [
            {
                'model': model,
                'value': model._meta.label,
                'label': model._meta.verbose_name_plural,
            } for model in self.content_models]

    def get_queryset(self):
        self.q = replace(self.request.GET.get('q', ''))
        self.selected_models = self.request.GET.getlist('models', [])
        s = get_search_backend()
        qs = IndexEntry.objects.all()
        filtered_models = [model for model in self.content_models]
        if self.selected_models:
            filtered_models = [
                model for model in filtered_models
                if model._meta.label in self.selected_models
            ]
        qs = qs.filter(content_type__in=[
            ContentType.objects.get_for_model(model)
            for model in filtered_models
        ])
        qs = self.filter_visible(qs)
        if self.q:
            results = s.search(self.q, qs)
            if isinstance(results, EmptySearchResults):
                return qs.none()
            return results.get_queryset()
        return qs

    def filter_visible(self, qs):
        return filter_visible_entries(qs, self.request.user)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            query=self.q,
            model_choices=self.get_model_choices(),
            selected_models=self.selected_models,
        )
        return context


def result_iterator(qs: QuerySet):
    results = list(qs)

    if results:
        for result in results:
            if isinstance(result, IndexEntry):
                yield result.content_object
            else:
                yield result


def autocomplete_search(request, q, model=None, max_results=5):
    q = replace(q)
    s = get_search_backend()

    if model is None:
        model = IndexEntry

    qs = model.objects.all()
    if isinstance(qs, PublishedQuerySet):
        qs = qs.published(request)
    elif isinstance(qs, PageQuerySet):
        qs = qs.live()
    elif qs.model is IndexEntry:
        # Pages are left out: their index entries carry no visibility until
        # a reindex, and nothing there filters drafts.
        # `only` keeps the rows narrow: the ranking sort otherwise carries each
        # entry's whole body and spills to disk on common terms.
        qs = filter_visible_entries(
            qs.filter(
                content_type__in=[
                    ContentType.objects.get_for_model(m) for m in apps.get_models()
                    if issubclass(m, PublishedModel) and m not in {Diapositive, Dossier, CategorieDeDossiers}
                ]
            ),
            request.user,
        ).only('content_type', 'object_id')

    qs = s.autocomplete(q, qs).annotate_score('_score').get_queryset()

    return list(result_iterator(qs[:max_results]))


def autocomplete(request):
    q = request.GET.get('q', '')
    model = None
    if 'model' in request.GET:
        try:
            model = apps.get_model('libretto', request.GET['model'])
        except LookupError:
            return HttpResponse('Invalid “model” argument.', status=400)
    suggestions = autocomplete_search(request, q, model=model) if q else []
    suggestions = [
        OrderedDict((
            ('id', s.pk),
            ('str', (s.title() if hasattr(s, 'title') and callable(s.title)
                     else str(s))),
            ('url', s.url if isinstance(s, Page) else s.get_absolute_url()))) for s in suggestions
        if s is not None]
    data = json.dumps(suggestions)
    return HttpResponse(data, content_type='application/json')


class BibliographieView(TemplateView):
    template_name = 'pages/bibliographie.html'

    def get_context_data(self, **kwargs):
        context = super(BibliographieView, self).get_context_data(**kwargs)
        context.update(
            oeuvres=Oeuvre.objects.all(),
            individus=Individu.objects.all(),
            lieux=Lieu.objects.all(),
        )
        return context


class ImageRssFeedGenerator(DefaultFeed):
    def add_root_elements(self, handler):
        super(ImageRssFeedGenerator, self).add_root_elements(handler)
        handler.startElement('image', {})
        handler.addQuickElement('url', self.feed['image_url'])
        handler.addQuickElement('title', self.feed['title'])
        handler.addQuickElement('link', self.feed['link'])
        handler.endElement('image')


class RssFeed(Feed):
    feed_type = ImageRssFeedGenerator
    title = 'Dezède'
    link = ''
    description = _(
        'Derniers travaux importants de chronologie des spectacles.'
    )

    def get_feed(self, obj, request):
        self.request = request
        return super().get_feed(obj, request)

    def get_absolute_url(self, relative_url):
        return self.request.build_absolute_uri(relative_url)

    def items(self):
        return Diapositive.objects.published()

    def item_title(self, item):
        return strip_tags(item.title) + ' ' + strip_tags(item.subtitle)

    def item_description(self, item: Diapositive):
        if isinstance(item.content_object, Dossier):
            return sanitize_html(
                item.content_object.presentation, include_links=False,
            )

    def item_link(self, item: Diapositive):
        return item.content_object.get_absolute_url()

    def item_pubdate(self, item: Diapositive):
        if isinstance(item.content_object, Dossier):
            return datetime.datetime.combine(
                item.content_object.date_publication,
                datetime.time.min,
            )

    def item_enclosures(self, item: Diapositive):
        rendition = item.rendition_lg()
        return [
            Enclosure(
                self.get_absolute_url(rendition.url),
                str(rendition.file.size),
                guess_type(rendition.url)[0],
            )
        ]

    def feed_extra_kwargs(self, obj):
        return {
            'image_url': self.get_absolute_url(
                staticfiles_storage.url('images/logo-large.png')
            ),
        }


class GlobalSitemap(Sitemap):
    changefreq = 'monthly'

    def get_queryset(self, model):
        queryset = model.objects.published()
        model = queryset.model
        if model in (Individu, Ensemble, Profession):
            if model is Profession:
                queryset = queryset.filter(parent__isnull=True)
            return queryset.filter(
                Q(elements_de_distribution__isnull=False)
                | Q(auteurs__isnull=False)
            )
        if model is Oeuvre:
            return queryset.filter(
                Q(extrait_de__isnull=True)
                & Q(elements_de_programme__isnull=False)
                | Q(sources__isnull=False),
            )
        if model is Lieu:
            return queryset.filter(evenement_debut_set__isnull=False)
        if model is Partie:
            return queryset.filter(
                elements_de_distribution__isnull=False, parent__isnull=True,
            )
        if model is Source:
            return queryset.filter(parent__isnull=True)
        return queryset

    def items(self):
        items = []
        for model in (
                Dossier, Individu, Ensemble, Oeuvre,
                Lieu, Profession, Partie, Source, Evenement,
        ):
            queryset = self.get_queryset(model)
            items.extend(queryset.distinct().only('pk'))
        return items

    def location(self, obj):
        return obj.permalien()

    def priority(self, obj):
        if isinstance(obj, Dossier):
            return 1.0
        if isinstance(obj, (Individu, Ensemble)):
            return 0.7
        if isinstance(obj, Profession):
            return 0.2
        if isinstance(obj, (Source, Evenement, Partie)):
            return 0.1
        return 0.5


class CommonIndexView(IndexView):
    """
    Wagtail snippet ``IndexView`` that prettifies auto-generated columns:
    boolean methods become tick/cross icons, user foreign keys become
    ``UserColumn``s, and labels/sort keys follow the model field metadata.
    """
    def improve_column(self, column: BaseColumn):
        if column.__class__ != Column:
            return column

        attr = getattr(self.model, column.name)
        if callable(attr) and getattr(attr, 'boolean', False):
            return BooleanColumn(
                column.name,
                label=capfirst(getattr(attr, 'short_description', column.name)),
                sort_key=getattr(attr, 'admin_order_field', None),
            )

        try:
            field = self.model._meta.get_field(column.name)
        except FieldDoesNotExist:
            return column

        label = capfirst(field.verbose_name)

        if isinstance(field, BooleanField):
            return BooleanColumn(
                column.name,
                label=label,
                sort_key=column.name,
            )

        if isinstance(field, ForeignKey) and field.related_model is get_user_model():
            return UserColumn(column.name, label=label, sort_key=column.name)

        return column

    @cached_property
    def columns(self):
        return [self.improve_column(col) for col in super().columns]
