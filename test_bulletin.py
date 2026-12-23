import unittest

from bulletin import lire


def essai(nom):
    with open(f"essais/{nom}.xml", "rb") as fichier:
        return fichier.read()


class Bulletin(unittest.TestCase):
    def test_ossau(self):
        lu = lire(essai("ossau-2026-12-22"), 65)
        self.assertEqual(lu["risque"]["maximum"], 4)
        self.assertEqual((lu["risque"]["bas"], lu["risque"]["basEvolution"]), (4, 3))
        # Champs vides dans ce bulletin : ils doivent rester absents, pas valoir zéro.
        self.assertIsNone(lu["risque"]["haut"])
        self.assertIsNone(lu["risque"]["altitude"])
        self.assertEqual(lu["valableJusqua"], "2026-12-23T18:00:00")
        self.assertEqual(lu["enneigement"]["niveaux"][1], {"altitude": 2000, "nord": 90, "sud": 85})
        self.assertIn("Enneigement", lu["qualite"])

    def test_pelvoux(self):
        lu = lire(essai("pelvoux-2026-12-22"), 16)
        self.assertIn(lu["risque"]["maximum"], range(1, 6))

    def test_mauvais_massif(self):
        with self.assertRaises(ValueError):
            lire(essai("ossau-2026-12-22"), 16)


if __name__ == "__main__":
    unittest.main()
