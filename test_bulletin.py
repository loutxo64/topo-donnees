import base64
import unittest

from bulletin import acces, est_identifiant, est_tronquee, lire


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

    def test_acces(self):
        self.assertTrue(est_identifiant(base64.b64encode(b"client:secret").decode()))
        for autre in ("a.b.c", "pas une cle", base64.b64encode(b"sans separateur").decode()):
            self.assertFalse(est_identifiant(autre))
        debut = base64.urlsafe_b64encode(b'{"alg":"RS256","typ":"JWT"}').decode().rstrip("=")
        self.assertTrue(est_tronquee(debut))
        self.assertFalse(est_identifiant(debut) or est_tronquee(f"{debut}.b.c"))
        self.assertEqual(acces("a.b.c"), {"apikey": "a.b.c"})


if __name__ == "__main__":
    unittest.main()
