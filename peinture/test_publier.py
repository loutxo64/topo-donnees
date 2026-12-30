import json
import os
import tempfile
import unittest

import numpy as np
from PIL import Image

import publier


def poser(dossier, cle, couleur, alpha=255):
    tuile = np.full((512, 512, 4), (*couleur, alpha), "uint8")
    publier.ecrire(f"{dossier}/{cle}", tuile)


class Publier(unittest.TestCase):
    def setUp(self):
        racine = tempfile.TemporaryDirectory()
        self.addCleanup(racine.cleanup)
        self.dossier = racine.name

    def test_vue_de_loin_garde_le_voisin_deja_en_ligne(self):
        poser(self.dossier, "gouache/ete/13/4080/3010.webp", (200, 40, 40))
        en_ligne = tempfile.mkdtemp()
        poser(en_ligne, "gouache/ete/13/4081/3010.webp", (40, 40, 200))
        relire = lambda cle: open(f"{en_ligne}/{cle}", "rb").read() if os.path.exists(f"{en_ligne}/{cle}") else None
        publier.vues_de_loin(self.dossier, "ete", relire)
        tuile = np.asarray(Image.open(f"{self.dossier}/gouache/ete/12/2040/1505.webp").convert("RGBA")).astype(int)
        self.assertLess(abs(tuile[100, 100, 0] - 200), 6)
        self.assertLess(abs(tuile[100, 400, 2] - 200), 6)
        self.assertEqual(tuile[400, 100, 3], 0)
        self.assertTrue(os.path.exists(f"{self.dossier}/gouache/ete/6/31/23.webp"))

    def test_sommaire(self):
        poser(self.dossier, "gouache/ete/15/16340/12040.webp", (1, 2, 3))
        poser(self.dossier, "gouache/ete/16/32680/24080.webp", (1, 2, 3))
        ancien = {"secteurs": {"817-602": {"automne": ["x", 1]}, "1-1": {"ete": ["y", 2]}}}
        sommaire = publier.resumer(self.dossier, ancien)
        self.assertEqual(set(sommaire["secteurs"]["817-602"]), {"automne", "ete"})
        self.assertEqual(sommaire["secteurs"]["1-1"], {"ete": ["y", 2]})
        self.assertEqual(set(sommaire["coeurs"]), {"817-602"})
        self.assertEqual(json.loads(json.dumps(sommaire)), sommaire)
        self.assertEqual(publier.resumer(self.dossier, sommaire), sommaire)


if __name__ == "__main__":
    unittest.main()
