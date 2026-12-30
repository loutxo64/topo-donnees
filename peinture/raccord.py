"""Mesure la couture entre secteurs voisins déjà peints, et en garde une image à regarder.

Usage, depuis le dossier de travail : python <dépôt>/peinture/raccord.py <saison> [zoom]
Compare le saut de couleur entre les deux bords à celui des colonnes voisines, à l'intérieur d'un même secteur.
"""
import os
import sys

import numpy as np
from PIL import Image

SAISON, ZOOM = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 15
PAR_SECTEUR = 10 * 2 ** (ZOOM - 14)
SEUIL = 1.5  # un bord deux fois plus marqué que la peinture elle-même se verrait


def lire(x, y):
    chemin = f"tuiles/{SAISON}/{ZOOM}/{x}/{y}.webp"
    return np.asarray(Image.open(chemin).convert("RGB")).astype("int16") if os.path.exists(chemin) else None


def saut(avant, apres, reference):
    """Rapport entre l'écart au bord et l'écart ordinaire entre deux rangées voisines. Le bord est en colonnes."""
    return np.abs(avant - apres).mean() / max(0.5, np.abs(np.diff(reference, axis=1)).mean())


pires, bande = [], []
places = {(int(x), int(y[:-5])) for x in os.listdir(f"tuiles/{SAISON}/{ZOOM}") for y in os.listdir(f"tuiles/{SAISON}/{ZOOM}/{x}")}
for x, y in sorted(places):
    for dx, dy in ((1, 0), (0, 1)):
        if (x + dx, y + dy) not in places or (x + 1) % PAR_SECTEUR * dx or (y + 1) % PAR_SECTEUR * dy:
            continue
        a, b = lire(x, y), lire(x + dx, y + dy)
        if dy:
            a, b = a.transpose(1, 0, 2), b.transpose(1, 0, 2)
        pires.append((saut(a[:, -1], b[:, 0], a[:, -9:]), x, y, "vertical" if dx else "horizontal"))
        bande.append(np.hstack([a[:, -256:], b[:, :256]]))
if not pires:
    raise SystemExit("Aucun secteur voisin à comparer")
pires.sort(reverse=True)
print(f"{len(pires)} bords, saut moyen {np.mean([p[0] for p in pires]):.2f} (1 = comme à l'intérieur), pires : {[(round(float(p[0]), 2), *p[1:]) for p in pires[:3]]}")
Image.fromarray(np.vstack(bande[:6]).astype("uint8")).save(f"raccord-{SAISON}.webp", quality=85)
if np.mean([p[0] for p in pires]) > SEUIL:
    raise SystemExit("Couture visible")
