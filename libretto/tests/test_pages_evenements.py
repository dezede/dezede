from datetime import date

from django.test import SimpleTestCase, TestCase

from ..models import (
    ElementDeDistribution, ElementDeProgramme, Ensemble, Etat, Evenement,
    Individu, Lieu, NatureDeLieu, Saison,
)
from ..templatetags.extras import highlight


class EvenementsTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.etat = Etat.objects.create(nom='test public', public=True)
        cls.nature = NatureDeLieu.objects.create(nom='territoire')

    @classmethod
    def creer_lieu(cls, nom, parent=None):
        return Lieu.objects.create(
            nom=nom, parent=parent, nature=cls.nature, etat=cls.etat)

    @classmethod
    def creer_evenement(cls, jour, lieu=None, ensemble=None):
        evenement = Evenement.objects.create(
            debut_date=jour, debut_lieu=lieu, etat=cls.etat)
        if ensemble is not None:
            ElementDeDistribution.objects.create(
                evenement=evenement, ensemble=ensemble)
        return evenement


class EvenementsParTerritoireTestCase(EvenementsTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.europe = cls.creer_lieu('Europe')
        cls.france = cls.creer_lieu('France', cls.europe)
        cls.ile_de_france = cls.creer_lieu('Île-de-France', cls.france)
        cls.paris = cls.creer_lieu('Paris', cls.ile_de_france)
        cls.versailles = cls.creer_lieu('Versailles', cls.ile_de_france)
        cls.lyon = cls.creer_lieu('Lyon', cls.france)
        cls.allemagne = cls.creer_lieu('Allemagne', cls.europe)
        cls.berlin = cls.creer_lieu('Berlin', cls.allemagne)
        cls.asie = cls.creer_lieu('Asie')
        cls.tokyo = cls.creer_lieu('Tokyo', cls.asie)
        cls.ensemble = Ensemble.objects.create(
            nom='Orchestre', siege=cls.paris, etat=cls.etat)
        cls.autre_ensemble = Ensemble.objects.create(
            nom='Chœur', siege=cls.paris, etat=cls.etat)
        for lieu in (
            cls.paris, cls.paris, cls.versailles, cls.lyon, cls.berlin,
            cls.tokyo, None,
        ):
            cls.creer_evenement(date(2000, 1, 1), lieu, cls.ensemble)
        cls.creer_evenement(date(2000, 1, 1), cls.paris, cls.autre_ensemble)

    def test_territoires_emboites(self):
        self.assertEqual(self.ensemble.evenements_par_territoire(), [
            ('Monde', 7, 2),
            ('Europe', 5, 1),
            ('France', 4, 1),
            ('Île-de-France', 3, 1),
            ('Paris', 2, 2),
        ])

    def test_seule_la_chaine_du_siege_est_affichee(self):
        self.ensemble.siege = self.lyon
        self.assertEqual(self.ensemble.evenements_par_territoire(), [
            ('Monde', 7, 2),
            ('Europe', 5, 1),
            ('France', 4, 3),
            ('Lyon', 1, 1),
        ])

    def test_les_evenements_d_un_autre_ensemble_ne_comptent_pas(self):
        self.assertEqual(
            self.autre_ensemble.evenements_par_territoire(),
            [('Paris', 1, 1)])

    def test_un_territoire_sans_part_exclusive_est_omis(self):
        evenements = self.ensemble.apparitions().filter(
            debut_lieu__in=[self.paris, self.berlin])
        self.assertEqual(
            self.ensemble.evenements_par_territoire(evenements),
            [('Europe', 3, 1), ('Paris', 2, 2)])

    def test_evenements_hors_du_territoire_du_siege(self):
        evenements = self.ensemble.apparitions().filter(
            debut_lieu=self.tokyo)
        self.assertEqual(
            self.ensemble.evenements_par_territoire(evenements),
            [('Monde', 1, 1)])

    def test_sans_siege(self):
        self.ensemble.siege = None
        self.assertFalse(self.ensemble.evenements_par_territoire())

    def test_sans_evenement(self):
        ensemble = Ensemble.objects.create(
            nom='Sans événement', siege=self.paris, etat=self.etat)
        self.assertFalse(ensemble.evenements_par_territoire())

    def test_liste_d_evenements_vide(self):
        self.assertFalse(self.ensemble.evenements_par_territoire(
            Evenement.objects.none()))

    def test_un_evenement_n_est_compte_qu_une_fois(self):
        evenement = self.creer_evenement(
            date(2001, 1, 1), self.paris, self.autre_ensemble)
        ElementDeDistribution.objects.create(
            evenement=evenement, ensemble=self.autre_ensemble)
        programme = ElementDeProgramme.objects.create(
            evenement=evenement, autre='Une pièce', position=1)
        ElementDeDistribution.objects.create(
            element_de_programme=programme, ensemble=self.autre_ensemble)
        self.assertEqual(
            self.autre_ensemble.evenements_par_territoire(),
            [('Paris', 2, 2)])

    def test_apparition_dans_un_element_de_programme(self):
        ensemble = Ensemble.objects.create(
            nom='Ensemble de programme', siege=self.paris, etat=self.etat)
        evenement = self.creer_evenement(date(2001, 1, 1), self.lyon)
        programme = ElementDeProgramme.objects.create(
            evenement=evenement, autre='Une pièce', position=1)
        ElementDeDistribution.objects.create(
            element_de_programme=programme, ensemble=ensemble)
        self.assertEqual(
            ensemble.evenements_par_territoire(), [('France', 1, 1)])


class SaisonsDUnEvenementTestCase(EvenementsTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.paris = cls.creer_lieu('Paris')
        cls.lyon = cls.creer_lieu('Lyon')
        cls.orchestre = Ensemble.objects.create(nom='Orchestre', etat=cls.etat)
        cls.chœur = Ensemble.objects.create(nom='Chœur', etat=cls.etat)
        cls.individu = Individu.objects.create(nom='Dupont', etat=cls.etat)

    def saison(self, debut=date(1999, 9, 1), fin=date(2000, 6, 30), **kwargs):
        return Saison.objects.create(debut=debut, fin=fin, **kwargs)

    def test_saison_du_lieu(self):
        saison = self.saison(lieu=self.paris)
        evenement = self.creer_evenement(date(2000, 3, 1), self.paris)
        self.assertEqual(list(evenement.get_saisons()), [saison])

    def test_saison_d_un_autre_lieu(self):
        self.saison(lieu=self.lyon)
        evenement = self.creer_evenement(date(2000, 3, 1), self.paris)
        self.assertEqual(list(evenement.get_saisons()), [])

    def test_saison_d_un_ensemble_de_la_distribution(self):
        saison = self.saison(ensemble=self.orchestre)
        evenement = self.creer_evenement(
            date(2000, 3, 1), self.paris, self.orchestre)
        self.assertEqual(list(evenement.get_saisons()), [saison])

    def test_saison_d_un_ensemble_d_un_element_de_programme(self):
        saison = self.saison(ensemble=self.orchestre)
        evenement = self.creer_evenement(date(2000, 3, 1), self.paris)
        programme = ElementDeProgramme.objects.create(
            evenement=evenement, autre='Une pièce', position=1)
        ElementDeDistribution.objects.create(
            element_de_programme=programme, ensemble=self.orchestre)
        self.assertEqual(list(evenement.get_saisons()), [saison])

    def test_saison_d_un_ensemble_absent_de_l_evenement(self):
        self.saison(ensemble=self.chœur)
        self.creer_evenement(
            date(2000, 3, 1), self.paris, self.chœur)
        evenement = self.creer_evenement(
            date(2000, 3, 1), self.paris, self.orchestre)
        self.assertEqual(list(evenement.get_saisons()), [])

    def test_evenement_sans_lieu_ni_ensemble(self):
        self.saison(lieu=self.paris)
        self.saison(ensemble=self.orchestre)
        evenement = self.creer_evenement(date(2000, 3, 1))
        ElementDeDistribution.objects.create(
            evenement=evenement, individu=self.individu)
        self.assertEqual(list(evenement.get_saisons()), [])

    def test_saisons_du_lieu_et_de_l_ensemble(self):
        saison_lieu = self.saison(lieu=self.paris)
        saison_ensemble = self.saison(ensemble=self.orchestre)
        self.saison(ensemble=self.chœur)
        evenement = self.creer_evenement(
            date(2000, 3, 1), self.paris, self.orchestre)
        self.assertEqual(
            set(evenement.get_saisons()), {saison_lieu, saison_ensemble})

    def test_dates_hors_de_la_saison(self):
        self.saison(lieu=self.paris)
        for jour in (date(1999, 8, 31), date(2000, 7, 1), date(2010, 1, 1)):
            with self.subTest(jour=jour):
                evenement = self.creer_evenement(jour, self.paris)
                self.assertEqual(list(evenement.get_saisons()), [])

    def test_bornes_de_la_saison_incluses(self):
        saison = self.saison(lieu=self.paris)
        for jour in (saison.debut, saison.fin):
            with self.subTest(jour=jour):
                evenement = self.creer_evenement(jour, self.paris)
                self.assertEqual(list(evenement.get_saisons()), [saison])

    def test_saisons_successives(self):
        self.saison(
            date(1998, 9, 1), date(1999, 6, 30), lieu=self.paris)
        suivante = self.saison(
            date(1999, 9, 1), date(2000, 6, 30), lieu=self.paris)
        evenement = self.creer_evenement(date(1999, 10, 1), self.paris)
        self.assertEqual(list(evenement.get_saisons()), [suivante])


class HighlightTestCase(SimpleTestCase):
    def mots(self, prefixe, debut, fin):
        return ' '.join(f'{prefixe}{i:02d}' for i in range(debut, fin))

    def test_mot_simple(self):
        self.assertEqual(
            highlight('Le chat dort', 'chat'), 'Le <mark>chat</mark> dort')

    def test_casse_de_l_original_conservee(self):
        self.assertEqual(
            highlight('Le Chat dort', 'CHAT'), 'Le <mark>Chat</mark> dort')

    def test_accents_de_la_recherche_ignores(self):
        self.assertEqual(
            highlight('Le ete dort', 'été'), 'Le <mark>ete</mark> dort')

    def test_accents_de_la_recherche_conserves(self):
        self.assertEqual(
            highlight('Un été dort', 'été'), 'Un <mark>été</mark> dort')

    def test_debut_et_fin_du_texte(self):
        self.assertEqual(
            highlight('chat dort chat', 'chat'),
            '<mark>chat</mark> dort <mark>chat</mark>')

    def test_texte_reduit_au_mot(self):
        self.assertEqual(highlight('chat', 'chat'), '<mark>chat</mark>')

    def test_plusieurs_mots_et_plusieurs_occurrences(self):
        self.assertEqual(
            highlight('Le chat dort et le chat mange', 'chat dort'),
            'Le <mark>chat</mark> <mark>dort</mark> et le '
            '<mark>chat</mark> mange')

    def test_mot_entier_seulement(self):
        self.assertEqual(
            highlight('Un chateau et un achat et un chat', 'chat'),
            'Un chateau et un achat et un <mark>chat</mark>')

    def test_ponctuation_voisine(self):
        self.assertEqual(
            highlight('Le chat, dit-il (chat-chien).', 'chat'),
            'Le <mark>chat</mark>, dit-il (<mark>chat</mark>-chien).')

    def test_caracteres_speciaux_dans_la_recherche(self):
        self.assertEqual(
            highlight('Le c++ est (chat)', 'c++ (chat)'),
            'Le <mark>c++</mark> est <mark>(chat)</mark>')

    def test_point_de_la_recherche_n_est_pas_un_joker(self):
        self.assertEqual(highlight('axb a.b', 'a.b'), 'axb <mark>a.b</mark>')

    def test_html_retire(self):
        self.assertEqual(
            highlight('<p>Le <b>chat</b> dort</p>', 'chat'),
            'Le <mark>chat</mark> dort')

    def test_script_retire(self):
        self.assertNotIn(
            '<script', highlight('<script>alert(1)</script> chat', 'chat'))

    def test_esperluette_echappee(self):
        self.assertEqual(
            highlight('Tom & Jerry chat', 'chat'),
            'Tom &amp; Jerry <mark>chat</mark>')

    def test_texte_sans_correspondance(self):
        self.assertEqual(highlight('Le chat dort', 'chien'), 'Le chat dort')

    def test_texte_vide(self):
        self.assertEqual(highlight('', 'chat'), '')

    def test_texte_long_sans_correspondance_est_raccourci(self):
        resultat = highlight('Le chat dort ' * 40, 'chien', fragment_size=40)
        self.assertLessEqual(len(resultat), 40)
        self.assertNotIn('<mark>', resultat)

    def test_texte_long_coupe_avant_la_correspondance(self):
        contenu = f'{self.mots("w", 0, 30)} chat bref'
        self.assertEqual(
            highlight(contenu, 'chat', fragment_size=40),
            f'[…] {self.mots("w", 22, 30)} <mark>chat</mark> bref')

    def test_texte_long_coupe_apres_la_correspondance(self):
        contenu = f'court chat {self.mots("z", 0, 30)}'
        self.assertEqual(
            highlight(contenu, 'chat', fragment_size=40),
            f'court <mark>chat</mark> {self.mots("z", 0, 8)} […]')

    def test_texte_long_coupe_au_milieu(self):
        contenu = (
            f'{self.mots("w", 0, 30)} chat {self.mots("m", 0, 30)} chat '
            f'{self.mots("z", 0, 30)}')
        self.assertEqual(
            highlight(contenu, 'chat', fragment_size=40),
            f'[…] {self.mots("w", 22, 30)} <mark>chat</mark> '
            f'{self.mots("m", 0, 8)} […] {self.mots("m", 22, 30)} '
            f'<mark>chat</mark> {self.mots("z", 0, 8)} […]')

    def test_texte_entre_deux_correspondances_court_garde(self):
        contenu = f'chat {self.mots("m", 0, 5)} chat'
        self.assertEqual(
            highlight(contenu, 'chat', fragment_size=40),
            f'<mark>chat</mark> {self.mots("m", 0, 5)} <mark>chat</mark>')

    def test_mot_tres_long_avant_la_correspondance(self):
        self.assertEqual(
            highlight(f'{"x" * 300} chat', 'chat', fragment_size=40),
            f'[…] {"x" * 35} <mark>chat</mark>')

    def test_mot_tres_long_apres_la_correspondance(self):
        self.assertEqual(
            highlight(f'chat {"x" * 300}', 'chat', fragment_size=40),
            f'<mark>chat</mark> {"x" * 35} […]')

    def test_mot_tres_long_entre_deux_correspondances(self):
        self.assertEqual(
            highlight(f'chat {"x" * 300} chat', 'chat', fragment_size=40),
            f'<mark>chat</mark> {"x" * 36} […] {"x" * 36} <mark>chat</mark>')

    def test_mot_tres_long_avec_taille_par_defaut(self):
        self.assertIn(
            '<mark>chat</mark>', highlight(f'{"x" * 300} chat', 'chat'))
        self.assertTrue(
            highlight(f'chat {"x" * 300}', 'chat').startswith(
                '<mark>chat</mark> x'))
