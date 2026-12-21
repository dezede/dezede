from datetime import datetime, timedelta, timezone

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from common.utils.file import FileAnalyzer
from libretto.models import Source, TypeDeSource

from .models import Level, LevelSource, TakenExam, TakenLevel
from .utils import HTMLAnnotatedCharList, AnnotatedDiff


class HTMLAnnotatedCharListTestCase(TestCase):
    def setUp(self):
        self.html_annotated_char_list = HTMLAnnotatedCharList('<p>blabla</p>')

    def test_annotate(self):
        self.html_annotated_char_list.annotate(0, 1,
                                               '<span class="sc">', '</span>')
        self.assertEqual(str(self.html_annotated_char_list),
                         '<p><span class="sc">b</span>labla</p>')
        self.html_annotated_char_list.annotate(0, 1,
                                               '<b>', '</b>')
        self.assertEqual(str(self.html_annotated_char_list),
                         '<p><span class="sc"><b>b</b></span>labla</p>')
        self.html_annotated_char_list.annotate(5, 5,
                                               '<i>', '</i>')
        self.assertEqual(str(self.html_annotated_char_list),
                         '<p><span class="sc"><b>b</b></span>labl<i></i>a</p>')
        self.html_annotated_char_list.annotate(5, 6,
                                               '<i>', '</i>')
        self.assertEqual(
            str(self.html_annotated_char_list),
            '<p><span class="sc"><b>b</b></span>labl<i></i><i>a</i></p>')


    def test_annotate_next_to_other_elements(self):
        for html, start, end, expected in (
            ('<p>ab<i>c</i>d</p>', 2, 3, '<p>ab<i><x>c</x></i>d</p>'),
            ('<p>c<i>d</i></p>', 0, 1, '<p><x>c</x><i>d</i></p>'),
            ('<p>a<i>b</i>c</p>', 0, 3, '<p><x>a<i>b</i>c</x></p>'),
        ):
            with self.subTest(html=html):
                annotated = HTMLAnnotatedCharList(html)
                annotated.annotate(start, end, '<x>', '</x>')
                self.assertEqual(str(annotated), expected)


class AnnotatedDiffTestCase(TestCase):
    def assertScore(self, a, b, score):
        self.assertEqual(round(AnnotatedDiff(a, b).get_score() * 20), score)

    def test_perfect_score(self):
        self.assertScore(
            'abcdefghijklmnopqrstuvwxyz',
            'abcdefghijklmnopqrstuvwxyz',
            20)

    def test_score_missing_char(self):
        self.assertScore(
            'bcdefghijklmnopqrstuvwxyz',
            'abcdefghijklmnopqrstuvwxyz',
            16)
        self.assertScore(
            'abcdefghijklmnopqrstuvwxy',
            'abcdefghijklmnopqrstuvwxyz',
            16)
        self.assertScore(
            'abcdefghijklnopqrstuvwxyz',
            'abcdefghijklmnopqrstuvwxyz',
            16)

    def test_score_missing_diacritic(self):
        self.assertScore(
            'abcdefghijklmnopqrstuvwxyz',
            'âbcdefghijklmnopqrstuvwxyz',
            18)
        self.assertScore(
            'abcdefghijklmnopqrstuvwxyz',
            'abcdéfghijklmnopqrstuvwxyz',
            18)
        self.assertScore(
            'abcdefghijklmnopqrstuvwxyz',
            'abcdefghïjklmnopqrstuvwxyz',
            18)

        # Missing several diacritics
        self.assertScore(
            'abcdefghijklmnopqrstuvwxyz',
            'âbcdéfghïjklmnopqrstuvwxyz',
            15)

    def test_score_extra_diacritic(self):
        self.assertScore(
            'âbcdefghijklmnopqrstuvwxyz',
            'abcdefghijklmnopqrstuvwxyz',
            18)
        self.assertScore(
            'abcdéfghijklmnopqrstuvwxyz',
            'abcdefghijklmnopqrstuvwxyz',
            18)
        self.assertScore(
            'abcdefghïjklmnopqrstuvwxyz',
            'abcdefghijklmnopqrstuvwxyz',
            18)

        # Multiple extra diacritics
        self.assertScore(
            'âbcdéfghïjklmnopqrstuvwxyz',
            'abcdefghijklmnopqrstuvwxyz',
            15)


class AnnotatedDiffHtmlTestCase(TestCase):
    def test_sans_erreur(self):
        diff = AnnotatedDiff('<p>Bonjour</p>', '<p>Bonjour</p>')
        self.assertEqual(diff.get_html(), '<p>Bonjour</p>')
        self.assertEqual(dict(diff.errors), {})

    def test_caractere_manquant(self):
        diff = AnnotatedDiff('Bnjour', 'Bonjour')
        self.assertEqual(
            diff.get_html(),
            'B<span class="error missing" title="Caractère manquant">'
            '</span>njour')
        self.assertEqual(dict(diff.errors), {'missing': 1})

    def test_caractere_en_trop(self):
        diff = AnnotatedDiff('Bonnjour', 'Bonjour')
        self.assertEqual(
            diff.get_html(),
            'Bo<span class="error extra" title="Caractère en trop">n</span>'
            'njour')
        self.assertEqual(dict(diff.errors), {'extra': 1})

    def test_caracteres_en_trop_voisins_dans_une_seule_balise(self):
        diff = AnnotatedDiff('Bonjouuur', 'Bonjour')
        self.assertEqual(
            diff.get_html(),
            'Bonjou<span class="error extra" title="Caractères en trop">uu'
            '</span>r')

    def test_caracteres_en_trop_voisins_comptes(self):
        diff = AnnotatedDiff('Bonjouuur', 'Bonjour')
        diff.get_html()
        self.assertEqual(dict(diff.errors), {'extra': 2})

    def test_mauvaise_casse(self):
        diff = AnnotatedDiff('bonjour', 'Bonjour')
        self.assertEqual(
            diff.get_html(),
            '<span class="error case" title="Mauvaise casse">b</span>onjour')
        self.assertEqual(dict(diff.errors), {'case': 1})

    def test_mauvais_accent(self):
        diff = AnnotatedDiff('Bonjour', 'Bonjoûr')
        diff.get_html()
        self.assertEqual(dict(diff.errors), {'diacritic': 1})

    def test_mauvaise_casse_et_mauvais_accent(self):
        diff = AnnotatedDiff('eonjour', 'Éonjour')
        diff.get_html()
        self.assertEqual(dict(diff.errors), {'case diacritic': 1})

    def test_caractere_errone(self):
        diff = AnnotatedDiff('Bonjoer', 'Bonjour')
        diff.get_html()
        self.assertEqual(dict(diff.errors), {'text': 1})

    def test_sic_manquant(self):
        diff = AnnotatedDiff('Bonjour', 'Bonjour [sic]')
        diff.get_html()
        self.assertEqual(dict(diff.errors), {'missing sic': 1})

    def test_mauvais_formatage(self):
        diff = AnnotatedDiff('<p>ab</p>', '<p><em>ab</em></p>')
        diff.get_html()
        self.assertEqual(dict(diff.errors), {'formatting': 2})

    def test_ponctuation_ignoree_dans_le_formatage(self):
        diff = AnnotatedDiff('<p>a, b</p>', '<p><em>a, </em>b</p>')
        diff.get_html()
        self.assertEqual(dict(diff.errors), {'formatting': 1})

    def test_les_erreurs_comptent_dans_la_note(self):
        diff = AnnotatedDiff('Bnjour', 'Bonjour')
        self.assertAlmostEqual(diff.get_score(), (6 - 4 * 1) / 7)

    def test_la_note_ne_descend_pas_sous_zero(self):
        self.assertEqual(AnnotatedDiff('xxxx', 'abcd').get_score(), 0)

    def test_un_caractere_manquant_est_au_singulier(self):
        diff = AnnotatedDiff('Bnjour', 'Bonjour')
        self.assertIn('title="Caractère manquant"', diff.get_html())

    def test_caractere_manquant_et_caracteres_en_trop(self):
        diff = AnnotatedDiff('Bnjouuur', 'Bonjour')
        self.assertEqual(
            diff.get_html(),
            'B<span class="error missing" title="Caractère manquant"></span>'
            'njou<span class="error extra" title="Caractères en trop">uu'
            '</span>r')
        self.assertEqual(dict(diff.errors), {'missing': 1, 'extra': 2})


class ExamenTestCase(TestCase):
    VRAIE = '<p>Bonjour tout le monde</p>'
    FAUSSE = 'Bonjour tous'

    @classmethod
    def setUpTestData(cls):
        # A migration adds the real levels.
        Level.objects.all().delete()
        cls.type = TypeDeSource.objects.create(nom='compte rendu')
        cls.niveau_1 = cls.creer_niveau(1, 10, cls.VRAIE)
        cls.niveau_2 = cls.creer_niveau(
            2, 1, '<p>Au revoir tout le monde</p>')

    @classmethod
    def creer_niveau(cls, numero, nombre_de_sources, transcription):
        niveau = Level.objects.create(
            number=numero, help_message=f'Aide {numero}')
        for i in range(nombre_de_sources):
            LevelSource.objects.create(level=niveau, source=Source.objects.create(
                type=cls.type, titre=f'Source {numero}.{i}',
                transcription=transcription, type_fichier=FileAnalyzer.IMAGE,
                fichier='files/test.png'))
        return niveau

    def setUp(self):
        self.url = reverse('source_examen')

    def envoyer(self, transcription, **kwargs):
        return self.client.post(
            self.url, {'transcription': transcription}, **kwargs)

    def messages(self, response):
        return [str(m.message) for m in response.context['messages']]

    def test_acces_sans_niveau(self):
        Level.objects.all().delete()
        self.client.force_login(
            get_user_model().objects.create_user('eleve', 'e@x.fr'))
        for methode in (self.client.get, self.client.post):
            with self.subTest(methode=methode.__name__):
                self.assertEqual(methode(self.url).status_code, 404)

    def test_acces_anonyme_sans_niveau(self):
        Level.objects.all().delete()
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def niveau_vide(self, niveau):
        LevelSource.objects.filter(level=niveau).delete()

    def test_niveau_courant_sans_source_utilisateur_connecte(self):
        self.niveau_vide(self.niveau_1)
        self.client.force_login(
            get_user_model().objects.create_user('eleve', 'e@x.fr'))
        for methode in (self.client.get, self.client.post):
            with self.subTest(methode=methode.__name__):
                self.assertEqual(methode(self.url).status_code, 404)

    def test_premier_niveau_sans_source_premiere_visite_anonyme(self):
        self.niveau_vide(self.niveau_1)
        for methode in (self.client.get, self.client.post):
            with self.subTest(methode=methode.__name__):
                self.assertEqual(methode(self.url).status_code, 404)
        self.assertFalse(TakenExam.objects.exists())

    def test_niveau_courant_sans_source_session_existante(self):
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertEqual(self.envoyer(self.VRAIE).status_code, 302)
        self.niveau_vide(self.niveau_2)
        for methode in (self.client.get, self.client.post):
            with self.subTest(methode=methode.__name__):
                self.assertEqual(methode(self.url).status_code, 404)

    def test_examen_d_un_anonyme(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        examen = TakenExam.objects.get()
        self.assertIsNone(examen.user)
        self.assertEqual(
            examen.session.session_key, self.client.session.session_key)
        niveau_passe = TakenLevel.objects.get()
        self.assertEqual(niveau_passe.taken_exam, examen)
        self.assertEqual(niveau_passe.level, self.niveau_1)
        self.assertFalse(niveau_passe.was_sent)
        self.assertEqual(response.context['level'], self.niveau_1)
        self.assertEqual(response.context['max_level_number'], 2)

    def test_examen_d_un_utilisateur_connecte(self):
        utilisateur = get_user_model().objects.create_user('eleve', 'e@x.fr')
        self.client.force_login(utilisateur)
        self.assertEqual(self.client.get(self.url).status_code, 200)
        examen = TakenExam.objects.get()
        self.assertEqual(examen.user, utilisateur)
        self.assertIsNone(examen.session)

    def test_chaque_visiteur_a_son_examen(self):
        self.client.get(self.url)
        Client().get(self.url)
        self.assertEqual(TakenExam.objects.count(), 2)

    def test_deux_visites_donnent_le_meme_niveau(self):
        premiere = self.client.get(self.url)
        seconde = self.client.get(self.url)
        self.assertEqual(TakenExam.objects.count(), 1)
        self.assertEqual(TakenLevel.objects.count(), 1)
        self.assertEqual(
            premiere.context['source'], seconde.context['source'])
        self.assertEqual(
            premiere.context['object'], seconde.context['object'])

    def test_mauvaise_transcription(self):
        self.client.get(self.url)
        response = self.envoyer(self.FAUSSE)
        self.assertRedirects(
            response, self.url, fetch_redirect_response=False)
        envoye = TakenLevel.objects.get()
        self.assertTrue(envoye.was_sent)
        self.assertLess(envoye.score, 1)
        self.assertFalse(envoye.passed)
        self.assertEqual(envoye.transcription, self.FAUSSE)
        self.assertEqual(envoye.taken_exam.last_passed_level_number, 0)

    def test_pas_de_felicitations_pour_une_mauvaise_transcription(self):
        self.client.get(self.url)
        response = self.envoyer(self.FAUSSE, follow=True)
        self.assertEqual(self.messages(response), [])

    def test_nouvel_essai_garde_la_source_et_la_transcription(self):
        premiere = self.client.get(self.url)
        self.envoyer(self.FAUSSE)
        seconde = self.client.get(self.url)
        self.assertEqual(TakenLevel.objects.count(), 2)
        essai = seconde.context['object']
        self.assertNotEqual(essai, premiere.context['object'])
        self.assertEqual(essai.level, self.niveau_1)
        self.assertEqual(essai.source, premiere.context['source'])
        self.assertIsNone(essai.end)
        self.assertEqual(
            seconde.context['form'].initial['transcription'], self.FAUSSE)
        self.assertEqual(
            seconde.context['last_taken_level'],
            TakenLevel.objects.filter(end__isnull=False).get())

    def test_page_apres_un_echec_montre_les_erreurs(self):
        self.client.get(self.url)
        self.envoyer('<p>Bonjour tout le mond</p>')
        response = self.client.get(self.url)
        self.assertContains(response, 'class="error missing"')

    def test_transcription_parfaite(self):
        self.client.get(self.url)
        response = self.envoyer(self.VRAIE, follow=True)
        envoye = TakenLevel.objects.get(end__isnull=False)
        self.assertEqual(envoye.score, 1.0)
        self.assertTrue(envoye.passed)
        self.assertEqual(envoye.taken_exam.last_passed_level_number, 1)
        (message,) = self.messages(response)
        self.assertIn('Félicitations', message)
        self.assertEqual(response.context['level'], self.niveau_2)
        self.assertEqual(TakenLevel.objects.filter(
            level=self.niveau_2, end__isnull=True).count(), 1)

    def test_reussite_apres_un_echec(self):
        self.client.get(self.url)
        self.envoyer(self.FAUSSE)
        self.client.get(self.url)
        response = self.envoyer(self.VRAIE, follow=True)
        self.assertEqual(response.context['level'], self.niveau_2)
        self.assertEqual(TakenLevel.objects.filter(passed=True).count(), 1)

    def test_transcription_est_nettoyee(self):
        self.client.get(self.url)
        self.envoyer('<p>Bonjour</p><script>alert(1)</script>')
        self.assertNotIn('<script', TakenLevel.objects.get().transcription)

    def test_dernier_niveau_mene_a_l_inscription(self):
        self.niveau_2.delete()
        self.client.get(self.url)
        self.envoyer(self.VRAIE)
        for methode in (self.client.get, self.client.post):
            with self.subTest(methode=methode.__name__):
                response = methode(self.url)
                self.assertRedirects(
                    response, reverse('account_signup'),
                    fetch_redirect_response=False)
        response = self.client.get(self.url, follow=True)
        self.assertTrue(any(
            'Excellent' in message for message in self.messages(response)))
        self.assertEqual(TakenLevel.objects.count(), 1)

    def test_niveau_deux_jamais_atteint_sans_reussir_le_un(self):
        self.client.get(self.url)
        self.envoyer(self.FAUSSE)
        response = self.client.get(self.url)
        self.assertEqual(response.context['level'], self.niveau_1)
        self.assertFalse(TakenLevel.objects.filter(
            level=self.niveau_2).exists())


class TempsPasseTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        Level.objects.all().delete()
        type_de_source = TypeDeSource.objects.create(nom='compte rendu')
        cls.niveau = Level.objects.create(number=1, help_message='Aide')
        cls.source = Source.objects.create(
            type=type_de_source, titre='Source', transcription='<p>a</p>',
            type_fichier=FileAnalyzer.IMAGE)
        LevelSource.objects.create(level=cls.niveau, source=cls.source)
        cls.examen = TakenExam.objects.create(
            user=get_user_model().objects.create_user('eleve', 'e@x.fr'))

    def passer(self, duree, envoye=True):
        debut = datetime(2000, 1, 1, tzinfo=timezone.utc)
        niveau_passe = TakenLevel.objects.create(
            taken_exam=self.examen, level=self.niveau, source=self.source,
            transcription='a')
        TakenLevel.objects.filter(pk=niveau_passe.pk).update(
            start=debut, end=debut + duree if envoye else None)

    def test_sans_niveau_passe(self):
        self.assertIsNone(self.examen.get_time_spent())

    def test_somme_des_niveaux_envoyes(self):
        self.passer(timedelta(seconds=30))
        self.passer(timedelta(seconds=90))
        self.assertEqual(
            self.examen.get_time_spent(), timedelta(seconds=120))

    def test_niveau_non_envoye_ignore(self):
        self.passer(timedelta(seconds=30))
        self.passer(timedelta(0), envoye=False)
        self.assertEqual(self.examen.get_time_spent(), timedelta(seconds=30))

    def test_valeur_annotee_sans_requete(self):
        self.passer(timedelta(seconds=45))
        examen = TakenExam.objects.annotate_time_spent().get()
        with self.assertNumQueries(0):
            self.assertEqual(examen.get_time_spent(), timedelta(seconds=45))

    def test_examens_separes(self):
        autre = TakenExam.objects.create(
            user=get_user_model().objects.create_user('autre', 'a@x.fr'))
        self.passer(timedelta(seconds=30))
        self.assertIsNone(autre.get_time_spent())


class ProgressionTestCase(TestCase):
    def test_examen_sans_niveau_n_est_pas_fini(self):
        Level.objects.all().delete()
        examen = TakenExam.objects.create(
            user=get_user_model().objects.create_user('eleve', 'e@x.fr'))
        self.assertEqual(examen.last_passed_level_number, 0)
        self.assertIsNone(examen.max_level_number)
        self.assertFalse(examen.is_complete())


class AdminNiveauTestCase(TestCase):
    def test_un_niveau_exige_une_source(self):
        Level.objects.all().delete()
        admin = get_user_model().objects.create_superuser(
            'admin', 'a@x.fr', 'mdp')
        self.client.force_login(admin)
        response = self.client.post(reverse('admin:examens_level_add'), {
            'number': 1, 'help_message': 'Aide',
            'level_sources-TOTAL_FORMS': 0,
            'level_sources-INITIAL_FORMS': 0,
            'level_sources-MIN_NUM_FORMS': 1,
            'level_sources-MAX_NUM_FORMS': 1000,
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Level.objects.exists())
        formset = response.context['inline_admin_formsets'][0].formset
        self.assertEqual(
            formset.non_form_errors(),
            ['Un niveau doit avoir au moins une source.'])

    def test_un_niveau_wagtail_exige_une_source(self):
        Level.objects.all().delete()
        admin = get_user_model().objects.create_superuser(
            'admin', 'a@x.fr', 'mdp')
        self.client.force_login(admin)
        response = self.client.post(
            reverse('wagtailsnippets_examens_level:add'), {
                'number': 1, 'help_message': 'Aide',
                'level_sources-TOTAL_FORMS': 0,
                'level_sources-INITIAL_FORMS': 0,
                'level_sources-MIN_NUM_FORMS': 1,
                'level_sources-MAX_NUM_FORMS': 1000,
            })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Level.objects.exists())
        self.assertContains(
            response, 'Un niveau doit avoir au moins une source.')

    def test_le_formulaire_neuf_affiche_une_ligne_vide(self):
        admin = get_user_model().objects.create_superuser(
            'admin', 'a@x.fr', 'mdp')
        self.client.force_login(admin)
        response = self.client.get(reverse('admin:examens_level_add'))
        formset = response.context['inline_admin_formsets'][0].formset
        self.assertEqual(len(formset.forms), 1)
