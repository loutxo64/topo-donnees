"""Mesure la couture entre secteurs voisins déjà peints, et en garde une image à regarder.

Usage, depuis le dossier de travail : python <dépôt>/peinture/raccord.py <saison> [zoom]
Chaque tuile est compressée à part, ce qui marque un peu tous les bords, même au milieu d'une peinture :
le saut entre deux secteurs est donc comparé à celui des autres bords de tuiles, jamais à l'intérieur d'une tuile.
"""
import os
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


entre, dedans, bande = [], [], []
places = {(int(x), int(y[:-5])) for x in os.listdir(f"tuiles/{SAISON}/{ZOOM}") for y in os.listdir(f"tuiles/{SAISON}/{ZOOM}/{x}")}
for x, y in sorted(places):
    for dx, dy in ((1, 0), (0, 1)):
        if (x + dx, y + dy) not in places:
            continue
        a, b = lire(x, y), lire(x + dx, y + dy)
        if dy:
            a, b = a.transpose(1, 0, 2), b.transpose(1, 0, 2)
        if (x + 1 if dx else y + 1) % PAR_SECTEUR:
            dedans.append(saut(a, b))
        else:
            entre.append(saut(a, b))
            bande.append(np.hstack([a[:, -256:], b[:, :256]]))
if not entre:
    raise SystemExit("Aucun secteur voisin à comparer")
rapport = np.mean(entre) / np.mean(dedans)
print(f"{len(entre)} bords entre secteurs : saut moyen {np.mean(entre):.2f}, contre {np.mean(dedans):.2f} pour {len(dedans)} bords ordinaires. Rapport {rapport:.2f}, au plus {SEUIL}")
Image.fromarray(np.vstack(bande[:6]).astype("uint8")).save(f"raccord-{SAISON}.webp", quality=85)
if rapport > SEUIL:
    raise SystemExit("Couture visible")
