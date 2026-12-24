import unittest

import numpy as np

from neige import NOM, assembler, choisir, taille, visible


def image(valeurs):
    return np.array([valeurs], "uint8")


class Neige(unittest.TestCase):
    def test_nom(self):
        self.assertEqual(NOM.fullmatch("CLMS_WSI_FSC_020m_T30TYN_20261223T110914_S2B_V200").groups()[1:4], ("2026", "12", "23"))

    def test_visible(self):
        self.assertEqual(visible(image([0, 100, 205, 210])), 0.75)

    def test_assembler(self):
        neige, qualite = assembler([(image([80, 205, 255, 205]), image([0, 3, 255, 3])), (image([10, 40, 205, 255]), image([1, 1, 3, 255]))])
        self.assertEqual(neige.tolist(), [[80, 40, 205, 205]])
        self.assertEqual(qualite.tolist(), [[0, 1, 3, 3]])

    def test_choisir_le_plus_recent_assez_degage(self):
        jours = [("2026-12-23", [205, 205, 205, 50]), ("2026-12-15", [0, 100, 205, 205]), ("2026-12-10", [0, 0, 0, 0])]
        lire = lambda valeurs: (image(valeurs), image([0] * 4))
        self.assertEqual(choisir(jours, lire)[1], "2026-12-15")
        self.assertEqual(choisir(jours[:1], lire)[1], "2026-12-23")

    def test_taille(self):
        largeur, hauteur = taille((-0.542, 42.768, -0.328, 42.922))
        self.assertTrue(850 < largeur < 890 and 840 < hauteur < 870)


if __name__ == "__main__":
    unittest.main()
