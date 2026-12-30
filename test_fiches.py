import json
import unittest

import fiches


class Fiches(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open("fiches.json", encoding="utf-8") as fichier:
            cls.donnees = json.load(fichier)

    def test_tous_les_massifs(self):
        massifs = self.donnees["massifs"]
        self.assertEqual({m["avalanche"] for m in massifs.values()}, {*range(1, 24), *range(64, 75)})
        self.assertEqual((massifs["ossau"]["avalanche"], massifs["pelvoux"]["avalanche"]), (65, 16))

    def test_chaque_massif_est_couvert(self):
        gardes = set(self.donnees["secteurs"])
        for cle, massif in self.donnees["massifs"].items():
            self.assertLessEqual(set(massif["secteurs"]), gardes)
            parts = fiches.secteurs(massif["contour"])
            manque = sum(part for secteur, part in parts.items() if secteur not in gardes) / sum(parts.values())
            self.assertLess(manque, 0.01, cle)
            x, y = fiches.tuile(*massif["centre"])
            self.assertIn(f"{int(x) // fiches.COTE}-{int(y) // fiches.COTE}", massif["secteurs"], cle)
            # Déjà en retrait du bord : l'appli y affiche bien ce massif, et non son voisin.
            self.assertEqual(fiches.recule(massif["centre"], massif["contour"], 900), massif["centre"], cle)

    def test_position_et_tuile_sont_inverses(self):
        longitude, latitude = fiches.position(*fiches.tuile(-0.4381, 42.8431))
        self.assertAlmostEqual(longitude, -0.4381, 3)
        self.assertAlmostEqual(latitude, 42.8431, 3)


if __name__ == "__main__":
    unittest.main()
