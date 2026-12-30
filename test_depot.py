import gzip
import io
import os
import tempfile
import unittest

import depot


class FauxR2:
    """Stockage en mémoire, avec les seules demandes utiles au dépôt."""

    def __init__(self):
        self.objets, self.ordre = {}, []

    def get_paginator(self, _):
        import hashlib

        contenu = [{"Key": c, "Size": len(o), "ETag": f'"{hashlib.md5(o).hexdigest()}"'} for c, o in self.objets.items()]
        return type("P", (), {"paginate": lambda _, Bucket: [{"Contents": contenu}] if contenu else [{}]})()

    def get_object(self, Bucket, Key):
        return {"Body": io.BytesIO(self.objets[Key])}

    def put_object(self, Bucket, Key, Body, **_):
        self.objets[Key] = Body
        self.ordre.append(Key)


class Depot(unittest.TestCase):
    def dossier(self, **fichiers):
        racine = tempfile.TemporaryDirectory()
        self.addCleanup(racine.cleanup)
        for nom, texte in fichiers.items():
            chemin = os.path.join(racine.name, nom.replace("__", "/") + ".json")
            os.makedirs(os.path.dirname(chemin), exist_ok=True)
            with open(chemin, "w") as fichier:
                fichier.write(texte)
        return racine.name

    def test_n_envoie_que_ce_qui_change(self):
        r2 = FauxR2()
        self.assertEqual(len(depot.deposer(self.dossier(a="1", b__c="2", sommaire="3"), "essai", r2)), 3)
        self.assertEqual(r2.ordre[0], depot.nom_du_compte())
        self.assertEqual(r2.ordre[-1], "essai/sommaire.json")
        self.assertEqual(depot.deposer(self.dossier(a="1", b__c="autre", sommaire="3"), "essai", r2), ["essai/b/c.json"])

    def test_refuse_au_dela_de_la_place(self):
        with self.assertRaises(depot.Refus):
            depot.prevoir({"a": (8_999_999_999, "x")}, {"b": (2, "y")}, 0)
        # Un remplacement compte double le temps du dépôt.
        with self.assertRaises(depot.Refus):
            depot.prevoir({"a": (5_000_000_000, "x")}, {"a": (5_000_000_000, "y")}, 0)
        self.assertEqual(depot.prevoir({"a": (9_500_000_000, "x")}, {"a": (9_500_000_000, "x")}, 0)[0], [])

    def test_refuse_au_dela_des_ecritures(self):
        with self.assertRaises(depot.Refus):
            depot.prevoir({}, {"a": (1, "x")}, depot.ECRITURES_MAX)

    def test_rien_ne_part_apres_un_refus(self):
        r2 = FauxR2()
        r2.objets[depot.nom_du_compte()] = b'{"ecritures": 800000}'
        with self.assertRaises(depot.Refus):
            depot.deposer(self.dossier(a="1"), r2=r2)
        self.assertEqual(r2.ordre, [])

    def test_le_terrain_part_compresse(self):
        r2 = FauxR2()
        dossier = self.dossier(ossau__nature="[1, 2, 3]")
        depot.deposer(dossier, "terrain", r2)
        self.assertEqual(gzip.decompress(r2.objets["terrain/ossau/nature.json"]), b"[1, 2, 3]")
        # Même contenu, même empreinte : rien ne repart.
        self.assertEqual(depot.deposer(dossier, "terrain", r2), [])

    def test_durees(self):
        self.assertIn("immutable", depot.duree("massifs/ossau/20261230/nature.json"))
        self.assertEqual(depot.duree("sommaire.json"), "public, max-age=300")
        self.assertEqual(depot.duree("gouache/ete/14/8167/6025.webp"), "public, max-age=86400")


if __name__ == "__main__":
    unittest.main()
