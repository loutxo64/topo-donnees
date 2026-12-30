"""Mesure la couture entre secteurs voisins déjà peints.

Usage, depuis le dossier de travail : python <dépôt>/peinture/raccord.py <saison> [zoom]
Chaque tuile est compressée à part, ce qui marque un peu tous les bords, même au milieu d'une peinture :
le saut entre deux secteurs est donc comparé à celui des autres bords de tuiles, jamais à l'intérieur d'une tuile.
"""
import os
import random
import sys

import numpy as np
from PIL import Image

SAISON, ZOOM = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 15
PAR_SECTEUR = 10 * 2 ** (ZOOM - 14)
SEUIL = 1.3


def lire(x, y):
    return np.asarray(Image.open(f"tuiles/{SAISON}/{ZOOM}/{x}/{y}.webp").convert("RGB")).astype("int16")


def saut(a, b):
    """Écart au bord, rapporté à l'écart ordinaire entre deux colonnes voisines."""
    return np.abs(a[:, -1] - b[:, 0]).mean() / max(0.5, np.abs(np.diff(a[:, -9:], axis=1)).mean())


ORDINAIRES = 400  # assez pour une moyenne sûre, sans tout relire
entre, dedans = [], []
places = {(int(x), int(y[:-5])) for x in os.listdir(f"tuiles/{SAISON}/{ZOOM}") for y in os.listdir(f"tuiles/{SAISON}/{ZOOM}/{x}")}
bords = [(x, y, dx, dy) for x, y in sorted(places) for dx, dy in ((1, 0), (0, 1)) if (x + dx, y + dy) in places]
est_couture = lambda bord: (bord[0] + 1 if bord[2] else bord[1] + 1) % PAR_SECTEUR == 0
ordinaires = [bord for bord in bords if not est_couture(bord)]
random.seed(1)
for sortie, choisis in ((entre, filter(est_couture, bords)), (dedans, random.sample(ordinaires, min(ORDINAIRES, len(ordinaires))))):
    for x, y, dx, dy in choisis:
        a, b = lire(x, y), lire(x + dx, y + dy)
        if dy:
            a, b = a.transpose(1, 0, 2), b.transpose(1, 0, 2)
        sortie.append(saut(a, b))
if not entre:
    print("Aucun secteur voisin à comparer")
    raise SystemExit
rapport = np.mean(entre) / np.mean(dedans)
print(f"{len(entre)} bords entre secteurs : saut moyen {np.mean(entre):.2f}, contre {np.mean(dedans):.2f} pour {len(dedans)} bords ordinaires. Rapport {rapport:.2f}, au plus {SEUIL}")
if rapport > SEUIL:
    raise SystemExit("Couture visible")
