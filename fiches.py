"""Écrit fiches.json : les 34 massifs de Topo et les secteurs à peindre, tirés des contours officiels de Météo-France.

Usage : python fiches.py [dossier où garder le relief téléchargé]
Rien n'est rempli à la main, sauf les accents des noms et le point d'ouverture des deux premiers massifs.
Un massif sert au bulletin, à la météo et aux listes ; un secteur, carré de 10 tuiles, sert à peindre et à garder hors ligne.
"""
import io
import json
import math
import os
import sys
import unicodedata
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image, ImageDraw

SOURCE = "sources/massifs_meteofrance_20240215.geojson"
CORSE = (40, 41)
Z, COTE = 14, 10  # un secteur : 10 tuiles de zoom 14, environ 18 km. Pair, pour tomber juste au zoom 13.
Z_RELIEF = 10
# Le fichier de Météo-France écrit certains noms sans accent ou abrégés.
NOMS = {
    18: "Dévoluy", 20: "Embrunais – Parpaillon", 22: "Haut-Var – Haut-Verdon", 64: "Pays basque", 65: "Aspe – Ossau", 67: "Aure – Louron",
    70: "Haute-Ariège", 71: "Andorre", 72: "Orlu – Saint-Barthélemy", 73: "Capcir – Puymorens", 74: "Cerdagne – Canigou",
}
# Déjà dans l'appli : leur nom de code est écrit dans les données gardées sur les téléphones, et leur vue d'ouverture est connue.
CONNUS = {65: ("ossau", [-0.4381, 42.8431]), 16: ("pelvoux", [6.4, 44.893])}


def tuile(longitude, latitude, zoom=Z):
    return (longitude + 180) / 360 * 2**zoom, (1 - math.asinh(math.tan(math.radians(latitude))) / math.pi) / 2 * 2**zoom


def position(x, y, zoom=Z):
    return round(x / 2**zoom * 360 - 180, 4), round(math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / 2**zoom)))), 4)


def code(nom):
    simple = unicodedata.normalize("NFD", nom).encode("ascii", "ignore").decode().lower()
    return "-".join("".join(c if c.isalnum() else " " for c in simple).split())


def anneau(objet):
    """Contour extérieur : chaque massif de France et d'Andorre tient en un seul morceau."""
    polygones = objet["geometry"]["coordinates"]
    if len(polygones) != 1 or len(polygones[0]) != 1:
        raise SystemExit(f"Contour inattendu : {objet['properties']['title']}")
    return [[round(v, 4) for v in point[:2]] for point in polygones[0][0]]


def relief(zoom, x, y, dossier):
    chemin = f"{dossier}/relief-{zoom}-{x}-{y}.webp"
    if not os.path.exists(chemin):
        requete = urllib.request.Request(f"https://tiles.mapterhorn.com/{zoom}/{x}/{y}.webp", headers={"User-Agent": "topo-donnees/1"})
        with urllib.request.urlopen(requete, timeout=60) as reponse:
            contenu = reponse.read()
        with open(chemin, "wb") as fichier:
            fichier.write(contenu)
    image = np.asarray(Image.open(chemin).convert("RGB")).astype("float32")
    return image[..., 0] * 256 + image[..., 1] + image[..., 2] / 256 - 32768


def altitudes(contour, dossier):
    """Altitudes à l'intérieur du contour, et l'endroit du point culminant."""
    points = [tuile(*p, Z_RELIEF) for p in contour]
    x0, y0 = (int(min(p[i] for p in points)) for i in (0, 1))
    x1, y1 = (int(max(p[i] for p in points)) for i in (0, 1))
    places = [(x, y) for y in range(y0, y1 + 1) for x in range(x0, x1 + 1)]
    with ThreadPoolExecutor(8) as equipe:
        tuiles = list(equipe.map(lambda t: relief(Z_RELIEF, *t, dossier), places))
    n = tuiles[0].shape[0]
    grille = np.zeros(((y1 - y0 + 1) * n, (x1 - x0 + 1) * n), "float32")
    for (x, y), contenu in zip(places, tuiles):
        grille[(y - y0) * n : (y - y0 + 1) * n, (x - x0) * n : (x - x0 + 1) * n] = contenu
    masque = Image.new("1", grille.shape[::-1])
    ImageDraw.Draw(masque).polygon([((x - x0) * n, (y - y0) * n) for x, y in points], fill=1)
    dedans = np.asarray(masque)
    ligne, colonne = np.unravel_index(np.argmax(np.where(dedans, grille, -1)), grille.shape)
    # Le relief d'ensemble rabote les sommets : on relit le point culminant de près.
    fin = tuile(*position(x0 + (colonne + 0.5) / n, y0 + (ligne + 0.5) / n, Z_RELIEF), 13)
    proche = relief(13, int(fin[0]), int(fin[1]), dossier)
    # À 250 m au plus : plus loin, on prendrait le sommet du massif voisin.
    fenetre = np.full_like(proche, -1)
    a, b = (int(fin[i] % 1 * proche.shape[0]) for i in (1, 0))
    autour = tuple(slice(max(0, v - 36), v + 36) for v in (a, b))
    fenetre[autour] = proche[autour]
    a, b = np.unravel_index(np.argmax(fenetre), fenetre.shape)
    sommet = position(int(fin[0]) + (int(b) + 0.5) / proche.shape[1], int(fin[1]) + (int(a) + 0.5) / proche.shape[0], 13)
    return grille[dedans], float(fenetre.max()), sommet


def secteurs(contour):
    """Part de chaque secteur couverte par le massif, en centièmes. Dessiné à 64 points par tuile."""
    fin = 64
    points = [tuile(*p) for p in contour]
    x0, y0 = (int(min(p[i] for p in points)) // COTE for i in (0, 1))
    x1, y1 = (int(max(p[i] for p in points)) // COTE for i in (0, 1))
    taille = COTE * fin
    masque = Image.new("L", ((x1 - x0 + 1) * taille, (y1 - y0 + 1) * taille))
    ImageDraw.Draw(masque).polygon([((x - x0 * COTE) * fin, (y - y0 * COTE) * fin) for x, y in points], fill=1)
    parts = np.asarray(masque).reshape(y1 - y0 + 1, taille, x1 - x0 + 1, taille).mean(axis=(1, 3))
    return {f"{x0 + i}-{y0 + j}": float(parts[j, i]) for j in range(parts.shape[0]) for i in range(parts.shape[1]) if parts[j, i] > 0}


def recule(point, contour, marge=1000):
    """Endroit le plus proche de ce point à `marge` mètres au moins à l'intérieur du contour.

    Le point culminant est souvent sur la frontière du massif : la carte y montrerait le nom du voisin.
    """
    lon0, lat0 = point
    metres = lambda p: ((p[0] - lon0) * 111195 * math.cos(math.radians(lat0)), (p[1] - lat0) * 111195)
    bouts = np.array([metres(p) for p in contour])
    a, d = bouts, np.roll(bouts, -1, axis=0) - bouts
    x, y = np.meshgrid(np.arange(-12000, 12001, 250), np.arange(-12000, 12001, 250))
    grille = np.stack([x.ravel(), y.ravel()], axis=1).astype(float)
    grille = grille[np.argsort(np.hypot(*grille.T), kind="stable")]
    vers = grille[:, None] - a[None]
    part = np.clip((vers * d).sum(-1) / np.maximum((d * d).sum(-1), 1e-9), 0, 1)
    bord = np.hypot(*np.moveaxis(vers - part[..., None] * d, -1, 0)).min(axis=1)
    b = a + d
    coupe = (a[:, 1] > grille[:, None, 1]) != (b[:, 1] > grille[:, None, 1])
    with np.errstate(divide="ignore", invalid="ignore"):
        gauche = grille[:, None, 0] < d[:, 0] * (grille[:, None, 1] - a[:, 1]) / d[:, 1] + a[:, 0]
    dedans = (coupe & gauche).sum(axis=1) % 2 == 1
    choix = np.flatnonzero(dedans & (bord >= marge))
    if not len(choix):
        raise SystemExit(f"Massif trop étroit autour de {point}")
    dx, dy = grille[choix[0]]
    return [round(float(lon0 + dx / 111195 / math.cos(math.radians(lat0))), 4), round(float(lat0 + dy / 111195), 4)]


def ecrire(dossier):
    with open(SOURCE, encoding="utf-8") as fichier:
        objets = [o for o in json.load(fichier)["features"] if o["properties"]["code"] not in CORSE]
    fiches, couverture, parts = {}, {}, {}
    for objet in sorted(objets, key=lambda o: o["properties"]["code"]):
        numero = objet["properties"]["code"]
        nom = NOMS.get(numero, objet["properties"]["title"])
        contour = anneau(objet)
        terrain, haut, sommet = altitudes(contour, dossier)
        cle, centre = CONNUS.get(numero, (code(nom), list(sommet)))
        parts[cle] = secteurs(contour)
        for secteur, part in parts[cle].items():
            couverture[secteur] = couverture.get(secteur, 0) + part
        x, y = map(int, tuile(*centre))
        longitudes, latitudes = zip(*contour)
        fiches[cle] = {
            "nom": nom, "avalanche": numero, "chaine": "pyrenees" if numero >= 64 else "alpes", "centre": recule(centre, contour),
            "cadre": [min(longitudes), min(latitudes), max(longitudes), max(latitudes)], "coeur": [x - 2, y - 2, x + 2, y + 2],
            "altitudeMeteo": int(round(np.percentile(terrain, 85) / 100) * 100), "sommets": int(round(haut / 100) * 100), "contour": contour,
        }
    # Un coin de moins de 2 % ne vaut pas quatre peintures.
    gardes = sorted(s for s, part in couverture.items() if part >= 0.02)
    for cle, fiche in fiches.items():
        fiche["secteurs"] = [s for s in gardes if s in parts[cle]]
    return {"source": "Météo-France, massifs des bulletins avalanche, 15/02/2024, Licence Ouverte 2.0", "secteurs": gardes, "massifs": fiches}


if __name__ == "__main__":
    dossier = sys.argv[1] if len(sys.argv) > 1 else "travail"
    os.makedirs(dossier, exist_ok=True)
    resultat = ecrire(dossier)
    with open("fiches.json", "w", encoding="utf-8") as fichier:
        json.dump(resultat, fichier, ensure_ascii=False, separators=(",", ":"))
    for cle, fiche in resultat["massifs"].items():
        print(f"{fiche['avalanche']:3} {cle:28} {fiche['nom']:28} meteo {fiche['altitudeMeteo']:5} sommets {fiche['sommets']:5} centre {fiche['centre']} secteurs {len(fiche['secteurs'])}")
    print(len(resultat["massifs"]), "massifs,", len(resultat["secteurs"]), "secteurs")
