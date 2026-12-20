from datetime import date
from importlib import import_module
from unittest.mock import patch

from django.contrib.gis.geos import Point
from django.core.exceptions import ValidationError
from django.db import connection
from django.forms import ModelMultipleChoiceField
from django.test import TestCase
from psycopg.types.range import Int4Range

from common.utils.file import FileAnalyzer

from ..forms import (
    AmbitusField, ElementDeDistributionForm, IndividuForm, LieuAdminForm,
    OeuvreForm, PartieForm, PitchField, SaisonForm, SourceForm,
)
from ..models import (
    Auteur, Ensemble, Etat, Evenement, GenreDOeuvre,
    Individu, Lieu, NatureDeLieu, Oeuvre, ParenteDIndividus, ParenteDOeuvres,
    Partie, Profession, Saison, Source, TypeDeParenteDIndividus,
    TypeDeParenteDOeuvres, TypeDeSource,
)


class FormulaireTestCase(TestCase):
    form_class = None

    @classmethod
    def setUpTestData(cls):
        cls.etat = Etat.objects.create(nom='test public', public=True)

    def formulaire(self, instance=None, **donnees):
        form = self.form_class(data=donnees, instance=instance)
        # The admin never shows many-to-many fields that use a through
        # model, so they cannot be filled in here either.
        for field in form.fields.values():
            if (
                isinstance(field, ModelMultipleChoiceField)
                and not field.queryset.model._meta.auto_created
                and field.required
            ):
                field.required = False
        return form

    def assertErreurs(self, form, *champs):
        self.assertEqual(set(form.errors), set(champs), form.errors)


class IndividuFormTestCase(FormulaireTestCase):
    form_class = IndividuForm

    def donnees(self, **donnees):
        return {
            'nom': 'Dupont', 'designation': 'S', 'etat': self.etat.pk,
            **donnees,
        }

    def test_valide(self):
        self.assertErreurs(self.formulaire(**self.donnees()))

    def test_date_approximative_sans_date(self):
        for prefixe in ('naissance', 'deces'):
            with self.subTest(prefixe=prefixe):
                form = self.formulaire(**self.donnees(**{
                    f'{prefixe}_date_approx': 'vers 1750'}))
                self.assertErreurs(
                    form, f'{prefixe}_date', f'{prefixe}_date_approx')

    def test_date_et_date_approximative(self):
        form = self.formulaire(**self.donnees(
            naissance_date='1750-03-01', naissance_date_approx='vers 1750'))
        self.assertErreurs(form)

    def test_date_seule(self):
        form = self.formulaire(**self.donnees(deces_date='1800-01-01'))
        self.assertErreurs(form)

    def test_designation_sans_donnees(self):
        for designation, champ in (
            ('P', 'pseudonyme'), ('B', 'nom_naissance'), ('F', 'prenoms'),
        ):
            with self.subTest(designation=designation):
                form = self.formulaire(**self.donnees(
                    designation=designation))
                self.assertErreurs(form, 'designation')
                form = self.formulaire(**self.donnees(
                    designation=designation, **{champ: 'Valeur'}))
                self.assertErreurs(form)

    def test_designations_sans_condition(self):
        for designation in ('S', 'L'):
            with self.subTest(designation=designation):
                form = self.formulaire(**self.donnees(
                    designation=designation))
                self.assertErreurs(form)


class PartieFormTestCase(FormulaireTestCase):
    form_class = PartieForm

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.oeuvre = Oeuvre.objects.create(titre='Carmen', etat=cls.etat)
        cls.profession = Profession.objects.create(
            nom='violoniste', etat=cls.etat)

    def donnees(self, **donnees):
        return {
            'nom': 'violon', 'type': Partie.INSTRUMENT, 'classement': 1,
            'etat': self.etat.pk, **donnees,
        }

    def test_instrument_valide(self):
        form = self.formulaire(**self.donnees(
            professions=[self.profession.pk]))
        self.assertErreurs(form)

    def test_instrument_avec_oeuvre(self):
        form = self.formulaire(**self.donnees(oeuvre=self.oeuvre.pk))
        self.assertErreurs(form, 'oeuvre')

    def test_role_valide(self):
        form = self.formulaire(**self.donnees(
            type=Partie.ROLE, oeuvre=self.oeuvre.pk))
        self.assertErreurs(form)

    def test_role_avec_professions(self):
        form = self.formulaire(**self.donnees(
            type=Partie.ROLE, professions=[self.profession.pk]))
        self.assertErreurs(form, 'professions')


class AmbitusFieldTestCase(TestCase):
    def test_hauteur_valide(self):
        # Do 4 is the middle C of a piano, MIDI pitch 60.
        self.assertEqual(PitchField().clean(['0', '4']), 60)

    def test_hauteur_vide(self):
        self.assertIsNone(PitchField(required=False).clean(['', '']))

    def test_hauteur_sans_note(self):
        with self.assertRaises(ValidationError):
            PitchField().clean(['', '4'])

    def test_hauteur_sans_octave(self):
        with self.assertRaises(ValidationError):
            PitchField().clean(['0', ''])

    def test_octaves_aux_bornes(self):
        self.assertEqual(PitchField().clean(['0', '-5']), 12 - 60)
        self.assertEqual(PitchField().clean(['0', '15']), 12 + 15 * 12)
        for octave in ('-6', '16'):
            with self.subTest(octave=octave), \
                    self.assertRaises(ValidationError):
                PitchField().clean(['0', octave])

    def test_notes_aux_bornes(self):
        self.assertEqual(PitchField().clean(['0', '4']), 60)
        self.assertEqual(PitchField().clean(['11', '4']), 71)
        with self.assertRaises(ValidationError):
            PitchField().clean(['-1', '4'])

    # The twelve notes of an octave are numbered 0 to 11.
    def test_note_hors_octave(self):
        with self.assertRaises(ValidationError):
            PitchField().clean(['12', '4'])

    def test_ambitus_inclut_les_deux_bornes(self):
        valeur = AmbitusField().clean([['0', '4'], ['7', '4']])
        self.assertEqual(valeur.lower, 60)
        self.assertEqual(valeur.upper, 67)
        self.assertTrue(valeur.lower_inc)
        self.assertTrue(valeur.upper_inc)

    def test_ambitus_d_une_seule_note(self):
        valeur = AmbitusField().clean([['0', '4'], ['0', '4']])
        self.assertFalse(valeur.isempty)
        self.assertEqual(valeur, Int4Range(60, 60, '[]'))

    def test_ambitus_sans_borne_haute(self):
        with self.assertRaises(ValidationError):
            AmbitusField().clean([['0', '4'], ['', '']])

    def test_ambitus_sans_borne_basse(self):
        with self.assertRaises(ValidationError):
            AmbitusField().clean([['', ''], ['7', '4']])

    def test_ambitus_a_l_envers(self):
        with self.assertRaises(ValidationError):
            AmbitusField().clean([['7', '4'], ['0', '4']])

    def test_ambitus_avec_une_borne_incomplete(self):
        with self.assertRaises(ValidationError):
            AmbitusField().clean([['0', ''], ['7', '4']])


class OeuvreFormTestCase(FormulaireTestCase):
    form_class = OeuvreForm

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.genre = GenreDOeuvre.objects.create(nom='opéra')
        cls.parent = Oeuvre.objects.create(titre='Carmen', etat=cls.etat)

    def donnees(self, **donnees):
        return {'titre': 'Carmen', 'etat': self.etat.pk, **donnees}

    def test_valide(self):
        self.assertErreurs(self.formulaire(**self.donnees()))

    def test_majuscules_des_titres(self):
        form = self.formulaire(
            prefixe_titre='le', titre='tartuffe', coordination='ou',
            prefixe_titre_secondaire='L’', titre_secondaire='imposteur',
            etat=self.etat.pk)
        self.assertErreurs(form)
        self.assertEqual(form.cleaned_data['prefixe_titre'], 'Le')
        self.assertEqual(form.cleaned_data['titre'], 'Tartuffe')
        self.assertEqual(form.cleaned_data['coordination'], 'ou')
        self.assertEqual(form.cleaned_data['prefixe_titre_secondaire'], 'l’')
        self.assertEqual(form.cleaned_data['titre_secondaire'], 'Imposteur')

    def test_titre_secondaire_sans_titre_principal(self):
        form = self.formulaire(
            titre_secondaire='Imposteur', genre=self.genre.pk,
            etat=self.etat.pk)
        self.assertErreurs(form, 'titre', 'titre_secondaire')

    def test_article_sans_titre(self):
        form = self.formulaire(
            prefixe_titre='le', genre=self.genre.pk, etat=self.etat.pk)
        self.assertErreurs(form, 'titre', 'prefixe_titre')

    def test_coordination_sans_titre_secondaire(self):
        form = self.formulaire(**self.donnees(coordination='ou'))
        self.assertErreurs(form, 'coordination', 'titre_secondaire')

    def test_article_secondaire_sans_titre_secondaire(self):
        form = self.formulaire(**self.donnees(
            coordination='ou', prefixe_titre_secondaire='l’'))
        self.assertErreurs(
            form, 'coordination', 'prefixe_titre_secondaire',
            'titre_secondaire')

    def test_numero_sans_genre(self):
        form = self.formulaire(**self.donnees(numero='5'))
        self.assertErreurs(form, 'numero', 'genre')

    def test_coupe_sans_genre(self):
        form = self.formulaire(**self.donnees(coupe='trois actes'))
        self.assertErreurs(form, 'coupe', 'genre')

    def test_numero_et_coupe_incompatibles(self):
        form = self.formulaire(**self.donnees(
            genre=self.genre.pk, numero='5', coupe='trois actes'))
        self.assertErreurs(form, 'numero', 'coupe')

    def test_numero_avec_genre(self):
        form = self.formulaire(**self.donnees(
            genre=self.genre.pk, numero='5'))
        self.assertErreurs(form)

    def test_ni_titre_ni_genre_ni_tempo(self):
        form = self.formulaire(etat=self.etat.pk)
        self.assertErreurs(form, 'titre', 'genre', 'tempo')

    def test_genre_seul(self):
        form = self.formulaire(genre=self.genre.pk, etat=self.etat.pk)
        self.assertErreurs(form)

    def test_tempo_seul(self):
        form = self.formulaire(tempo='Largo', etat=self.etat.pk)
        self.assertErreurs(form)

    def test_extrait_complet_sans_titre(self):
        form = self.formulaire(
            extrait_de=self.parent.pk, type_extrait=Oeuvre.ACTE,
            numero_extrait='1', etat=self.etat.pk)
        self.assertErreurs(form)

    def test_type_d_extrait_sans_numero(self):
        form = self.formulaire(**self.donnees(
            extrait_de=self.parent.pk, type_extrait=Oeuvre.ACTE))
        self.assertErreurs(form, 'type_extrait', 'numero_extrait')

    def test_numero_d_extrait_sans_type(self):
        form = self.formulaire(**self.donnees(
            extrait_de=self.parent.pk, numero_extrait='1'))
        self.assertErreurs(form, 'type_extrait', 'numero_extrait')

    def test_extrait_sans_oeuvre_mere(self):
        form = self.formulaire(**self.donnees(
            type_extrait=Oeuvre.ACTE, numero_extrait='1'))
        self.assertErreurs(
            form, 'extrait_de', 'type_extrait', 'numero_extrait')

    def test_genre_et_tempo_refuses_pour_un_extrait_affiche(self):
        form = self.formulaire(
            extrait_de=self.parent.pk, type_extrait=Oeuvre.ACTE,
            numero_extrait='1', genre=self.genre.pk, tempo='Largo',
            etat=self.etat.pk)
        self.assertErreurs(form, 'genre', 'tempo', 'type_extrait')

    def test_genre_et_tempo_permis_pour_un_extrait_cache(self):
        for type_extrait in Oeuvre.TYPES_EXTRAIT_CACHES:
            with self.subTest(type_extrait=type_extrait):
                form = self.formulaire(
                    extrait_de=self.parent.pk, type_extrait=type_extrait,
                    numero_extrait='1', genre=self.genre.pk, tempo='Largo',
                    etat=self.etat.pk)
                self.assertErreurs(form)

    def test_creation_sans_type(self):
        for champ, valeur in (
            ('creation_date', '1875-03-03'),
            ('creation_date_approx', 'en 1875'),
            ('creation_heure_approx', 'le soir'),
            ('creation_lieu_approx', 'Paris'),
        ):
            with self.subTest(champ=champ):
                form = self.formulaire(**self.donnees(**{
                    champ: valeur,
                    **({'creation_date': '1875-03-03'}
                       if champ == 'creation_date_approx' else {})}))
                self.assertErreurs(form, 'creation_type')

    def test_creation_avec_type(self):
        form = self.formulaire(**self.donnees(
            creation_date='1875-03-03', creation_type=2))
        self.assertErreurs(form)

    def test_date_de_creation_approximative_sans_date(self):
        form = self.formulaire(**self.donnees(
            creation_date_approx='en 1875', creation_type=2))
        self.assertErreurs(form, 'creation_date', 'creation_date_approx')

    def test_ambitus(self):
        form = self.formulaire(**self.donnees(
            ambitus_0_0='0', ambitus_0_1='4',
            ambitus_1_0='7', ambitus_1_1='4'))
        self.assertErreurs(form)
        self.assertEqual(form.cleaned_data['ambitus'], Int4Range(60, 67, '[]'))

    # An empty ambitus must not store an unbounded range: the column is
    # nullable, and a null filter would miss it.
    def test_sans_ambitus(self):
        form = self.formulaire(**self.donnees())
        self.assertErreurs(form)
        self.assertIsNone(form.cleaned_data['ambitus'])

    def test_sans_ambitus_enregistre_null(self):
        form = self.formulaire(**self.donnees(titre='Sans ambitus'))
        self.assertErreurs(form)
        oeuvre = form.save()
        oeuvre.refresh_from_db()
        self.assertIsNone(oeuvre.ambitus)

    def test_ambitus_effacable(self):
        oeuvre = Oeuvre.objects.create(
            titre='Avec ambitus', etat=self.etat,
            ambitus=Int4Range(60, 67, '[]'))
        form = self.formulaire(instance=oeuvre, **self.donnees(
            titre='Avec ambitus'))
        self.assertErreurs(form)
        form.save()
        oeuvre.refresh_from_db()
        self.assertIsNone(oeuvre.ambitus)

    def test_ambitus_incomplet(self):
        form = self.formulaire(**self.donnees(
            ambitus_0_0='0', ambitus_0_1='4'))
        self.assertErreurs(form, 'ambitus')


class MigrationAmbitusVideTestCase(TestCase):
    def test_ambitus_sans_bornes_devient_null(self):
        migration = import_module(
            'libretto.migrations.0068_empty_ambitus_to_null').Migration
        illimite = Oeuvre.objects.create(titre='Illimité')
        vide = Oeuvre.objects.create(titre='Vide')
        reel = Oeuvre.objects.create(titre='Réel')
        Oeuvre.objects.filter(pk=illimite.pk).update(
            ambitus=Int4Range(None, None))
        Oeuvre.objects.filter(pk=vide.pk).update(ambitus=Int4Range(empty=True))
        Oeuvre.objects.filter(pk=reel.pk).update(
            ambitus=Int4Range(60, 67, '[]'))

        with connection.cursor() as cursor:
            cursor.execute(migration.operations[0].sql)

        illimite.refresh_from_db()
        vide.refresh_from_db()
        reel.refresh_from_db()
        self.assertIsNone(illimite.ambitus)
        self.assertTrue(vide.ambitus.isempty)
        self.assertEqual(reel.ambitus, Int4Range(60, 68))


class ElementDeDistributionFormTestCase(FormulaireTestCase):
    form_class = ElementDeDistributionForm

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.individu = Individu.objects.create(nom='Dupont', etat=cls.etat)
        cls.ensemble = Ensemble.objects.create(nom='Orchestre', etat=cls.etat)
        cls.oeuvre = Oeuvre.objects.create(titre='Carmen', etat=cls.etat)
        cls.partie = Partie.objects.create(
            nom='Carmen', type=Partie.ROLE, oeuvre=cls.oeuvre, etat=cls.etat)
        cls.profession_libre = Profession.objects.create(
            nom='chef d’orchestre', etat=cls.etat)
        cls.profession_liee = Profession.objects.create(
            nom='chanteur', etat=cls.etat)
        cls.partie.professions.add(cls.profession_liee)
        cls.evenement = Evenement.objects.create(
            debut_date=date(2000, 1, 1), etat=cls.etat)

    def formulaire(self, **donnees):
        # The database requires an event or a programme element.
        return super().formulaire(evenement=self.evenement.pk, **donnees)

    def test_individu_seul(self):
        self.assertErreurs(self.formulaire(individu=self.individu.pk))

    def test_ensemble_seul(self):
        self.assertErreurs(self.formulaire(ensemble=self.ensemble.pk))

    def test_ni_individu_ni_ensemble(self):
        self.assertErreurs(self.formulaire(), 'individu', 'ensemble')

    def test_individu_et_ensemble(self):
        form = self.formulaire(
            individu=self.individu.pk, ensemble=self.ensemble.pk)
        self.assertErreurs(form, 'individu', 'ensemble')

    def test_partie_et_profession(self):
        form = self.formulaire(
            individu=self.individu.pk, partie=self.partie.pk,
            profession=self.profession_libre.pk)
        self.assertErreurs(form, 'partie', 'profession')

    def test_partie_seule(self):
        form = self.formulaire(
            individu=self.individu.pk, partie=self.partie.pk)
        self.assertErreurs(form)

    def test_profession_sans_roles_lies(self):
        form = self.formulaire(
            individu=self.individu.pk, profession=self.profession_libre.pk)
        self.assertErreurs(form)

    def test_profession_liee_a_un_role(self):
        form = self.formulaire(
            individu=self.individu.pk, profession=self.profession_liee.pk)
        self.assertErreurs(form, 'profession')


class SourceFormTestCase(FormulaireTestCase):
    form_class = SourceForm

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.type = TypeDeSource.objects.create(nom='compte rendu')
        cls.parent = Source.objects.create(
            type=cls.type, titre='Recueil', etat=cls.etat)

    def donnees(self, **donnees):
        return {
            'type': self.type.pk, 'etat': self.etat.pk,
            'date_publication': '2000-01-01', **donnees,
        }

    def test_titre_seul(self):
        self.assertErreurs(self.formulaire(**self.donnees(titre='Journal')))

    def test_rien_d_identifiant(self):
        form = self.formulaire(**self.donnees())
        self.assertErreurs(
            form, 'parent', 'position', 'titre', 'lieu_conservation', 'cote')

    def test_lieu_de_conservation_et_cote(self):
        form = self.formulaire(**self.donnees(
            lieu_conservation='Archives', cote='A 1'))
        self.assertErreurs(form)

    def test_lieu_de_conservation_sans_cote(self):
        form = self.formulaire(**self.donnees(
            titre='Journal', lieu_conservation='Archives'))
        self.assertErreurs(form, 'lieu_conservation', 'cote')

    def test_cote_sans_lieu_de_conservation(self):
        form = self.formulaire(**self.donnees(titre='Journal', cote='A 1'))
        self.assertErreurs(form, 'lieu_conservation', 'cote')

    def test_parent_et_position(self):
        form = self.formulaire(**self.donnees(
            parent=self.parent.pk, position=3))
        self.assertErreurs(form)

    def test_parent_sans_position(self):
        form = self.formulaire(**self.donnees(parent=self.parent.pk))
        self.assertErreurs(
            form, 'position', 'titre', 'lieu_conservation', 'cote')

    def test_date_approximative_sans_date(self):
        form = self.formulaire(**self.donnees(
            titre='Journal', date_approx='vers 1800'))
        self.assertErreurs(form, 'date', 'date_approx')

    def test_date_et_date_approximative(self):
        form = self.formulaire(**self.donnees(
            titre='Journal', date='1800-01-01', date_approx='vers 1800'))
        self.assertErreurs(form)


class SaisonFormTestCase(FormulaireTestCase):
    form_class = SaisonForm

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        nature = NatureDeLieu.objects.create(nom='salle')
        cls.lieu = Lieu.objects.create(
            nom='Opéra', nature=nature, etat=cls.etat)
        cls.ensemble = Ensemble.objects.create(nom='Orchestre', etat=cls.etat)
        cls.autre_ensemble = Ensemble.objects.create(
            nom='Chœur', etat=cls.etat)
        cls.saison = Saison.objects.create(
            ensemble=cls.ensemble, debut=date(2000, 9, 1),
            fin=date(2001, 6, 30))

    def donnees(self, debut, fin, **donnees):
        donnees.setdefault('ensemble', self.ensemble.pk)
        return {'debut': debut, 'fin': fin, **donnees}

    def assertErreurGlobale(self, form, texte):
        self.assertErreurs(form, '__all__')
        self.assertEqual(len(form.non_field_errors()), 1)
        self.assertIn(texte, form.non_field_errors()[0])

    def test_saison_d_ensemble(self):
        form = self.formulaire(**self.donnees('2002-09-01', '2003-06-30'))
        self.assertErreurs(form)
        self.assertEqual(form.non_field_errors(), [])

    def test_saison_de_lieu(self):
        form = self.formulaire(**self.donnees(
            '2002-09-01', '2003-06-30', ensemble='', lieu=self.lieu.pk))
        self.assertErreurs(form)
        self.assertEqual(form.non_field_errors(), [])

    def test_ni_ensemble_ni_lieu(self):
        form = self.formulaire(**self.donnees(
            '2002-09-01', '2003-06-30', ensemble=''))
        self.assertErreurGlobale(form, 'Vous devez remplir')

    def test_ensemble_et_lieu(self):
        form = self.formulaire(**self.donnees(
            '2002-09-01', '2003-06-30', lieu=self.lieu.pk))
        self.assertErreurGlobale(form, 'Vous devez remplir')

    def test_fin_avant_debut(self):
        form = self.formulaire(**self.donnees('2003-06-30', '2002-09-01'))
        self.assertErreurGlobale(form, 'La fin ne peut précéder le début')

    def test_une_seule_journee(self):
        form = self.formulaire(**self.donnees('2002-09-01', '2002-09-01'))
        self.assertErreurs(form)
        self.assertEqual(form.non_field_errors(), [])

    def test_exactement_un_an(self):
        form = self.formulaire(**self.donnees('2002-01-01', '2003-01-01'))
        self.assertErreurs(form)
        self.assertEqual(form.non_field_errors(), [])

    def test_plus_d_un_an(self):
        form = self.formulaire(**self.donnees('2002-01-01', '2003-01-02'))
        self.assertErreurGlobale(form, 'ne peut excéder un an')

    def test_saison_chevauchant_le_debut(self):
        form = self.formulaire(**self.donnees('2000-01-01', '2000-10-01'))
        self.assertErreurGlobale(form, 'Une saison existe déjà')

    def test_saison_chevauchant_la_fin(self):
        form = self.formulaire(**self.donnees('2001-05-01', '2001-12-01'))
        self.assertErreurGlobale(form, 'Une saison existe déjà')

    def test_saison_incluse(self):
        form = self.formulaire(**self.donnees('2000-11-01', '2000-12-01'))
        self.assertErreurGlobale(form, 'Une saison existe déjà')

    def test_saison_englobante(self):
        form = self.formulaire(**self.donnees('2000-08-01', '2001-07-31'))
        self.assertErreurGlobale(form, 'Une saison existe déjà')

    def test_saison_commencant_le_dernier_jour(self):
        form = self.formulaire(**self.donnees('2001-06-30', '2001-08-01'))
        self.assertErreurGlobale(form, 'Une saison existe déjà')

    def test_saison_commencant_le_lendemain(self):
        form = self.formulaire(**self.donnees('2001-07-01', '2002-06-30'))
        self.assertErreurs(form)
        self.assertEqual(form.non_field_errors(), [])

    def test_meme_periode_pour_un_autre_ensemble(self):
        form = self.formulaire(**self.donnees(
            '2000-09-01', '2001-06-30', ensemble=self.autre_ensemble.pk))
        self.assertErreurs(form)
        self.assertEqual(form.non_field_errors(), [])

    def test_meme_periode_pour_un_lieu(self):
        form = self.formulaire(**self.donnees(
            '2000-09-01', '2001-06-30', ensemble='', lieu=self.lieu.pk))
        self.assertErreurs(form)
        self.assertEqual(form.non_field_errors(), [])

    def test_modifier_la_saison_existante(self):
        form = self.formulaire(
            instance=self.saison, **self.donnees('2000-09-02', '2001-06-29'))
        self.assertErreurs(form)
        self.assertEqual(form.non_field_errors(), [])

    # A missing date is a field error, not a crash.
    def test_date_manquante(self):
        form = self.formulaire(**self.donnees('', '2003-06-30'))
        self.assertErreurs(form, 'debut')

    def test_fin_manquante(self):
        form = self.formulaire(**self.donnees('2002-09-01', ''))
        self.assertErreurs(form, 'fin')

    def test_date_invalide(self):
        form = self.formulaire(**self.donnees('2002-13-45', '2003-06-30'))
        self.assertErreurs(form, 'debut')

    # The admin shows the ensemble as a text box for its id.
    def test_ensemble_inconnu_avec_un_lieu(self):
        form = self.formulaire(**self.donnees(
            '2002-09-01', '2003-06-30', ensemble=999999, lieu=self.lieu.pk))
        self.assertErreurs(form, 'ensemble')


class LieuAdminFormTestCase(FormulaireTestCase):
    form_class = LieuAdminForm

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.nature = NatureDeLieu.objects.create(nom='ville')

    def assertPoint(self, geometrie, x, y):
        self.assertEqual(geometrie.coords, (x, y))
        self.assertEqual(geometrie.srid, 4326)

    def donnees(self, **donnees):
        return {
            'nom': 'Paris', 'nature': self.nature.pk, 'etat': self.etat.pk,
            **donnees,
        }

    def test_sans_position(self):
        form = self.formulaire(**self.donnees())
        self.assertErreurs(form)
        self.assertIsNone(form.cleaned_data['geometry'])

    def test_latitude_et_longitude_remplissent_la_geometrie(self):
        form = self.formulaire(**self.donnees(
            latitude='48.85', longitude='2.35'))
        self.assertErreurs(form)
        self.assertPoint(form.cleaned_data['geometry'], 2.35, 48.85)

    def test_latitude_seule(self):
        form = self.formulaire(**self.donnees(latitude='48.85'))
        self.assertErreurs(form)
        self.assertIsNone(form.cleaned_data['geometry'])

    def test_coordonnees_hors_limites(self):
        for champ, valeur in (
            ('latitude', '91'), ('latitude', '-91'),
            ('longitude', '181'), ('longitude', '-181'),
        ):
            with self.subTest(champ=champ, valeur=valeur):
                form = self.formulaire(**self.donnees(**{champ: valeur}))
                self.assertErreurs(form, champ)

    def test_coordonnees_aux_limites(self):
        form = self.formulaire(**self.donnees(
            latitude='90', longitude='-180'))
        self.assertErreurs(form)
        self.assertPoint(form.cleaned_data['geometry'], -180, 90)

    def test_geometrie_saisie_a_la_main_est_conservee(self):
        form = self.formulaire(**self.donnees(
            geometry='SRID=4326;POINT (10 20)', latitude='48.85',
            longitude='2.35'))
        self.assertErreurs(form)
        self.assertPoint(form.cleaned_data['geometry'], 10, 20)

    def test_nouvelles_coordonnees_remplacent_la_geometrie_inchangee(self):
        lieu = Lieu.objects.create(
            nom='Rouen', nature=self.nature, etat=self.etat,
            geometry=Point(1.09, 49.44, srid=4326))
        lieu.refresh_from_db()
        form = self.formulaire(instance=lieu, **self.donnees(
            nom='Rouen', geometry=lieu.geometry.ewkt,
            latitude='48.85', longitude='2.35'))
        self.assertErreurs(form)
        self.assertPoint(form.cleaned_data['geometry'], 2.35, 48.85)

    def test_coordonnees_inchangees_gardent_la_geometrie(self):
        lieu = Lieu.objects.create(
            nom='Rouen', nature=self.nature, etat=self.etat,
            geometry=Point(1.09, 49.44, srid=4326))
        lieu.refresh_from_db()
        form = self.formulaire(instance=lieu, **self.donnees(
            nom='Rouen', geometry=lieu.geometry.ewkt,
            latitude='49.44', longitude='1.09'))
        self.assertErreurs(form)
        self.assertPoint(form.cleaned_data['geometry'], 1.09, 49.44)

    def test_la_geometrie_remplit_les_champs_initiaux(self):
        lieu = Lieu.objects.create(
            nom='Rouen', nature=self.nature, etat=self.etat,
            geometry=Point(1.09, 49.44, srid=4326))
        lieu.refresh_from_db()
        form = self.formulaire(instance=lieu)
        self.assertEqual(form.initial['longitude'], 1.09)
        self.assertEqual(form.initial['latitude'], 49.44)


class ModelesCleanTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.etat = Etat.objects.create(nom='test public', public=True)
        cls.nature = NatureDeLieu.objects.create(nom='ville')
        cls.lieu = Lieu.objects.create(
            nom='Paris', nature=cls.nature, etat=cls.etat)
        cls.individu = Individu.objects.create(nom='Dupont', etat=cls.etat)
        cls.autre_individu = Individu.objects.create(
            nom='Durand', etat=cls.etat)
        cls.oeuvre = Oeuvre.objects.create(titre='Carmen', etat=cls.etat)
        cls.autre_oeuvre = Oeuvre.objects.create(
            titre='Lakmé', etat=cls.etat)
        cls.profession = Profession.objects.create(
            nom='compositeur', etat=cls.etat)

    def assertChampsEnErreur(self, objet, *champs):
        with self.assertRaises(ValidationError) as cm:
            objet.clean()
        self.assertEqual(set(cm.exception.message_dict), set(champs))

    def assertErreurSansChamp(self, objet):
        with self.assertRaises(ValidationError) as cm:
            objet.clean()
        self.assertFalse(hasattr(cm.exception, 'error_dict'))

    # Partie

    def test_partie_premier_interprete_d_un_instrument(self):
        partie = Partie(
            nom='violon', type=Partie.INSTRUMENT,
            premier_interprete=self.individu)
        self.assertChampsEnErreur(partie, 'premier_interprete')

    def test_partie_premier_interprete_d_un_role_sans_oeuvre(self):
        partie = Partie(
            nom='Carmen', type=Partie.ROLE, premier_interprete=self.individu)
        self.assertChampsEnErreur(partie, 'premier_interprete')

    def test_partie_premier_interprete_d_un_role_d_une_oeuvre(self):
        Partie(
            nom='Carmen', type=Partie.ROLE, oeuvre=self.oeuvre,
            premier_interprete=self.individu).clean()

    def test_partie_sans_premier_interprete(self):
        Partie(nom='violon', type=Partie.INSTRUMENT).clean()

    # ParenteDOeuvres

    def setUp(self):
        self.type_parente_oeuvres = TypeDeParenteDOeuvres.objects.create(
            nom='adaptation', nom_relatif='adapté de')

    def test_parente_d_oeuvres_avec_elle_meme(self):
        parente = ParenteDOeuvres(
            type=self.type_parente_oeuvres, mere=self.oeuvre,
            fille=self.oeuvre)
        self.assertErreurSansChamp(parente)

    def test_parente_d_oeuvres_dans_le_sens_inverse(self):
        ParenteDOeuvres.objects.create(
            type=self.type_parente_oeuvres, mere=self.oeuvre,
            fille=self.autre_oeuvre)
        parente = ParenteDOeuvres(
            type=self.type_parente_oeuvres, mere=self.autre_oeuvre,
            fille=self.oeuvre)
        self.assertErreurSansChamp(parente)

    def test_parente_d_oeuvres_valide(self):
        ParenteDOeuvres.objects.create(
            type=self.type_parente_oeuvres, mere=self.oeuvre,
            fille=self.autre_oeuvre)
        ParenteDOeuvres(
            type=self.type_parente_oeuvres, mere=self.oeuvre,
            fille=self.autre_oeuvre).clean()

    def test_parente_d_oeuvres_incomplete(self):
        ParenteDOeuvres().clean()

    # Auteur

    def test_auteur_d_une_oeuvre_sans_profession(self):
        auteur = Auteur(oeuvre=self.oeuvre, individu=self.individu)
        self.assertChampsEnErreur(auteur, 'profession')

    def test_auteur_sans_individu_ni_ensemble(self):
        auteur = Auteur(oeuvre=self.oeuvre, profession=self.profession)
        self.assertChampsEnErreur(auteur, 'individu', 'ensemble')

    def test_auteur_avec_individu_et_ensemble(self):
        ensemble = Ensemble.objects.create(nom='Orchestre', etat=self.etat)
        auteur = Auteur(
            oeuvre=self.oeuvre, profession=self.profession,
            individu=self.individu, ensemble=ensemble)
        self.assertChampsEnErreur(auteur, 'individu', 'ensemble')

    def test_auteur_ajoute_la_profession_a_l_individu(self):
        self.assertFalse(self.individu.professions.exists())
        Auteur(
            oeuvre=self.oeuvre, profession=self.profession,
            individu=self.individu).clean()
        self.assertEqual(
            list(self.individu.professions.all()), [self.profession])

    def test_auteur_d_un_ensemble_n_ajoute_rien(self):
        ensemble = Ensemble.objects.create(nom='Orchestre', etat=self.etat)
        Auteur(
            oeuvre=self.oeuvre, profession=self.profession,
            ensemble=ensemble).clean()
        self.assertFalse(Profession.individus.through.objects.exists())

    def test_auteur_d_une_source_sans_profession(self):
        source = Source.objects.create(
            type=TypeDeSource.objects.create(nom='lettre'), titre='Lettre',
            etat=self.etat)
        Auteur(source=source, individu=self.individu).clean()
        self.assertFalse(self.individu.professions.exists())

    # ParenteDIndividus

    def test_parente_d_individus_avec_lui_meme(self):
        type_parente = TypeDeParenteDIndividus.objects.create(
            nom='père', nom_relatif='fils')
        parente = ParenteDIndividus(
            type=type_parente, parent=self.individu, enfant=self.individu)
        self.assertErreurSansChamp(parente)

    def test_parente_d_individus_valide(self):
        type_parente = TypeDeParenteDIndividus.objects.create(
            nom='père', nom_relatif='fils')
        ParenteDIndividus(
            type=type_parente, parent=self.individu,
            enfant=self.autre_individu).clean()

    def test_parente_d_individus_incomplete(self):
        ParenteDIndividus().clean()

    # Individu

    def test_individu_decede_avant_sa_naissance(self):
        individu = Individu(
            nom='Dupont', naissance_date=date(1800, 1, 2),
            deces_date=date(1800, 1, 1))
        self.assertChampsEnErreur(individu, 'naissance_date', 'deces_date')

    def test_individu_decede_le_jour_de_sa_naissance(self):
        Individu(
            nom='Dupont', naissance_date=date(1800, 1, 1),
            deces_date=date(1800, 1, 1)).clean()

    def test_individu_avec_une_seule_date(self):
        Individu(nom='Dupont', deces_date=date(1800, 1, 1)).clean()
        Individu(nom='Dupont', naissance_date=date(1800, 1, 1)).clean()

    def test_individu_avec_isni_et_sans_isni(self):
        individu = Individu(
            nom='Dupont', isni='0000000121269154', sans_isni=True)
        self.assertChampsEnErreur(individu, 'isni', 'sans_isni')

    def test_individu_avec_isni(self):
        Individu(nom='Dupont', isni='0000000121269154').clean()

    def test_individu_sans_isni(self):
        Individu(nom='Dupont', sans_isni=True).clean()

    # Evenement

    def test_evenement_avec_lieu_de_fin_sans_lieu_de_debut(self):
        evenement = Evenement(debut_date=date(2000, 1, 1), fin_lieu=self.lieu)
        self.assertErreurSansChamp(evenement)

    def test_evenement_avec_les_deux_lieux(self):
        Evenement(
            debut_date=date(2000, 1, 1), debut_lieu=self.lieu,
            fin_lieu=self.lieu).clean()

    def test_evenement_avec_lieu_de_debut_seul(self):
        Evenement(debut_date=date(2000, 1, 1), debut_lieu=self.lieu).clean()

    def test_evenement_sans_lieu(self):
        Evenement(debut_date=date(2000, 1, 1)).clean()

    # Lieu

    def test_lieu_parent_de_lui_meme(self):
        self.lieu.parent = self.lieu
        self.assertErreurSansChamp(self.lieu)

    def test_lieu_avec_un_autre_parent(self):
        Lieu(nom='Opéra', nature=self.nature, parent=self.lieu).clean()

    def test_lieu_sans_parent(self):
        self.lieu.clean()

    # Source

    def source(self, **champs):
        return Source(
            type=TypeDeSource.objects.get_or_create(nom='fichier')[0],
            titre='Fichier', fichier='files/test.bin', **champs)

    def test_source_refuse_un_fichier_audio(self):
        with patch.object(FileAnalyzer, 'type', FileAnalyzer.AUDIO):
            source = self.source()
            with self.assertRaises(ValidationError) as cm:
                source.clean()
        self.assertEqual(set(cm.exception.message_dict), {'fichier'})
        self.assertIn('audio', cm.exception.message_dict['fichier'][0])

    def test_source_refuse_un_fichier_video(self):
        with patch.object(FileAnalyzer, 'type', FileAnalyzer.VIDEO):
            source = self.source()
            with self.assertRaises(ValidationError) as cm:
                source.clean()
        self.assertEqual(set(cm.exception.message_dict), {'fichier'})
        self.assertIn('vidéo', cm.exception.message_dict['fichier'][0])

    def test_source_accepte_une_image_ou_un_autre_fichier(self):
        for type_fichier in (FileAnalyzer.IMAGE, FileAnalyzer.OTHER):
            with self.subTest(type_fichier=type_fichier), \
                    patch.object(FileAnalyzer, 'type', type_fichier):
                source = self.source()
                source.clean()
                self.assertEqual(source.type_fichier, type_fichier)

    def test_source_sans_fichier(self):
        source = Source(
            type=TypeDeSource.objects.create(nom='journal'), titre='Journal')
        source.clean()
        self.assertIsNone(source.type_fichier)
