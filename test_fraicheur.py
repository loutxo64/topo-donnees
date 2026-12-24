import unittest
from datetime import datetime

from fraicheur import a_jour

SOIR = datetime(2026, 12, 24, 17, 0)


class Fraicheur(unittest.TestCase):
    def test_bulletin_du_jour_deja_en_ligne(self):
        self.assertTrue(a_jour(["2026-12-25T18:00:00", "2026-12-25T18:00:00"], SOIR))

    def test_un_massif_en_retard(self):
        self.assertFalse(a_jour(["2026-12-25T18:00:00", "2026-12-24T18:00:00"], SOIR))

    def test_bulletin_absent_ou_non_verifie(self):
        self.assertFalse(a_jour(["2026-12-25T18:00:00", None], SOIR))
        self.assertFalse(a_jour([], SOIR))


if __name__ == "__main__":
    unittest.main()
