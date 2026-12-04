from django.test import SimpleTestCase

from dezede.reversion_history import readable_comment


class ReadableCommentTestCase(SimpleTestCase):
    def testReadableComments(self):
        self.assertEqual(readable_comment('[{"added": {}}]'), 'Ajout')
        self.assertEqual(readable_comment('[]'), 'Aucun champ modifié')
        self.assertEqual(
            readable_comment('[{"changed": {"fields": ["notes_publiques", '
                             '"etat"]}}]'),
            'Modification (notes publiques, etat)')
        self.assertEqual(
            readable_comment(
                '[{"added": {}}, {"added": {"name": "source evenement", '
                '"object": "SourceEvenement object"}}]'),
            'Ajout. Ajout de source evenement')
        self.assertEqual(
            readable_comment('Ajout. Ajout de source evenement « '
                             'SourceEvenement object (12) ».'),
            'Ajout. Ajout de source evenement')
        self.assertEqual(readable_comment('Modification de Notes.'),
                         'Modification de Notes')
        self.assertTrue(readable_comment('x' * 500).endswith('…'))

    def testOldCommentsAreWorded(self):
        cases = [
            # (what the old admin wrote, what the History shows)
            ('Ajout. Ajout de élément de programme « Mussard (M.) dit '
             'Naâman [poète], Mon amour, chanson ».',
             'Ajout. Ajout d’élément de programme « Mussard (M.) dit Naâman '
             '[poète], Mon amour, chanson »'),
            ('Modification de Notes publiques. Modification de  pour l’objet '
             'élément de programme « Chaminade (C.), Duos ».',
             'Modification de Notes publiques. Modification d’élément de '
             'programme « Chaminade (C.), Duos »'),
            ('Modification de  pour l’objet élément de distribution « Un ».',
             'Modification d’élément de distribution « Un »'),
            ('Modification de Œuvre pour l’objet élément de programme « X ».',
             'Modification d’Œuvre pour l’objet élément de programme « X »'),
            ('Modification de État.', 'Modification d’État'),
            ('Modification de Individu pour l’objet auteur « Un ».',
             'Modification d’Individu pour l’objet auteur « Un »'),
            ('Ajout de auteur « Un ». Ajout de pupitre « Concerto de Amour ».',
             'Ajout d’auteur « Un ». Ajout de pupitre « Concerto de Amour »'),
            ('Suppression de élément de programme « Un ».',
             'Suppression d’élément de programme « Un »'),
            ('Ajout de source evenement « SourceEvenement object (12) ».',
             'Ajout de source evenement'),
            ('Modification de Notes publiques et Notes privées.',
             'Modification de Notes publiques et Notes privées'),
            ('Modification de Heure.', 'Modification d’Heure'),
            ('oeuvre modifié pour élément de programme « X ».',
             'oeuvre modifié pour élément de programme « X »'),
            ('Modifié etat.', 'Modifié etat'),
            ('[{"added": {"name": "élément de programme", "object": "X"}}]',
             'Ajout d’élément de programme'),
            ('[{"changed": {"name": "élément de programme", "object": "X", '
             '"fields": []}}]', 'Modification d’élément de programme'),
            ('[{"changed": {"fields": ["etat"]}}, {"deleted": {"name": '
             '"auteur", "object": "X"}}]',
             'Modification (etat). Suppression d’auteur'),
        ]
        for old, shown in cases:
            with self.subTest(old):
                self.assertEqual(readable_comment(old), shown)
