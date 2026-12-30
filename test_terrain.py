import unittest

import terrain


class Terrain(unittest.TestCase):
    contours = {"a": [[0, 0], [1, 0], [1, 1], [0, 1]], "b": [[2, 0], [3, 0], [3, 1], [2, 1]]}

    def test_dans_un_massif_ou_au_plus_pres(self):
        self.assertEqual(terrain.massif_de(0.5, 0.5, self.contours), "a")
        self.assertEqual(terrain.massif_de(1.2, 0.1, self.contours), "a")
        self.assertEqual(terrain.massif_de(1.9, 0.9, self.contours), "b")


if __name__ == "__main__":
    unittest.main()
