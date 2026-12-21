import math

from django.template import Context, Template
from django.template.loader import render_to_string
from django.test import SimpleTestCase
from django.utils import translation

from common.templatetags.math_tags import (
    divide, idivide, log_ratio, modulo, multiply, subtract,
)


def render(source, **context):
    return Template('{% load math_tags %}' + source).render(
        Context(context)).strip()


class FiltresDirectsTestCase(SimpleTestCase):
    def test_multiply_entiers(self):
        self.assertEqual(multiply(6, 7), 42)

    def test_multiply_flottants(self):
        self.assertAlmostEqual(multiply(0.5, 3), 1.5)

    def test_divide_est_une_division_vraie(self):
        # Les gabarits en dépendent : 1/4 ne doit pas donner 0.
        self.assertEqual(divide(1, 4), 0.25)

    def test_divide_flottants(self):
        self.assertAlmostEqual(divide(7.5, 2.5), 3.0)

    def test_divide_par_zero(self):
        # Acceptable : les gabarits protègent le diviseur
        # (`{% if n_oeuvres %}` dans les statistiques des dossiers).
        with self.assertRaises(ZeroDivisionError):
            divide(1, 0)

    def test_subtract(self):
        self.assertEqual(subtract(10, 3), 7)
        self.assertEqual(subtract(3, 10), -7)
        self.assertAlmostEqual(subtract(1, 0.8), 0.2)

    def test_idivide_division_entiere(self):
        self.assertEqual(idivide(1793, 20), 89)
        self.assertEqual(idivide(1, 4), 0)

    def test_idivide_arrondit_vers_le_bas(self):
        # `//` arrondit vers -inf, pas vers zéro.
        self.assertEqual(idivide(-1, 20), -1)
        self.assertEqual(idivide(7.5, 2), 3.0)

    def test_modulo(self):
        self.assertEqual(modulo(1801, 20), 1)
        self.assertEqual(modulo(1800, 20), 0)

    def test_modulo_negatif_reste_positif(self):
        # Le signe suit le diviseur (comme en Python, pas comme en C).
        self.assertEqual(modulo(-1, 20), 19)

    def test_idivide_modulo_par_zero(self):
        with self.assertRaises(ZeroDivisionError):
            idivide(1, 0)
        with self.assertRaises(ZeroDivisionError):
            modulo(1, 0)

    def test_log_ratio_zero(self):
        self.assertEqual(log_ratio(0, 10), 0)

    def test_log_ratio_zero_meme_si_y_nul(self):
        # Le garde `x == 0` passe avant la division : dans la vue,
        # max_n vaut 0 seulement si tous les n valent 0.
        self.assertEqual(log_ratio(0, 0), 0)

    def test_log_ratio_x_egal_y(self):
        self.assertEqual(log_ratio(10, 10), 1.0)
        self.assertEqual(log_ratio(7, 7, 3), 1.0)

    def test_log_ratio_est_une_racine_pas_un_logarithme(self):
        # log(n) vaut n ** (1/z), donc le résultat est (x/y) ** (1/z),
        # avec z = e par défaut.
        self.assertAlmostEqual(log_ratio(5, 20), (5 / 20) ** (1 / math.e))
        self.assertNotAlmostEqual(
            log_ratio(5, 20), math.log(5) / math.log(20))

    def test_log_ratio_z_explicite(self):
        # Racine carrée : sqrt(4) / sqrt(16) = 2 / 4.
        self.assertAlmostEqual(log_ratio(4, 16, 2), 0.5)
        # z = 1 donne le rapport linéaire.
        self.assertAlmostEqual(log_ratio(4, 16, 1), 0.25)

    def test_log_ratio_entre_zero_et_un_et_croissant(self):
        valeurs = [log_ratio(x, 100) for x in (1, 5, 10, 50, 99)]
        for v in valeurs:
            self.assertTrue(0 < v < 1)
        self.assertEqual(valeurs, sorted(valeurs))
        self.assertEqual(len(set(valeurs)), len(valeurs))

    def test_log_ratio_x_negatif(self):
        # Le signe est conservé : symétrique autour de zéro.
        self.assertAlmostEqual(log_ratio(-4, 16, 2), -0.5)
        self.assertAlmostEqual(log_ratio(-5, 20), -log_ratio(5, 20))

    def test_log_ratio_y_nul(self):
        # Inatteignable depuis EvenementsGraph : max_n vaut 0 seulement
        # si tous les n valent 0, et x == 0 est alors court-circuité.
        with self.assertRaises(ZeroDivisionError):
            log_ratio(5, 0)


class FiltresDansLesGabaritsTestCase(SimpleTestCase):
    def test_pourcentage_en(self):
        with translation.override('en'):
            self.assertEqual(
                render('{{ n|divide:total|multiply:100|floatformat:1 }}',
                       n=1, total=3),
                '33.3')

    def test_pourcentage_fr_virgule_decimale(self):
        # floatformat localise le séparateur décimal.
        with translation.override('fr'):
            self.assertEqual(
                render('{{ n|divide:total|multiply:100|floatformat:1 }}',
                       n=1, total=3),
                '33,3')

    def test_largeur_css_stringformat(self):
        # stringformat ne localise pas : le point reste valide en CSS,
        # même sous une langue à virgule.
        with translation.override('fr'):
            self.assertEqual(
                render("{{ n|divide:total|multiply:100|stringformat:'f' }}",
                       n=1, total=4),
                '25.000000')

    def test_rayon_du_cercle(self):
        # Même chaîne que ensemble_diffusion.html : count/total * taille / 2.
        with translation.override('en'):
            self.assertEqual(
                render('{{ count|divide:total|multiply:size|divide:2 }}',
                       count=1, total=4, size=300),
                '37.5')

    def test_diviseur_nul_garde_par_if(self):
        self.assertEqual(
            render('{% if total %}{{ n|divide:total }}{% else %}-{% endif %}',
                   n=1, total=0),
            '-')


class GrilleDesAnneesTestCase(SimpleTestCase):
    # Mêmes chaînes que accounts/include/evenements_graph.svg.
    contexte = dict(row_length=20, min_year=1793, size_w_margin=20)

    def test_premiere_decennie(self):
        self.assertEqual(
            render('{{ min_year|idivide:row_length|multiply:row_length }}',
                   **self.contexte),
            '1780')

    def test_colonne(self):
        self.assertEqual(
            render('{{ year|modulo:row_length|multiply:size_w_margin }}',
                   year=1801, **self.contexte),
            '20')
        self.assertEqual(
            render('{{ year|modulo:row_length|multiply:size_w_margin }}',
                   year=1800, **self.contexte),
            '0')

    def test_ligne(self):
        chaine = ('{{ year|subtract:first_decade|idivide:row_length'
                  '|multiply:size_w_margin }}')
        for annee, attendu in [(1793, '0'), (1799, '0'), (1800, '20'),
                               (1801, '20'), (1820, '40')]:
            with self.subTest(annee=annee):
                self.assertEqual(
                    render(chaine, year=annee, first_decade=1780,
                           **self.contexte),
                    attendu)

    def test_marge_de_la_police(self):
        with translation.override('en'):
            self.assertEqual(
                render('{{ 1|subtract:f|multiply:size|floatformat:2 }}',
                       f=0.8, size=16.0),
                '3.20')

    def test_couleur_selon_log_ratio(self):
        chaine = ('{% load accounts_extra %}'
                  '{% hsv_to_hex hue n|log_ratio:max_n 1 %}')
        cas = [(0, '#FFFFFF'), (10, '#FF4800')]
        for n, attendu in cas:
            with self.subTest(n=n):
                self.assertEqual(
                    render(chaine, hue=17.0, n=n, max_n=10), attendu)

    def test_couleur_sans_evenement(self):
        # Une année vide, avec max_n à 0 : blanc, sans division par zéro.
        self.assertEqual(
            render('{% load accounts_extra %}'
                   '{% hsv_to_hex hue n|log_ratio:max_n 1 %}',
                   hue=17.0, n=0, max_n=0),
            '#FFFFFF')

    def test_gabarit_svg_complet(self):
        contexte = dict(
            data=[{'year': 1800, 'n': 0}, {'year': 1801, 'n': 10}],
            row_length=20, size=16.0, margin=4.0, figure_size_factor=0.8,
            hue=17.0, min_year=1780, max_n=10, n_rows=1,
            legend_levels=[0.0, 0.5, 1.0],
        )
        svg = render_to_string('accounts/include/evenements_graph.svg',
                               contexte)
        self.assertIn('<svg', svg)
        # 1800 : colonne 0, ligne 1 ; 1801 : colonne 1, ligne 1.
        self.assertIn('x="0" y="20"', svg)
        self.assertIn('x="20" y="20"', svg)
        self.assertIn('fill: #FFFFFF;', svg)
        self.assertIn('fill: #FF4800;', svg)
