from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from ..models import (
    ElementDeDistribution, ElementDeProgramme, Etat, Evenement, Individu,
)

__all__ = ('EvenementAdminTestCase',)


class EvenementAdminTestCase(TestCase):
    def test_nested_distribution_of_deleted_new_programme(self):
        """Un nouvel élément de programme supprimé ne doit pas empêcher
        l'enregistrement : sa distribution est ignorée."""
        user = get_user_model().objects.create_superuser('su', 's@x.fr', 'pw')
        self.client.force_login(user)
        etat = Etat.objects.create(nom='test', public=True)
        individu = Individu.objects.create(nom='Test', etat=etat)
        evenement = Evenement.objects.create(debut_date='2000-01-01', etat=etat)

        def management(prefix, initial=0, total=0):
            return {
                f'{prefix}-TOTAL_FORMS': total,
                f'{prefix}-INITIAL_FORMS': initial,
                f'{prefix}-MIN_NUM_FORMS': 0,
                f'{prefix}-MAX_NUM_FORMS': 1000,
            }

        data = {
            'debut_date': '2000-01-01',
            'etat': etat.pk,
            **management('distribution'),
            **management('programme', total=1),
            'programme-0-DELETE': 'on',
            'programme-0-autre': 'Quelque chose',
            'programme-0-position': 0,
            'programme-0-evenement': evenement.pk,
            **management('programme-distribution-0', total=1),
            'programme-distribution-0-0-individu': individu.pk,
        }
        response = self.client.post(
            reverse('admin:libretto_evenement_change', args=(evenement.pk,)),
            data)
        self.assertEqual(response.status_code, 302)
        self.assertFalse(ElementDeProgramme.objects.exists())
        self.assertFalse(ElementDeDistribution.objects.exists())
