import base64
import unittest
import xml.etree.ElementTree as ET

from bulletin import acces, est_identifiant, est_tronquee, lire, neige_fraiche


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

    def test_neige_fraiche(self):
        fraiche = lire(essai("ossau-2026-12-22"), 65)["neigeFraiche"]
        self.assertEqual(fraiche["altitude"], 1800)
        # Six jours passés, sans les prévisions du 23 et du 24.
        self.assertEqual([jour["date"] for jour in fraiche["jours"]], [f"2026-12-{n}" for n in range(17, 23)])
        self.assertEqual(fraiche["jours"][-1], {"date": "2026-12-22", "min": 15, "max": 25})
        self.assertIsNone(neige_fraiche(ET.fromstring("<BULLETINS_NEIGE_AVALANCHE/>")))
        absente = neige_fraiche(ET.fromstring('<B><BSH><NEIGEFRAICHE ALTITUDESS="1800"><NEIGE24H DATE="2026-12-22T00:00:00" SS24Min="-1" SS24Max="-1"/></NEIGEFRAICHE></BSH></B>'))
        self.assertEqual(absente["jours"], [{"date": "2026-12-22", "min": None, "max": None}])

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
