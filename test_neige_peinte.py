import os
import tempfile
import unittest

import numpy as np
from PIL import Image

import neige_peinte as peinte


class NeigePeinte(unittest.TestCase):
    def setUp(self):
        # Un versant de 1 000 à 3 000 m, enneigé au-dessus de 2 000 m, dont la moitié droite est sous les nuages.
        self.altitudes = np.tile(np.linspace(3000, 1000, 512, dtype="float32")[:, None], (1, 512))
        self.neige = np.where(self.altitudes > 2000, 100, 0).astype("uint8")
        self.neige[:, 256:] = 205
        self.qualite = np.zeros_like(self.neige)

    def test_estime_sous_les_nuages(self):
        part, vu, jours = peinte.assembler([("2026-12-29", self.neige, self.qualite)], self.altitudes)
        self.assertFalse(vu[:, 256:].any())
        self.assertGreater(part[60, 480], 0.95)
        self.assertLess(part[450, 480], 0.05)
        self.assertEqual(jours, ["2026-12-29"])

    def test_la_mesure_la_plus_recente_gagne(self):
        ancienne = np.full_like(self.neige, 100)
        part, vu, jours = peinte.assembler([("2026-12-29", self.neige, self.qualite), ("2026-12-26", ancienne, self.qualite)], self.altitudes)
        self.assertEqual(part[450, 100], 0)
        self.assertEqual(part[450, 480], 1)
        self.assertEqual(jours, ["2026-12-29", "2026-12-26"])
        self.assertTrue(vu.all())

    def test_rien_vu(self):
        self.assertIsNone(peinte.assembler([("2026-12-29", np.full_like(self.neige, 205), self.qualite)], self.altitudes)[0])

    def test_une_mesure_douteuse_ne_compte_pas(self):
        self.assertFalse(peinte.nettoyer(self.neige, np.full_like(self.neige, 3)).any())

    def test_tuiles(self):
        self.assertEqual(peinte.tuiles_de(["816-602"]), {(1020, 752), (1021, 752), (1020, 753), (1021, 753)})
        with tempfile.TemporaryDirectory() as dossier:
            peinte.decouper(dossier, np.full((512, 1024), 0.5, "float32"), (1020, 752), [(1020, 752), (1021, 752)])
            self.assertEqual(np.asarray(Image.open(f"{dossier}/neige/peinte/11/1021/752.png"))[0, 0], 128)
            loin = np.asarray(Image.open(f"{dossier}/neige/peinte/10/510/376.png"))
            self.assertEqual((loin[10, 10], loin[400, 10]), (128, 0))
            self.assertTrue(os.path.exists(f"{dossier}/neige/peinte/6/31/23.png"))


if __name__ == "__main__":
    unittest.main()
