"""Prépare la neige que l'appli peint sur la gouache d'hiver : partout, sans trou ni limite entre massifs.

Usage : CDSE_S3_KEY=... CDSE_S3_SECRET=... python neige_peinte.py <dossier à déposer>
À la différence de neige.py, qui donne un seul passage daté pour lire un tracé, ce fichier ne sert qu'à peindre :
pour chaque point, la dernière mesure sûre des derniers jours ; sous les nuages, une estimation selon l'altitude et les alentours.

Écrit neige/peinte/<zoom>/<x>/<y>.png, tuiles de 512 points où le gris donne la part de neige, et neige/peinte.json.
neige/typique/ a la même forme, pour montrer un hiver imaginé quand le satellite n'en montre pas.
"""
import io
import json
import os
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import numpy as np
from PIL import Image

ZOOM, LOIN = 11, 6  # 27 m par point en haut, puis les vues de loin
COTE = 512
JOURS = 10
ASSEZ_VU = 0.97
PALIER = 100  # mètres
MAILLE = 32  # points par maille, environ 900 m, pour les estimations
PORTEE = 14  # mailles, environ 12 km : l'enneigement d'un versant ressemble à celui des vallées voisines
FICHE = "neige/peinte.json"
VERSION = 2  # à augmenter quand le calcul change : tout est refait même sans nouvelle image
# Hiver choisi en plein été, ou neige du satellite absente : limite imaginée, celle des premières gouaches.
LIMITE = {"pyrenees": 1200, "alpes": 1300}


def tuiles_de(secteurs):
    """Tuiles du zoom 11 (8 tuiles du zoom 14 de côté) que touchent des secteurs (10 de côté)."""
    trouvees = set()
    for secteur in secteurs:
        x, y = (int(v) * 10 for v in secteur.split("-"))
        trouvees |= {(i, j) for i in range(x // 8, (x + 9) // 8 + 1) for j in range(y // 8, (y + 9) // 8 + 1)}
    return trouvees


def flou(grille, portee):
    """Moyenne glissante, trois fois : proche d'une cloche, sans dépendre d'une bibliothèque d'images."""
    for _ in range(3):
        for axe in (0, 1):
            large = np.pad(grille, [(portee + 1, portee) if a == axe else (0, 0) for a in (0, 1)])
            somme = np.cumsum(large, axis=axe, dtype="float64")
            debut, fin = [slice(None)] * 2, [slice(None)] * 2
            debut[axe], fin[axe] = slice(0, -2 * portee - 1), slice(2 * portee + 1, None)
            grille = (somme[tuple(fin)] - somme[tuple(debut)]) / (2 * portee + 1)
    return grille


def nettoyer(neige, qualite):
    """Mesures sûres seulement : ni nuage, ni eau, ni qualité minimale, ni bord de nuage."""
    vu = (neige <= 100) & (qualite < 3)
    bord = np.pad((neige > 100) & (neige != 210), 1)
    pres = np.zeros_like(vu)
    for i in range(3):
        for j in range(3):
            pres |= bord[i : i + vu.shape[0], j : j + vu.shape[1]]
    return vu & ~pres


def estimer(part, vu, altitudes):
    """Part de neige attendue partout, selon l'altitude et ce qui a été vu alentour. `part` entre 0 et 1."""
    lignes, colonnes = part.shape
    mailles = lambda a: a.reshape(lignes // MAILLE, MAILLE, colonnes // MAILLE, MAILLE).sum(axis=(1, 3))
    palier = np.clip(altitudes // PALIER, 0, 47).astype("uint8")
    niveaux = range(int(palier.min()), int(palier.max()) + 1)
    total = [(part[m].sum(), m.sum()) for n in niveaux for m in [vu & (palier == n)]]
    # Moyenne de toute la chaîne par altitude ; un palier jamais vu prend la valeur des paliers voisins.
    connus = [i for i, (_, nombre) in enumerate(total) if nombre > 200]
    if not connus:
        return None
    generale = np.interp(range(len(total)), connus, [total[i][0] / total[i][1] for i in connus])
    sortie = np.empty_like(part)
    haut = np.arange(lignes) // MAILLE
    gauche = np.arange(colonnes) // MAILLE
    for i, n in enumerate(niveaux):
        ici = palier == n
        m = vu & ici
        nombre, somme = flou(mailles(m).astype("float64"), PORTEE), flou(mailles(np.where(m, part, 0)).astype("float64"), PORTEE)
        locale = (somme + 2 * generale[i]) / (nombre + 2)
        y, x = np.nonzero(ici)
        sortie[y, x] = locale[haut[y], gauche[x]]
    return sortie


def assembler(passages, altitudes):
    """Du passage le plus récent au plus ancien : chaque point garde sa dernière mesure sûre."""
    part = np.zeros(altitudes.shape, "float32")
    vu = np.zeros(altitudes.shape, bool)
    jours = []
    for jour, neige, qualite in passages:
        neuf = nettoyer(neige, qualite) & ~vu
        if neuf.any():
            jours.append(jour)
        part[neuf] = neige[neuf] / 100
        vu |= neuf
    estimee = estimer(part, vu, altitudes)
    return (None if estimee is None else np.where(vu, part, estimee)), vu, jours


def decouper(dossier, part, origine, gardees, nom="peinte"):
    """Écrit les tuiles du zoom 11, puis les zooms plus lointains, à partir d'une grande grille."""
    x0, y0 = origine
    niveau = {}
    for x, y in gardees:
        niveau[x, y] = part[(y - y0) * COTE : (y - y0 + 1) * COTE, (x - x0) * COTE : (x - x0 + 1) * COTE]
    for zoom in range(ZOOM, LOIN - 1, -1):
        for (x, y), tuile in niveau.items():
            chemin = f"{dossier}/neige/{nom}/{zoom}/{x}"
            os.makedirs(chemin, exist_ok=True)
            Image.fromarray((tuile * 255).round().astype("uint8")).save(f"{chemin}/{y}.png", optimize=True)
        parents = {}
        for (x, y), tuile in niveau.items():
            parent = parents.setdefault((x // 2, y // 2), np.zeros((COTE, COTE), "float32"))
            demi = COTE // 2
            parent[(y % 2) * demi : (y % 2 + 1) * demi, (x % 2) * demi : (x % 2 + 1) * demi] = tuile.reshape(demi, 2, demi, 2).mean(axis=(1, 3))
        niveau = parents


def relief(tuiles, dossier="relief"):
    """Altitudes de Mapterhorn, dont les tuiles du zoom 11 ont la même grille que les nôtres."""
    os.makedirs(dossier, exist_ok=True)

    def lire(tuile):
        chemin = f"{dossier}/{ZOOM}-{tuile[0]}-{tuile[1]}.webp"
        if not os.path.exists(chemin):
            requete = urllib.request.Request(f"https://tiles.mapterhorn.com/{ZOOM}/{tuile[0]}/{tuile[1]}.webp", headers={"User-Agent": "topo-donnees/1"})
            with urllib.request.urlopen(requete, timeout=60) as reponse:
                contenu = reponse.read()
            with open(chemin, "wb") as fichier:
                fichier.write(contenu)
        image = np.asarray(Image.open(chemin).convert("RGB")).astype("float32")
        return image[..., 0] * 256 + image[..., 1] + image[..., 2] / 256 - 32768

    with ThreadPoolExecutor(8) as equipe:
        return dict(zip(tuiles, equipe.map(lire, tuiles)))


def main():
    import boto3
    import rasterio
    from rasterio.io import MemoryFile
    from rasterio.transform import from_bounds
    from rasterio.warp import Resampling, reproject

    import depot
    import neige
    from fiches import position

    dossier = sys.argv[1]
    r2 = depot.ouvrir()
    try:
        en_ligne = json.load(r2.get_object(Bucket=depot.STOCKAGE, Key=FICHE)["Body"])
    except r2.exceptions.NoSuchKey:
        en_ligne = {}
    s3 = boto3.client("s3", endpoint_url="https://eodata.dataspace.copernicus.eu", aws_access_key_id=os.environ["CDSE_S3_KEY"].strip(), aws_secret_access_key=os.environ["CDSE_S3_SECRET"].strip(), region_name="default")
    with open("fiches.json", encoding="utf-8") as fichier:
        fiches = json.load(fichier)
    bord = 20037508.342789244
    fiche = {}
    for chaine in ("pyrenees", "alpes"):
        gardees = sorted(tuiles_de({s for m in fiches["massifs"].values() if m["chaine"] == chaine for s in m["secteurs"]}))
        x0, y0 = (min(t[i] for t in gardees) for i in (0, 1))
        x1, y1 = (max(t[i] for t in gardees) + 1 for i in (0, 1))
        ouest, nord = position(x0, y0, ZOOM)
        est, sud = position(x1, y1, ZOOM)
        plus_vieux = str(date.today() - timedelta(days=JOURS))
        jours = [(jour, produits) for jour, produits in neige.passages((ouest, sud, est, nord)) if jour >= plus_vieux]
        if not jours:
            print(f"{chaine} : aucun passage depuis {JOURS} jours")
            fiche[chaine] = en_ligne.get(chaine)
            continue
        dernier = max(produit["Name"] for _, produits in jours for produit in produits)
        if (en_ligne.get(chaine, {}).get("dernier"), en_ligne.get(chaine, {}).get("version")) == (dernier, VERSION):
            print(f"{chaine} : rien de nouveau")
            fiche[chaine] = en_ligne[chaine]
            continue
        forme = ((y1 - y0) * COTE, (x1 - x0) * COTE)
        pas = 2 * bord / 2**ZOOM
        repere = from_bounds(x0 * pas - bord, bord - y1 * pas, x1 * pas - bord, bord - y0 * pas, forme[1], forme[0])
        altitudes = np.zeros(forme, "float32")
        cible = np.zeros(forme, bool)
        for (x, y), tuile in relief(gardees).items():
            carre = slice((y - y0) * COTE, (y - y0 + 1) * COTE), slice((x - x0) * COTE, (x - x0 + 1) * COTE)
            altitudes[carre], cible[carre] = tuile, True

        def lire(produit):
            couches = []
            for sorte in ("FSCOG", "FSCOG-QA"):
                grille = np.full(forme, 255, "uint8")
                with MemoryFile(neige.telecharger(s3, produit["S3Path"], sorte)) as memoire, memoire.open() as source:
                    reproject(rasterio.band(source, 1), grille, dst_transform=repere, dst_crs="EPSG:3857", dst_nodata=255, resampling=Resampling.nearest)
                couches.append(grille)
            return couches

        def passages():
            """Un passage à la fois, et on s'arrête quand presque tout a été vu."""
            deja = ~cible
            for jour, produits in jours:
                if deja.mean() > ASSEZ_VU:
                    return
                with ThreadPoolExecutor(3) as equipe:
                    couches = list(equipe.map(lire, produits))
                couverture, qualite = neige.assembler(couches)
                couverture[~cible] = 255
                deja |= nettoyer(couverture, qualite)
                print(f"  {chaine}, {jour} : {len(produits)} images, {(deja & cible).sum() / cible.sum():.0%} vu en tout", flush=True)
                yield jour, couverture, qualite

        part, vu, utiles = assembler(passages(), altitudes)
        if part is None:
            print(f"{chaine} : rien de visible depuis {JOURS} jours")
            fiche[chaine] = en_ligne.get(chaine)
            continue
        decouper(dossier, part, (x0, y0), gardees)
        decouper(dossier, np.clip((altitudes - LIMITE[chaine] + 160) / 420, 0, 1), (x0, y0), gardees, "typique")
        fiche[chaine] = {"du": min(utiles), "au": max(utiles), "vu": round(float(vu[cible].mean()), 2), "dernier": dernier, "version": VERSION}
        print(f"{chaine} : {fiche[chaine]}, neige sur {part[cible].mean():.0%} du terrain")
    os.makedirs(f"{dossier}/neige", exist_ok=True)
    with open(f"{dossier}/{FICHE}", "w", encoding="utf-8") as fichier:
        json.dump({c: f for c, f in fiche.items() if f}, fichier, sort_keys=True)
    depot.deposer(dossier, r2=r2)


if __name__ == "__main__":
    main()
