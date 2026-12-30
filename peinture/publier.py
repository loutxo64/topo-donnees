"""Range les tuiles peintes, prépare les vues de loin, et dépose le tout dans R2 avec un sommaire à jour.

Usage, depuis le dossier qui contient tuiles/ : python <dépôt>/peinture/publier.py
Une seule pyramide par peinture, sans nom de massif : gouache/<peinture>/<zoom>/<x>/<y>.webp.
Les tuiles sont remplacées sur place, car deux versions côte à côte dépasseraient la part gratuite.
Le sommaire donne la version et le poids de chaque secteur : l'appli y voit ce qui a changé.
"""
import hashlib
import io
import json
import os
import shutil
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import depot

LOIN, PRES = 6, 13  # zooms des vues de loin, tirées des tuiles du zoom 13
SOMMAIRE = "gouache/sommaire.json"


def secteur_de(zoom, x, y):
    cote = 10 * 2 ** (zoom - 14)
    return f"{int(x / cote)}-{int(y / cote)}"


def reduire(lire, x, y):
    """Une tuile à partir des quatre du zoom suivant ; transparente là où rien n'est peint."""
    grand = np.zeros((1024, 1024, 4), "uint8")
    for i in range(2):
        for j in range(2):
            if (tuile := lire(2 * x + i, 2 * y + j)) is not None:
                grand[512 * j : 512 * (j + 1), 512 * i : 512 * (i + 1)] = tuile
    # Couleurs pesées par l'opacité : sinon un bord transparent, donc noir, salirait la peinture.
    opaque = grand[..., 3:].astype("float32") / 255
    carres = lambda a: a.reshape(512, 2, 512, 2, -1).mean(axis=(1, 3))
    alpha = carres(opaque)
    couleur = carres(grand[..., :3] * opaque) / np.maximum(alpha, 1e-3)
    return np.dstack([couleur, alpha * 255]).round().astype("uint8")


def ecrire(chemin, tuile):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    Image.fromarray(tuile if tuile[..., 3].min() < 255 else tuile[..., :3]).save(chemin, quality=78, method=5)


def vues_de_loin(dossier, peinture, relire):
    """Refait les tuiles des petits zooms que touchent les nouvelles. `relire(clé)` donne une tuile déjà en ligne, ou None."""
    for zoom in range(PRES - 1, LOIN - 1, -1):
        def lire(x, y, zoom=zoom + 1):
            cle = f"gouache/{peinture}/{zoom}/{x}/{y}.webp"
            chemin = f"{dossier}/{cle}"
            contenu = open(chemin, "rb").read() if os.path.exists(chemin) else relire(cle)
            return None if contenu is None else np.asarray(Image.open(io.BytesIO(contenu)).convert("RGBA"))

        base = f"{dossier}/gouache/{peinture}/{zoom + 1}"
        touchees = {(int(x) // 2, int(y[:-5]) // 2) for x in os.listdir(base) for y in os.listdir(f"{base}/{x}")}
        for x, y in touchees:
            ecrire(f"{dossier}/gouache/{peinture}/{zoom}/{x}/{y}.webp", reduire(lire, x, y))


def resumer(dossier, ancien):
    """Version et poids de chaque secteur et de chaque cœur, ajoutés à ce que le sommaire annonçait déjà."""
    sommaire = {"secteurs": dict(ancien.get("secteurs", {})), "coeurs": dict(ancien.get("coeurs", {}))}
    empreintes, poids = {}, {}
    for racine, _, noms in sorted(os.walk(f"{dossier}/gouache")):
        for nom in sorted(noms):
            peinture, zoom, x = os.path.relpath(racine, f"{dossier}/gouache").split(os.sep)
            if int(zoom) < PRES:
                continue
            place = ("coeurs" if int(zoom) == 16 else "secteurs", secteur_de(int(zoom), int(x), int(nom[:-5])), peinture)
            with open(os.path.join(racine, nom), "rb") as fichier:
                contenu = fichier.read()
            empreintes.setdefault(place, hashlib.md5()).update(contenu)
            poids[place] = poids.get(place, 0) + len(contenu)
    for (sorte, secteur, peinture), empreinte in empreintes.items():
        fiche = dict(sommaire[sorte].get(secteur, {}))
        fiche[peinture] = [empreinte.hexdigest()[:8], poids[sorte, secteur, peinture]]
        sommaire[sorte][secteur] = fiche
    return sommaire


def main():
    r2 = depot.ouvrir()
    existants, _ = depot.inventaire(r2)
    lire = lambda cle: r2.get_object(Bucket=depot.STOCKAGE, Key=cle)["Body"].read() if cle in existants else None
    dossier = "depot"
    shutil.rmtree(dossier, ignore_errors=True)
    # Déplacées et non copiées : tous les massifs ensemble pèsent plusieurs Go.
    os.makedirs(dossier)
    shutil.move("tuiles", f"{dossier}/gouache")
    for peinture in sorted(os.listdir(f"{dossier}/gouache")):
        if os.path.exists(f"{dossier}/gouache/{peinture}/{PRES}"):
            vues_de_loin(dossier, peinture, lire)
    sommaire = resumer(dossier, json.loads(lire(SOMMAIRE) or "{}"))
    with open(f"{dossier}/{SOMMAIRE}", "w", encoding="utf-8") as fichier:
        json.dump(sommaire, fichier, separators=(",", ":"), sort_keys=True)
    depot.deposer(dossier, r2=r2)


if __name__ == "__main__":
    main()
