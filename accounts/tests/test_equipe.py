from django.test import TestCase
from django.urls import reverse

from ..models import HierarchicUser
from ..views import (
    ComiteEditorialeView, ComiteScientifiqueView, ContributeursView,
    EquipeDeveloppementView, PartenairesView, ProprietairesView)


class EquipePagesTestCase(TestCase):
    views = {
        'comite_editorial': ComiteEditorialeView,
        'comite_scientifique': ComiteScientifiqueView,
        'contributeurs': ContributeursView,
        'equipe_developpement': EquipeDeveloppementView,
        'proprietaires': ProprietairesView,
        'partenaires': PartenairesView,
    }

    def test_pages_render_with_their_title(self):
        for name, view in self.views.items():
            with self.subTest(name=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.context['title'], view.title)
                self.assertContains(response, view.title)

    def test_lists_only_the_hard_coded_members(self):
        # The pks are hard-coded in the views, so the test pins them.
        members = [
            HierarchicUser.objects.create_user(
                f'membre{pk}', f'm{pk}@x.fr', pk=pk)
            for pk in ComiteEditorialeView.membres]
        HierarchicUser.objects.create_user(
            'etranger', 'e@x.fr', pk=max(ComiteEditorialeView.membres) + 1000)

        response = self.client.get(reverse('comite_editorial'))

        self.assertCountEqual(response.context['object_list'], members)
        self.assertContains(response, 'membre5')
        self.assertNotContains(response, 'etranger')

    def test_partenaires_lists_its_own_members(self):
        partenaire = HierarchicUser.objects.create_user(
            'opera', 'o@x.fr', pk=PartenairesView.membres[0])
        # Member of another team, not of this one.
        HierarchicUser.objects.create_user('joann', 'j@x.fr', pk=5)

        response = self.client.get(reverse('partenaires'))

        self.assertEqual(list(response.context['object_list']), [partenaire])
        self.assertNotContains(response, 'joann')
