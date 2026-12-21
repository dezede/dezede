from django.apps import apps
from django.contrib.auth.models import AbstractUser, UserManager
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.core.validators import MaxLengthValidator
from django.db.models import (
    BooleanField, TextField, URLField,
    CharField, ForeignKey, PositiveIntegerField, ImageField, CASCADE)
from django.db.models import ProtectedError
from django.db.models.signals import class_prepared, pre_delete
from django.dispatch import receiver
from django.urls import reverse
from django.utils.translation import gettext, gettext_lazy as _
from tree.fields import PathField
from tree.models import TreeModelMixin
from wagtail.api.conf import APIField
from wagtail.search.index import AutocompleteField, Indexed, SearchField

from common.utils.html import href, sc
from common.utils.text import str_list_w_last
from libretto.models.base import (
    AutoriteModel, CommonTreeManager, CommonTreeQuerySet, )

#
# Hack to monkey patch the user model
#


LAST_NAME_MAX_LENGTH = 75


@receiver(class_prepared)
def longer_last_name(sender, *args, **kwargs):
    if sender.__name__ == 'HierarchicUser' \
            and sender.__module__ == 'accounts.models':
        last_name = sender._meta.get_field('last_name')
        last_name.max_length = LAST_NAME_MAX_LENGTH
        assert len(last_name.validators) == 1
        last_name.validators = [MaxLengthValidator(LAST_NAME_MAX_LENGTH)]


#
# Regular modelisation
#


class HierarchicUserQuerySet(CommonTreeQuerySet):
    def html(self, tags=True):
        return str_list_w_last([u.html(tags=tags) for u in self])


class HierarchicUserManager(CommonTreeManager, UserManager):
    queryset_class = HierarchicUserQuerySet

    def html(self, tags=True):
        return self.get_queryset().html(tags=tags)


def _get_valid_modelnames_func(autorites_only=True):
    def is_valid(model):
        b = hasattr(model, 'link')
        if autorites_only:
            return b and AutoriteModel in model.__bases__
        return b

    class ValidModelNames:
        # The migration autodetector compares this with the tuple stored in
        # migrations; without it, every run proposes a new AlterField.
        def __eq__(self, other):
            try:
                return tuple(self) == tuple(other)
            except TypeError:
                return NotImplemented

        __hash__ = object.__hash__

        def __iter__(self):
            # Sorted, because set order changes on every start and would make
            # makemigrations propose a new AlterField each time.
            models = frozenset(apps.get_models())
            yield from sorted(model.__name__.lower() for model in models if
                              is_valid(model))
    return ValidModelNames()


class HierarchicUser(Indexed, TreeModelMixin, AbstractUser):
    show_email = BooleanField(_('afficher l’email'), default=False)
    website = URLField(_('site internet'), blank=True)
    website_verbose = CharField(
        _('nom affiché du site internet'), max_length=50, blank=True)

    legal_person = BooleanField(
        _('personne morale'), default=False,
        help_text=_('Cochez si vous êtes une institution ou un ensemble.'))
    content_type = ForeignKey(
        ContentType, blank=True, null=True,
        limit_choices_to={'model__in': _get_valid_modelnames_func()},
        verbose_name=_('type d’autorité associée'), on_delete=CASCADE)
    related_object_id = PositiveIntegerField(_('identifiant de l’autorité associée'),
                                     blank=True, null=True)
    content_object = GenericForeignKey(fk_field='related_object_id')

    mentor = ForeignKey(
        'self', null=True, blank=True, related_name='disciples',
        verbose_name=_('responsable scientifique'),
        limit_choices_to={
            'willing_to_be_mentor': True, 'is_active': True, 'is_staff': True},
        on_delete=CASCADE)
    path = PathField(
        order_by=['last_name', 'first_name', 'username'],
        parent_field_name='mentor',
        db_index=True,
    )
    willing_to_be_mentor = BooleanField(
        _('Veut être responsable scientifique'), default=False)

    avatar = ImageField(_('photographie d’identité'), upload_to='avatars/',
                        blank=True, null=True)

    presentation = TextField(
        _('présentation'), blank=True, validators=[MaxLengthValidator(5000)])
    fonctions = TextField(_('fonctions au sein de l’équipe'), blank=True,
                          validators=[MaxLengthValidator(200)])
    literature = TextField(_('publications'), blank=True)

    objects = HierarchicUserManager()

    search_fields = [
        SearchField('title', boost=10),
        SearchField('username'),
        SearchField('email'),
        AutocompleteField('title'),
        AutocompleteField('username'),
        AutocompleteField('email'),
    ]
    api_fields = [
        APIField('username'),
        APIField('first_name'),
        APIField('last_name'),
    ]

    class Meta:
        ordering = ['last_name', 'first_name']
        verbose_name = _('utilisateur')
        verbose_name_plural = _('utilisateurs')
        indexes = PathField.get_indexes('user', 'path')

    def __str__(self, tags=False):
        return self.html(tags=False)

    def title(self) -> str:  # For IndexEntry.title_norm.
        return str(self)

    def get_full_name(self, tags=False, reverse=False):
        full_name = f'{sc(self.last_name, tags=tags)} {self.first_name}' if (
            reverse
        ) else (
            f'{self.first_name} {sc(self.last_name, tags=tags)}'
        )
        return full_name.strip()

    def html(self, tags=True, reverse=False):
        txt = self.get_full_name(tags=tags, reverse=reverse) or (
            self.get_username()
        )
        return href(self.get_absolute_url(), txt, tags=tags)

    def link(self, tags=True):
        return self.html(tags=tags)

    def get_absolute_url(self):
        return reverse('user_profile', args=(self.username,))

    def website_link(self):
        return href(self.website, self.website_verbose or self.website,
                    new_tab=True)

    def email_link(self):
        return href(f'mailto:{self.email}', self.email)

    # Users pick their own groups at signup and can self-activate by e-mail,
    # so permissions only count once a mentor's grant has set is_staff.
    def has_perm(self, perm, obj=None):
        if self.is_active and self.is_superuser:
            return True
        if not self.is_staff:
            return False
        # Wagtail admin access follows is_staff, which the mentor's grant sets,
        # so Wagtail's "Can access Wagtail admin" checkbox has no effect.
        # TODO: once the Django admin is gone, give access_admin in the
        # mentor's grant (plus a data migration for current staff) and drop
        # this rule.
        if self.is_active and perm == 'wagtailadmin.access_admin':
            return True
        return super().has_perm(perm, obj)

    def has_module_perms(self, app_label):
        if self.is_active and self.is_superuser:
            return True
        if not self.is_staff:
            return False
        return super().has_module_perms(app_label)

    def dossiers_edites(self):
        return apps.get_model('dossiers.Dossier').objects.filter(
            editeurs_scientifiques=self
        ).exclude(parent__editeurs_scientifiques=self)


def pages_orphaned_by_deleting(users):
    """Pages owned by these users or by anyone deleted along with them."""
    from wagtail.models import Page

    # `mentor` is the tree parent and CASCADE: deleting a mentor deletes
    # all their disciples, at any depth.
    pks = set()
    for user in users:
        pks.update(
            user.get_descendants(include_self=True).values_list('pk', flat=True))
    return Page.objects.filter(owner__in=pks)


# Wagtail's Page.owner is SET_NULL, which would silently orphan the pages.
# A signal covers every deletion path, cascades included.
@receiver(pre_delete, sender=HierarchicUser)
def protect_page_owners(sender, instance, **kwargs):
    from wagtail.models import Page

    pages = Page.objects.filter(owner=instance)
    if pages.exists():
        raise ProtectedError(
            gettext('Impossible de supprimer cet utilisateur : il est '
                    'propriétaire de pages. Attribuez-les d’abord à un autre '
                    'utilisateur.'),
            list(pages))
