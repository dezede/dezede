from django.template.defaultfilters import filesizeformat
from rest_framework.fields import ReadOnlyField, SerializerMethodField
from rest_framework.relations import (
    HyperlinkedIdentityField, StringRelatedField, PrimaryKeyRelatedField
)
from rest_framework.serializers import (
    HyperlinkedModelSerializer, ModelSerializer,
)

from libretto.api.rest.serializer_fields import SpaceTimeSerializer

from ...admin_urls import get_admin_urls
from ...models import *


class CommonSerializer(ModelSerializer):
    str = ReadOnlyField(source='__str__')
    change_url = SerializerMethodField()
    delete_url = SerializerMethodField()
    can_add = SerializerMethodField()
    can_change = SerializerMethodField()
    can_delete = SerializerMethodField()

    def _admin_urls(self, obj):
        # Four fields ask for them, and each answer costs queries.
        cache = self.__dict__.setdefault('_admin_urls_by_object', {})
        key = (obj._meta.label, obj.pk)
        if key not in cache:
            cache[key] = get_admin_urls(self.context['request'].user, obj)
        return cache[key]

    def _absolute_admin_url(self, url):
        if url is None:
            return None
        return self.context['request'].build_absolute_uri(url)

    def get_change_url(self, obj):
        return self._absolute_admin_url(self._admin_urls(obj)[0])

    def get_delete_url(self, obj):
        return self._absolute_admin_url(self._admin_urls(obj)[1])

    def has_perm(self, permission, obj):
        return self.context['request'].user.has_perm(permission, obj=obj)

    def get_can_add(self, obj):
        return self.has_perm(
            f'libretto.add_{obj._meta.model_name}', obj,
        )

    def get_can_change(self, obj):
        return self._admin_urls(obj)[0] is not None

    def get_can_delete(self, obj):
        return self._admin_urls(obj)[1] is not None


class IndividuSerializer(HyperlinkedModelSerializer):
    str = ReadOnlyField(source='__str__')
    html = ReadOnlyField()
    naissance = SpaceTimeSerializer()
    deces = SpaceTimeSerializer()
    professions = PrimaryKeyRelatedField(many=True, read_only=True)
    front_url = HyperlinkedIdentityField(view_name='individu_detail',
                                         lookup_field='slug')

    class Meta(object):
        model = Individu
        fields = (
            'id', 'isni', 'str', 'html', 'nom', 'prenoms',
            'naissance', 'deces',
            'professions', 'parents',
            'front_url', 'url'
        )


class EnsembleSerializer(HyperlinkedModelSerializer):
    str = ReadOnlyField(source='__str__')
    html = ReadOnlyField()
    type = StringRelatedField()
    front_url = HyperlinkedIdentityField(view_name='ensemble_detail',
                                         lookup_field='slug')

    class Meta(object):
        model = Ensemble
        fields = (
            'id', 'isni', 'str', 'html', 'type', 'front_url', 'url'
        )


class LieuSerializer(HyperlinkedModelSerializer):
    str = ReadOnlyField(source='__str__')
    nature = StringRelatedField()
    front_url = HyperlinkedIdentityField(view_name='lieu_detail',
                                         lookup_field='slug')

    class Meta(object):
        model = Lieu
        fields = (
            'id', 'str', 'nom', 'nature', 'parent', 'front_url', 'url'
        )


class OeuvreSerializer(HyperlinkedModelSerializer):
    str = ReadOnlyField(source='__str__')
    titre_significatif = ReadOnlyField(source='get_titre_significatif')
    titre_non_significatif = ReadOnlyField(source='get_titre_non_significatif')
    description = ReadOnlyField(source='get_description')
    genre = StringRelatedField()
    auteurs = PrimaryKeyRelatedField(many=True, read_only=True)
    creation = SpaceTimeSerializer()
    front_url = HyperlinkedIdentityField(view_name='oeuvre_detail',
                                         lookup_field='slug')

    class Meta(object):
        model = Oeuvre
        fields = (
            'id', 'str', 'extrait_de', 'indeterminee',
            'titre_significatif', 'titre_non_significatif', 'description',
            'genre', 'auteurs', 'creation',
            'front_url', 'url'
        )


class SourceSerializer(CommonSerializer):
    auteurs = PrimaryKeyRelatedField(many=True, read_only=True)
    children = SerializerMethodField()
    small_thumbnail = SerializerMethodField()
    medium_thumbnail = SerializerMethodField()
    front_url = HyperlinkedIdentityField(view_name='source_permanent_detail',
                                         lookup_field='pk')
    taille_fichier = SerializerMethodField()
    has_images = ReadOnlyField()

    class Meta:
        model = Source
        exclude = ['notes_privees', 'latest_revision']

    def get_children(self, obj):
        return list(
            obj.children.order_by('position').values_list('pk', flat=True)
        )

    def get_small_thumbnail(self, obj):
        return self.context['request'].build_absolute_uri(obj.small_thumbnail)

    def get_medium_thumbnail(self, obj):
        return self.context['request'].build_absolute_uri(obj.medium_thumbnail)

    def get_taille_fichier(self, obj):
        try:
            size = obj.fichier.size
        except (ValueError, FileNotFoundError):
            size = 0
        return filesizeformat(size)


class AuteurSerializer(ModelSerializer):
    class Meta:
        model = Auteur
        exclude = []


class ProfessionSerializer(CommonSerializer):
    html = ReadOnlyField(source='short_html')
    front_url = HyperlinkedIdentityField(
        view_name='profession_permanent_detail', lookup_field='pk',
    )

    class Meta:
        model = Profession
        exclude = ['notes_privees', 'latest_revision']


class EvenementSerializer(CommonSerializer):
    front_url = HyperlinkedIdentityField(
        view_name='evenement_pk', lookup_field='pk',
    )

    class Meta:
        model = Evenement
        exclude = ['notes_privees', 'latest_revision']


class PartieSerializer(CommonSerializer):
    front_url = HyperlinkedIdentityField(view_name='partie_detail',
                                         lookup_field='slug')

    class Meta:
        model = Partie
        exclude = ['notes_privees', 'latest_revision']
