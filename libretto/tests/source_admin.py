from datetime import date

from django.contrib.admin.sites import AdminSite
from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase

from ..admin import SourceAdmin, SourceEvenementInline
from ..models import *

__all__ = ('SourceAdminTestCase',)


class SourceAdminTestCase(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser(
            'super', 's@x.fr', 'pw')
        etat = Etat.objects.create(nom='test public', public=True)
        nature = NatureDeLieu.objects.create(nom='nature test')
        lieu = Lieu.objects.create(nom='Lieu test', nature=nature, etat=etat)
        self.evenement = Evenement.objects.create(
            debut_date=date(2000, 1, 1), debut_lieu=lieu, etat=etat)
        self.source = Source.objects.create(
            type=TypeDeSource.objects.create(nom='type test'),
            titre='Source test', etat=etat)
        self.admin = SourceAdmin(Source, AdminSite())
        self.request = RequestFactory().post('/')
        self.request.user = self.user

    def _formset(self):
        formset_cls = SourceEvenementInline(
            Source, AdminSite()).get_formset(self.request, self.source)
        return formset_cls({
            'sourceevenement_set-TOTAL_FORMS': '1',
            'sourceevenement_set-INITIAL_FORMS': '0',
            'sourceevenement_set-MIN_NUM_FORMS': '0',
            'sourceevenement_set-MAX_NUM_FORMS': '1000',
            'sourceevenement_set-0-id': '',
            'sourceevenement_set-0-source': str(self.source.pk),
            'sourceevenement_set-0-evenement': str(self.evenement.pk),
        }, instance=self.source, prefix='sourceevenement_set')

    def test_concurrent_double_submit(self):
        # Both requests validate before either one saves.
        formsets = [self._formset(), self._formset()]
        for formset in formsets:
            self.assertTrue(formset.is_valid())
        for formset in formsets:
            self.admin.save_formset(self.request, None, formset, True)
        self.assertEqual(SourceEvenement.objects.count(), 1)
