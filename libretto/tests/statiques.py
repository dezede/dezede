import re
from pathlib import Path

from django.conf import settings
from django.contrib.staticfiles import finders
from django.test import SimpleTestCase

__all__ = ('FichiersStatiquesTestCase',)

STATIC_TAG = re.compile(r"""{%\s*static\s+(['"])([^'"{}]+)\1""")


class FichiersStatiquesTestCase(SimpleTestCase):
    """Attrape un sous-module Git de libretto/static/ resté vide."""

    @staticmethod
    def trouvé_hors_collecte(chemin):
        # The collected copy, reached through CompressorFinder, would hide an
        # empty submodule.
        racine_collecte = Path(settings.STATIC_ROOT).resolve()
        return any(
            racine_collecte not in Path(trouvé).resolve().parents
            for trouvé in finders.find(chemin, all=True))

    def testFichiersRéférencésDansLesGabaritsExistent(self):
        racine = Path(settings.BASE_DIR)
        chemins = {}
        for gabarit in racine.glob('*/templates/**/*.html'):
            for _, chemin in STATIC_TAG.findall(gabarit.read_text()):
                chemins.setdefault(chemin, gabarit)
        self.assertTrue(chemins)
        manquants = sorted(
            f'{chemin} ({gabarit.relative_to(racine)})'
            for chemin, gabarit in chemins.items()
            if not self.trouvé_hors_collecte(chemin))
        self.assertEqual(manquants, [])
