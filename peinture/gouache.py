"""Peint un secteur à la gouache pour une saison. Les secteurs voisins se touchent sans couture.

Usage, depuis un dossier de travail : python <dépôt>/peinture/gouache.py <secteur ou massif> <peinture>
Secteur : un nom de fiches.json, comme 816-602. Massif : ossau, pour peindre son cœur plus finement. Peintures : printemps, ete, automne, et deux hivers, hiver-blanc et hiver-nu.
Demande numpy, pillow, opencv, requests, mapbox-vector-tile et gcc.

Sans couture, parce que rien ne dépend du carré peint : le hasard est tiré par endroit du monde et non par image,
les seuils sont ceux de la chaîne de montagnes, et chaque carré est peint avec une marge qui est ensuite jetée.

Sources, toutes en Licence Ouverte de l'IGN : relief LiDAR HD, BD Forêt V2 (essences), Plan IGN (lacs, glaciers).
Hors de France, où l'IGN n'a pas de relief, celui de Mapterhorn prend le relais.
L'hiver est peint deux fois, tout enneigé puis sans neige : l'appli les mêle selon la neige que voit le satellite.
Au printemps et à l'automne, la neige est une limite typique, donc imaginée.
"""
import ctypes
import gc
import io
import json
import math
import os
import random
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import cv2
import mapbox_vector_tile
import numpy as np
import requests
from PIL import Image

ICI = os.path.dirname(os.path.abspath(__file__))
SECTEUR, PEINTURE = sys.argv[1], sys.argv[2]
SAISON = PEINTURE.split("-")[0]
FICHES = json.load(open(f"{ICI}/../fiches.json", encoding="utf-8"))
CIBLE = {tuple(map(int, secteur.split("-"))) for secteur in FICHES["secteurs"]}
TUILES_PAR_SECTEUR = 10
# Un secteur est peint à 1,7 m par pixel, zoom 15. Le cœur d'un massif l'est à 0,9 m, zoom 16, pour les ordinateurs.
COEUR = SECTEUR in FICHES["massifs"]
FINESSE = 2 if COEUR else 1
if COEUR:
    INTERIEUR = FICHES["massifs"][SECTEUR]["coeur"]
elif "EXTRAIT" in os.environ:  # un petit carré, pour régler le rendu : EXTRAIT=8174,6028,8176,6030
    INTERIEUR = [int(v) for v in os.environ["EXTRAIT"].split(",")]
else:
    x0, y0 = (int(v) * TUILES_PAR_SECTEUR for v in SECTEUR.split("-"))
    INTERIEUR = [x0, y0, x0 + TUILES_PAR_SECTEUR - 1, y0 + TUILES_PAR_SECTEUR - 1]
# Seuils communs à toute une chaîne : deux carrés voisins doivent s'accorder.
# « haut » règle l'étage de l'herbe et de la roche : 2 883 m pour l'Ossau et 4 050 m pour le Pelvoux, où il a été choisi à l'œil.
CHAINE = {
    "pyrenees": dict(haut=2883, printemps=1900, ete=3000, automne=2500),
    "alpes": dict(haut=4050, printemps=2200, ete=3050, automne=2700),
    # Entre les deux, à 4 degrés de longitude est, il n'y a rien à peindre.
}["pyrenees" if INTERIEUR[0] < 8370 else "alpes"]
LIMITE, HAUT = {"hiver-blanc": -5000, "hiver-nu": 9000}.get(PEINTURE) or CHAINE[SAISON], CHAINE["haut"]
Z = 14
PAS = 512 * FINESSE  # pixels de calcul par tuile ; la peinture est faite au double
K = PAS / 307.2  # les réglages en pixels ont été choisis sur une grille de 3072
BORD = 256 * FINESSE  # marge peinte puis jetée, en pixels : plus que la portée du plus grand flou et du plus long coup de pinceau
X0, Y0 = INTERIEUR[0] - BORD / PAS, INTERIEUR[1] - BORD / PAS
COTE = INTERIEUR[2] - INTERIEUR[0] + 1  # carré, en tuiles
N = COTE * PAS + 2 * BORD
# Tuiles à lire : le carré et ses voisines immédiates.
LUES = [INTERIEUR[0] - 1, INTERIEUR[1] - 1, INTERIEUR[2] + 1, INTERIEUR[3] + 1]
AU_LOIN = 6  # tuiles de plus, environ 10 km : une crête y fait encore de l'ombre
DONNEES = "donnees"
RAYON = 6378137 * math.pi
os.makedirs(DONNEES, exist_ok=True)
session = requests.Session()


def lon(x):
    return x / 2**Z * 360 - 180


def lat(y):
    return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / 2**Z))))


def place(longitude, latitude):
    return (longitude + 180) / 360 * 2**Z, (1 - math.asinh(math.tan(math.radians(latitude))) / math.pi) / 2 * 2**Z


def garde(nom, url, **params):
    """Chaque fichier n'est demandé qu'une fois : les saisons et les carrés voisins partagent les mêmes données."""
    chemin = f"{DONNEES}/{nom}"
    if not os.path.exists(chemin):
        refus = []
        for essai in range(12):
            # L'IGN répond parfois mal pendant quelques minutes : on insiste, de plus en plus lentement.
            time.sleep(min(60, essai * 10) * random.uniform(0.7, 1.3))
            try:
                reponse = session.get(url, params=params, timeout=120)
            except requests.RequestException as erreur:
                refus.append(type(erreur).__name__)
                continue
            # Une panne arrive aussi dans une page XML au code 200 : la garder ferait un trou dans le relief.
            if reponse.status_code == 404 or reponse.status_code == 200 and "xml" not in reponse.headers.get("content-type", ""):
                break
            refus.append(f"{reponse.status_code} {reponse.content[:120]}")
        else:
            raise SystemExit(f"Source indisponible : {url} {params.get('BBOX', '')} {refus[-1]}")
        if refus:
            print(f"{nom} : obtenu après {len(refus)} refus, dont {refus[-1]}", flush=True)
        provisoire = f"{chemin}.{os.getpid()}.{threading.get_ident()}"
        with open(provisoire, "wb") as fichier:
            fichier.write(reponse.content if reponse.status_code == 200 else b"")
        os.replace(provisoire, chemin)
    with open(chemin, "rb") as fichier:
        return fichier.read()


TUILES = [(x, y) for x in range(LUES[0], LUES[2] + 1) for y in range(LUES[1], LUES[3] + 1)]


def mapterhorn(z, x, y):
    brut = garde(f"mapterhorn-{z}-{x}-{y}", f"https://tiles.mapterhorn.com/{z}/{x}/{y}.webp")
    if not brut and z > 8:
        # Loin derrière la frontière, le relief fin n'existe pas : on agrandit le quart de la tuile du dessus.
        large = mapterhorn(z - 1, x // 2, y // 2)
        moitie = len(large) // 2
        quart = large[y % 2 * moitie :, x % 2 * moitie :][:moitie, :moitie]
        return cv2.resize(quart, (2 * moitie, 2 * moitie), interpolation=cv2.INTER_CUBIC)
    image = np.asarray(Image.open(io.BytesIO(brut)).convert("RGB")).astype("float32")
    return image[..., 0] * 256 + image[..., 1] + image[..., 2] / 256 - 32768


def assembler(lire, x0, y0, x1, y1, cote):
    """Colle des tuiles carrées de `cote` pixels en une seule grille."""
    grille = np.empty(((y1 - y0 + 1) * cote, (x1 - x0 + 1) * cote), "float32")

    def poser(tuile):
        x, y = tuile
        grille[(y - y0) * cote : (y - y0 + 1) * cote, (x - x0) * cote : (x - x0 + 1) * cote] = lire(x, y)

    with ThreadPoolExecutor(4) as equipe:
        list(equipe.map(poser, [(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]))
    return grille


def relief():
    """Altitudes du carré à peindre, marge comprise."""
    large, manque = 2 * PAS, []

    def ign(x, y):
        mx, my = (lambda v: v / 2**Z * 2 * RAYON - RAYON), (lambda v: RAYON - v / 2**Z * 2 * RAYON)
        brut = garde(
            f"lidar{large}-{x}-{y}", "https://data.geopf.fr/wms-r", SERVICE="WMS", VERSION="1.3.0", REQUEST="GetMap", STYLES="",
            LAYERS="IGNF_LIDAR-HD_MNT_ELEVATION.ELEVATIONGRIDCOVERAGE.LAMB93", CRS="EPSG:3857",
            BBOX=f"{mx(x)},{my(y + 1)},{mx(x + 1)},{my(y)}", WIDTH=large, HEIGHT=large, FORMAT="image/x-bil;bits=32",
        )
        tuile = np.full((large, large), np.nan, "float32")
        if len(brut) == large * large * 4:
            tuile = np.frombuffer(brut, "<f4").reshape(large, large).copy()
            tuile[(tuile < 1) | (tuile > 5000)] = np.nan
        vide = np.isnan(tuile)
        if vide.any():
            secours = cv2.resize(mapterhorn(Z, x, y), (large, large), interpolation=cv2.INTER_CUBIC)
            # À la frontière, l'IGN mélange des altitudes et du vide : on écarte aussi les voisins.
            vide = cv2.dilate(vide.astype("uint8"), np.ones((9, 9), "uint8")).astype(bool)
            tuile[vide] = secours[vide]
        manque.append(vide.mean())
        return cv2.resize(tuile, (PAS, PAS), interpolation=cv2.INTER_AREA)

    grille = assembler(ign, *LUES, PAS)
    print(f"relief : {grille.min():.0f} à {grille.max():.0f} m, {np.mean(manque):.0%} hors LiDAR de l'IGN")
    return np.ascontiguousarray(grille[PAS - BORD : BORD - PAS, PAS - BORD : BORD - PAS])


def polygones(geometrie):
    if geometrie["type"] == "Polygon":
        return [geometrie["coordinates"]]
    return geometrie["coordinates"] if geometrie["type"] == "MultiPolygon" else []


def lacs_et_glaciers():
    eau, glace = np.zeros((N, N), "uint8"), np.zeros((N, N), "uint8")
    with ThreadPoolExecutor(6) as equipe:
        contenus = list(equipe.map(lambda t: garde(f"plan-{t[0]}-{t[1]}", f"https://data.geopf.fr/tms/1.0.0/PLAN.IGN/{Z}/{t[0]}/{t[1]}.pbf"), TUILES))
    for (x, y), contenu in zip(TUILES, contenus):
        if not contenu:
            continue
        for nom, couche in mapbox_vector_tile.decode(contenu, default_options={"y_coord_down": True}).items():
            for objet in couche["features"]:
                symbole = objet["properties"].get("symbo", "")
                cible = eau if nom == "hydro_surf" and symbole == "SURFACE_D_EAU" else glace if symbole == "ZONE_GLACIER" else None
                if cible is None:
                    continue
                for polygone in polygones(objet["geometry"]):
                    anneaux = [np.round((np.array(a) / couche["extent"] + [x - X0, y - Y0]) * PAS).astype("int32") for a in polygone]
                    cv2.fillPoly(cible, anneaux, 255)
    return eau.astype("float32") / 255, glace.astype("float32") / 255


ESSENCES = ("feuillus", "coniferes", "melezes", "mixte", "lande")


def essence(code):
    """Classe de peinture d'un code BD Forêt V2, et part du sol couverte par les arbres."""
    if code == "FF2-63-63" or code == "FF2G63-63":
        return "melezes", 1.0
    if code.startswith("FF1"):
        return "feuillus", 1.0
    if code.startswith("FF2"):
        return "coniferes", 1.0
    if code.startswith("FF3"):
        return "mixte", 1.0
    if code == "LA4":
        return "lande", 1.0
    return {"FO1": ("feuillus", 0.5), "FO2": ("coniferes", 0.5), "FO3": ("mixte", 0.5)}.get(code, (None, 0))


def formations(x0, y0, x1, y1):
    """Bois et landes de l'IGN qui touchent ces tuiles, demandés par carrés fixes de 4 tuiles."""
    objets = {}
    for x in range(x0 // 4, x1 // 4 + 1):
        for y in range(y0 // 4, y1 // 4 + 1):
            debut = 0
            while True:
                page = json.loads(garde(
                    f"foret-{x}-{y}-{debut}", "https://data.geopf.fr/wfs/ows", SERVICE="WFS", VERSION="2.0.0", REQUEST="GetFeature",
                    TYPENAMES="LANDCOVER.FORESTINVENTORY.V2:formation_vegetale", OUTPUTFORMAT="application/json", SRSNAME="EPSG:4326",
                    BBOX=f"{lat(4 * y + 4)},{lon(4 * x)},{lat(4 * y)},{lon(4 * x + 4)},urn:ogc:def:crs:EPSG::4326", COUNT=5000, STARTINDEX=debut, SORTBY="id",
                ))
                objets.update({objet["id"]: objet for objet in page["features"]})
                debut += page["numberReturned"]
                if debut >= page["numberMatched"] or not page["numberReturned"]:
                    break
    # Toujours dans le même ordre : là où deux bois se recouvrent, le dernier dessiné gagne.
    return [objets[cle] for cle in sorted(objets)]


def dessiner(objets, x0, y0, pas, taille):
    masques = {nom: np.zeros((taille, taille), "uint8") for nom in ESSENCES}
    for objet in objets:
        nom, part = essence(objet["properties"]["code_tfv"] or "")
        if nom is None or objet["geometry"] is None:
            continue
        for polygone in polygones(objet["geometry"]):
            anneaux = [np.round((np.array([place(p[0], p[1]) for p in a]) - [x0, y0]) * pas).astype("int32") for a in polygone]
            cv2.fillPoly(masques[nom], anneaux, int(255 * part))
    return masques


def forets():
    objets = formations(INTERIEUR[0] - 2, INTERIEUR[1] - 2, INTERIEUR[2] + 2, INTERIEUR[3] + 2)
    masques = dessiner(objets, X0, Y0, PAS, N)
    # Le mélèze domine les forêts ouvertes de conifères là où, à un kilomètre à la ronde, il est déjà la principale forêt fermée.
    fin = 64
    alentours = dessiner(objets, INTERIEUR[0] - 2, INTERIEUR[1] - 2, fin, (COTE + 4) * fin)
    autour = lambda masque: cv2.GaussianBlur(masque.astype("float32"), (3 * fin + 1,) * 2, fin / 2)
    regne = autour(alentours["melezes"] > 0) - 0.6 * autour(alentours["coniferes"] == 255) - 0.002
    # Du carré large à la grille de peinture, sans jamais déplacer un point du terrain.
    axe = (((np.arange(N) + 0.5) / PAS - BORD / PAS + 2) * fin - 0.5).astype("float32")
    regne = cv2.remap(regne, np.tile(axe, (N, 1)), np.tile(axe[:, None], (1, N)), cv2.INTER_LINEAR)
    ouverte = (masques["coniferes"] > 0) & (masques["coniferes"] < 255) & (regne > 0)
    masques["melezes"][ouverte], masques["coniferes"][ouverte] = masques["coniferes"][ouverte], 0
    print("forêts :", ", ".join(f"{nom} {(m > 0).mean():.0%}" for nom, m in masques.items()))
    return {nom: masque.astype("float32") / 255 for nom, masque in masques.items()}


# --- Outils de peinture ---

flou = lambda a, s: cv2.GaussianBlur(a, (0, 0), s)
tirage = 0


def rampe(bas, haut, valeur):
    t = np.clip((valeur - bas) / (haut - bas), 0, 1)
    return t * t * (3 - 2 * t)


def au_hasard(colonnes, lignes, numero):
    """Un nombre entre 0 et 1 par case du monde, toujours le même pour une case et un tirage donnés."""
    melange = lambda v: (v ^ (v >> np.uint64(31))) * np.uint64(0xBF58476D1CE4E5B9)
    with np.errstate(over="ignore"):
        v = melange(colonnes.astype("uint64") * np.uint64(0x9E3779B97F4A7C15) + np.uint64(numero))[None, :]
        v = melange(melange(v + lignes.astype("uint64")[:, None] * np.uint64(0xC2B2AE3D27D4EB4F)))
    return (v >> np.uint64(40)).astype("float32") / 2**24


def bruit(taille):
    """Bruit doux entre 0 et 1, dont les taches font environ `taille` pixels (sur la grille de référence)."""
    global tirage
    tirage += 1
    axes = [((debut * PAS + np.arange(N) + 0.5) / (taille * K) - 0.5) for debut in (X0, Y0)]
    origines = [int(axe[0]) - 2 for axe in axes]
    colonnes, lignes = ((axe - origine).astype("float32") for axe, origine in zip(axes, origines))
    cases = [np.arange(origine, origine + int(axe[-1]) - int(axe[0]) + 6) for axe, origine in zip(axes, origines)]
    petit = au_hasard(*cases, tirage)
    return np.clip(cv2.remap(petit, np.tile(colonnes, (N, 1)), np.tile(lignes[:, None], (1, N)), cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE), 0, 1)


couleur = lambda code: np.array([int(code[i : i + 2], 16) / 255 for i in (0, 2, 4)], "float32")
melange = lambda a, b, part: a * (1 - part[..., None]) + b * part[..., None]

# Au soleil : du plus sombre au plus clair. L'ombre se déduit, sauf pour la neige et la roche.
PALETTE = {
    "hiver": dict(herbe=("9a8558", "c9b27e"), alpage=("9c8660", "d0b688"), lande=("7d5a3e", "ab8159"), feuillus=("6d5648", "a58d79"), melezes=("7d664b", "b39a76"), coniferes=("2f4b36", "587550")),
    "printemps": dict(herbe=("7c8c44", "b3ba6e"), alpage=("a0945c", "d0be88"), lande=("73743f", "a19e5c"), feuillus=("7f9d3c", "b9cc68"), melezes=("7f9a48", "b2c674"), coniferes=("35552f", "648448")),
    "ete": dict(herbe=("6d7b41", "a7ac66"), alpage=("a18c5e", "dec092"), lande=("5c6c3a", "8d9350"), feuillus=("456a2c", "7f9f45"), melezes=("5d7d38", "95b057"), coniferes=("2f4f30", "577646")),
    "automne": dict(herbe=("a08a45", "d6b968"), alpage=("ab8848", "e3bb77"), lande=("965338", "c48052"), feuillus=("a9552a", "dd9745"), melezes=("cc8b1c", "f6c74c"), coniferes=("30502f", "5a7644")),
}[SAISON]
SOLEIL = dict(hiver=(232, 24), printemps=(232, 31), ete=(230, 33), automne=(230, 28))[SAISON]

subprocess.run(["gcc", "-O3", "-march=x86-64-v3", "-ffast-math", "-fopenmp", "-shared", "-fPIC", f"{ICI}/peindre.c", "-o", "peindre.so", "-lm"], check=True)
outil = ctypes.CDLL("./peindre.so")
reel = ctypes.c_float
adresse = lambda a: a.ctypes.data_as(ctypes.POINTER(reel))


def ombre_portee(altitudes, pas):
    """1 au soleil, 0 à l'ombre d'une crête, pour une grille au pas donné en mètres."""
    n = altitudes.shape[0]
    sortie = np.zeros((n, n), "float32")
    outil.ombre(adresse(np.ascontiguousarray(altitudes)), n, n, reel(sx), reel(sy), reel(math.tan(hauteur)), reel(pas), reel(float(altitudes.max())), adresse(sortie))
    return sortie


azimut, hauteur = map(math.radians, SOLEIL)
sx, sy = math.sin(azimut), -math.cos(azimut)
dem = relief()
eau, glace = lacs_et_glaciers()
arbres = forets()
# Un pixel ne fait pas la même taille en haut et en bas du carré.
metres = np.array([2 * RAYON / 2**Z / PAS * math.cos(math.radians(lat(Y0 + (ligne + 0.5) / PAS))) for ligne in range(N)], "float32")[:, None]
lisse = flou(dem, 1.0)
gx, gy = (cv2.Sobel(lisse, cv2.CV_32F, *axe, ksize=3) / 8 / metres for axe in ((1, 0), (0, 1)))
# Roche taillée en facettes : les arêtes sont accentuées là où la pente est forte.
rocheux = flou(rampe(30, 44, np.degrees(np.arctan(np.hypot(gx, gy)))), 3 * K)
lisse = lisse + rocheux * (0.35 * (lisse - flou(dem, 3 * K)) + 0.25 * (lisse - flou(dem, 9 * K)))
gx, gy = (cv2.Sobel(lisse, cv2.CV_32F, *axe, ksize=3) / 8 / metres for axe in ((1, 0), (0, 1)))
raide = np.hypot(gx, gy)
pente = np.degrees(np.arctan(raide))
grain = (bruit(4) + bruit(12) + bruit(40)) / 3
creux = np.clip((flou(dem, 6 * K) - dem) / 9, -1, 1)
nord = np.clip(gy / np.maximum(raide, 0.05), -1, 1) * np.clip(raide * 2, 0, 1)
feuillage = np.max([arbres[nom] for nom in ("feuillus", "coniferes", "melezes", "mixte")], axis=0)


def neige():
    accroche = 1 - rampe(38, 50, pente + (grain - 0.5) * 14 - creux * 9)
    couloirs = np.clip((flou(dem, 14 * K) - dem) / 24, -1, 1)
    typique = rampe(LIMITE - 160, LIMITE + 260, dem + (grain - 0.5) * 160 + creux * 160 + couloirs * 420 + nord * 260)
    # Les glaciers restent blancs toute l'année. Le flou réunit les mouchetures en plaques franches.
    plaques = flou((np.maximum(typique, flou(glace, 1.5 * K)) * accroche).astype("float32"), 2.2 * K)
    return rampe(0.43, 0.55, plaques + (grain - 0.5) * 0.12)


def ombre_lointaine():
    """Ombre des crêtes jusqu'à 10 km, sur un relief plus grossier."""
    zoom, fin = 12, 512 // 4
    x0, y0, x1, y1 = (v // 4 for v in (INTERIEUR[0] - AU_LOIN, INTERIEUR[1] - AU_LOIN, INTERIEUR[2] + AU_LOIN, INTERIEUR[3] + AU_LOIN))
    x1, y1 = x0 + max(x1 - x0, y1 - y0), y0 + max(x1 - x0, y1 - y0)
    ensemble = assembler(lambda x, y: mapterhorn(zoom, x, y), x0, y0, x1, y1, 512)
    portee = ombre_portee(ensemble, float(metres.mean()) * PAS / fin)
    colonnes, lignes = (((np.arange(N) + 0.5) / PAS + debut - 4 * origine) * fin - 0.5 for debut, origine in ((X0, x0), (Y0, y0)))
    return cv2.remap(portee, np.tile(colonnes.astype("float32"), (N, 1)), np.tile(lignes.astype("float32")[:, None], (1, N)), cv2.INTER_LINEAR)


# Lumière rasante de fin d'après-midi, avec ombres portées.
# Près de la crête l'ombre locale est plus nette ; l'autre ne sert qu'à ce qui vient de loin.
direct = np.minimum(ombre_portee(lisse.astype("float32"), float(metres.mean())), rampe(0.0, 0.35, ombre_lointaine()))
norme = np.sqrt(1 + raide * raide)
face = np.clip((-gx * sx - gy * sy) * math.cos(hauteur) + math.sin(hauteur), 0, None) / norme


def facettes(largeur, longueur, ecart):
    """Bruit étiré dans le sens de la pente, entre -1 et 1 environ. `ecart` : écart-type mesuré, le même pour tous les carrés."""
    source, sortie = np.ascontiguousarray(bruit(largeur)), np.zeros((N, N), "float32")
    doux = flou(dem, 5 * K)
    dx, dy = (np.ascontiguousarray(-cv2.Sobel(doux, cv2.CV_32F, *axe, ksize=3)) for axe in ((1, 0), (0, 1)))
    outil.etirer(adresse(source), adresse(dx), adresse(dy), N, N, int(longueur * K / 1.5), adresse(sortie))
    return np.clip((sortie - 0.5) / (2 * ecart), -1, 1)


cotes = facettes(2.6, 16, 0.092) * 0.55 + facettes(6, 30, 0.1025) * 0.65
if FINESSE > 1:
    # Tirage à part : les bruits suivants doivent rester ceux de la peinture à 1,7 m.
    commun, tirage = tirage, 1000
    cotes = cotes * 0.85 + facettes(1.1, 7, 0.092) * 0.4
    tirage = commun
paroi = rampe(30, 46, pente)
face = face + cotes * paroi * 0.20
jour = np.clip(rampe(0.02, 0.42, face) * direct, 0, 1)
ciel = np.clip(0.5 + 0.5 / norme + (flou(lisse, 1) - flou(dem, 16 * K)) / 70 + cotes * paroi * 0.22, 0.25, 1.15)
# Trois tons francs, comme des aplats de peinture.
eclaire = 0.35 * jour + 0.65 * (rampe(0.17, 0.25, jour) * 0.45 + rampe(0.56, 0.66, jour) * 0.55)
FROID = np.array([0.55, 0.86, 1.15], "float32")


def ton(lignes, sombre, clair, ombre=None, variation=None):
    """Couleur d'une matière au soleil et à l'ombre, sur une bande de lignes de l'image."""
    a, b = couleur(sombre), couleur(clair)
    if ombre is None:
        ombre = tuple((c * part * FROID + [0.0, 0.03, bleu]).astype("float32") for c, part, bleu in ((a, 0.36, 0.06), (b, 0.5, 0.07)))
    else:
        ombre = tuple(map(couleur, ombre))
    niveau = rampe(0.45, 0.95, jour[lignes])
    if variation is not None:
        niveau = np.clip(niveau * 0.6 + variation[lignes] * 0.5, 0, 1)
    return melange(melange(ombre[0], ombre[1], np.clip((ciel[lignes] - 0.35) / 0.7, 0, 1)), melange(a, b, niveau), eclaire[lignes]).astype("float32")


bosquets = np.clip((bruit(5) * 0.6 + bruit(16) * 0.4 - 0.5) * 2.4 + 0.5, 0, 1)
taches = np.clip((bruit(18) * 0.4 + bruit(60) * 0.6 - 0.5) * 4, -1, 1)
grain2 = grain * 2 - 1
# Les Pyrénées et les Écrins n'étagent pas l'herbe et la roche aux mêmes altitudes.
vires = np.clip((flou(dem, 14 * K) - dem) / 24, -1, 1)
alpage = rampe(-0.3, 0.3, taches * 0.9 + cotes * 0.4 + (pente - 43) / 16 + (dem - 0.68 * HAUT) / 700 - creux * 0.8 - vires * 0.6)
nuance = np.clip((bruit(9) * 0.35 + bruit(34) * 0.65 - 0.5) * 2.6 + 0.5 + cotes * 0.25, 0, 1)
ecailles = np.clip((bruit(2.2) * 0.55 + bruit(7) * 0.45 - 0.5) * 2.6 + 0.5, 0, 1)
nu = np.maximum(rampe(37, 45, pente + grain2 * 6 - creux * 6 - vires * 4 + cotes * 12 + 13 * rampe(0.56 * HAUT, 0.745 * HAUT, dem) - 11), rampe(2450, 2750, dem + grain2 * 200) * 0.85)
del vires, paroi, cotes
blanc = neige()
del creux, nord, pente
# Un conifère cache la neige au sol ; un hêtre nu la laisse voir.
nus = SAISON in ("hiver", "printemps")
cache = {"coniferes": 0.62, "mixte": 0.5, "feuillus": 0.3 if nus else 0.55, "melezes": 0.3 if nus else 0.55}
masque_neige = blanc * (1 - np.max([arbres[nom] * part for nom, part in cache.items()], axis=0))
# Forêts fermées en plein, forêts ouvertes par bosquets.
presence = {nom: flou(rampe(0.38, 0.62, arbres[nom] * 0.72 + (bosquets - 0.5) * 0.9 * (arbres[nom] < 0.99) + 0.2 * (arbres[nom] >= 0.99)) * (arbres[nom] > 0), 0.8) for nom in ("feuillus", "coniferes", "melezes", "mixte")}
coniferes_mixtes = rampe(0.25, 0.75, bruit(4) * 0.55 + bruit(20) * 0.45)
modele_large = np.clip((flou(dem, 3 * K) - flou(dem, 30 * K)) / 160, -1, 1)


def colorer(b):
    """Couleur finale d'une bande de lignes, matière par matière, du sol vers la neige."""
    bande = melange(ton(b, *PALETTE["herbe"], variation=nuance), ton(b, *PALETTE["alpage"], variation=nuance), alpage[b])
    bande = melange(bande, ton(b, *PALETTE["lande"], variation=bosquets), arbres["lande"][b] * rampe(-0.7, 0.3, taches[b]) * 0.85)
    bande = melange(bande, ton(b, "8d7159", "e2bd94", ombre=("1d3444", "5d7888"), variation=ecailles), nu[b])
    for nom in ("feuillus", "coniferes", "melezes"):
        part = presence[nom][b]
        if nom != "melezes":
            mixte = presence["mixte"][b] * (coniferes_mixtes[b] if nom == "coniferes" else 1)
            part = part + mixte * (1 - part)
        bande = melange(bande, ton(b, *PALETTE[nom], variation=bosquets), part)
    bande = melange(bande, ton(b, "f3e4d2", "fcf7ef", ombre=("46658f", "a9bbd6")), masque_neige[b])
    bande = melange(bande, ton(b, "3f6f86", "6fa0ac", ombre=("24405c", "2f5573")), eau[b] * (1 - blanc[b] if SAISON == "hiver" else 1))
    bande *= 1 + 0.10 * modele_large[b][..., None] * (1 - eclaire[b][..., None])
    return np.clip(bande + grain2[b][..., None] * 0.014, 0, 1)


# Par bandes : toutes les couleurs d'un coup ne tiendraient pas en mémoire.
image = np.empty((N, N, 3), "float32")
for debut in range(0, N, 256):
    image[debut : debut + 256] = colorer(slice(debut, debut + 256))
del presence

courtes = flou(feuillage, 2 * K).astype("float32")
alentour = {"dem": dem, "image": image, "courtes": courtes}
for nom in set(globals()) - {"alentour"}:
    if isinstance(globals()[nom], np.ndarray) and globals()[nom].size > N and nom not in alentour:
        del globals()[nom]
del arbres
gc.collect()

# Coups de pinceau, du plus large au plus fin, dans le sens de la pente. Rayon, longueur, seuil, écart de teinte, opacité.
# Peints par morceaux qui se recouvrent, pour tenir dans la mémoire d'une petite machine.
LARGES = ((44, 3.2, 0, 0.05, 0.97), (24, 3.2, 0.03, 0.06, 0.96), (13, 3, 0.05, 0.06, 0.96))
FINES = ((7, 2.9, 0.06, 0.05, 0.96), (4, 2.8, 0.07, 0.035, 0.96), (2.4, 2.6, 0.09, 0.02, 0.95), (3.2, 1.4, 0, 0.02, 0.8))
# Les grandes touches gardent leur taille sur le terrain ; plus de finesse n'ajoute que des détails.
PASSES = LARGES if FINESSE == 1 else (*((rayon * 2, *reste) for rayon, *reste in LARGES), (13, 3, 0.05, 0.055, 0.96))
PASSES = (*PASSES, *FINES)
MORCEAUX, MARGE = 4, 192 * FINESSE
cote = N // MORCEAUX
peinture = np.zeros((2 * N, 2 * N, 3), "uint8")


def morceau(place):
    """Peint un morceau avec sa marge, puis range ce qui n'est pas la marge."""
    ligne, colonne = place
    haut, gauche = ligne * cote, colonne * cote
    y0, x0 = max(0, haut - MARGE), max(0, gauche - MARGE)
    y1, x1 = min(N, haut + cote + MARGE), min(N, gauche + cote + MARGE)
    local = image[y0:y1, x0:x1]
    h, l = local.shape[:2]
    grand = cv2.resize(local, (2 * l, 2 * h), interpolation=cv2.INTER_CUBIC)
    toile = np.ascontiguousarray(cv2.resize(flou(local, 18), (2 * l, 2 * h)).astype("float32"))
    traits = np.ascontiguousarray(courtes[y0:y1, x0:x1])
    # Place du morceau dans le monde : c'est elle qui décide de chaque coup de pinceau.
    ici = [ctypes.c_double(2 * (round(debut * PAS) + v)) for debut, v in ((X0, x0), (Y0, y0))]
    for passe, (rayon, longueur, seuil, ecart, opacite) in enumerate(PASSES, 1):
        doux = flou(np.ascontiguousarray(dem[y0:y1, x0:x1]), max(1.2, rayon * 0.55))
        dx, dy = (np.ascontiguousarray(-cv2.Sobel(doux, cv2.CV_32F, *axe, ksize=3)) for axe in ((1, 0), (0, 1)))
        modele = np.ascontiguousarray(flou(grand, max(0.5, rayon * 0.27)).astype("float32"))
        outil.couche(adresse(modele), adresse(toile), adresse(dx), adresse(dy), adresse(traits), 2 * l, 2 * h, reel(rayon), reel(longueur), reel(seuil), reel(ecart), reel(opacite), reel(0.004 if seuil == 0 and rayon < 10 else 0), *ici, passe)
    toile = toile[2 * (haut - y0) :, 2 * (gauche - x0) :][: 2 * cote, : 2 * cote]
    grains = (au_hasard(*(np.arange(2 * cote) + 2 * (round(debut * PAS) + v) for debut, v in ((X0, gauche), (Y0, haut))), 5000) - 0.5) * 0.03
    peinture[2 * haut : 2 * (haut + cote), 2 * gauche : 2 * (gauche + cote)] = np.clip((toile + grains[..., None]) * 255, 0, 255).astype("uint8")


with ThreadPoolExecutor(2) as equipe:
    for _ in equipe.map(morceau, [(ligne, colonne) for ligne in range(MORCEAUX) for colonne in range(MORCEAUX)]):
        gc.collect()
peinture = peinture[2 * BORD : -2 * BORD, 2 * BORD : -2 * BORD]


def opacite():
    """Bords fondus là où aucun secteur ne suit : au-delà, l'appli continue en aplats de papier. En 64 points par tuile."""
    fin, large = 64, 0.5  # largeur du fondu, en tuiles
    colonnes, lignes = (np.arange(debut - 1, debut + COTE + 1) // TUILES_PAR_SECTEUR for debut in INTERIEUR[:2])
    peintes = np.array([[(colonne, ligne) in CIBLE for colonne in colonnes] for ligne in lignes], "uint8")
    distance = cv2.distanceTransform(cv2.copyMakeBorder(np.kron(peintes, np.ones((fin, fin), "uint8")), 1, 1, 1, 1, cv2.BORDER_REPLICATE), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    dedans = distance[1 + fin : 1 + (COTE + 1) * fin, 1 + fin : 1 + (COTE + 1) * fin]
    return rampe(0, large * fin, dedans - 0.5) * 255


# Tuiles de 512 px. Qualité 62 : un quart de poids en moins que 74, sans différence visible, et tous les massifs tiennent dans la part gratuite.
# Un extrait ne tombe pas forcément juste au zoom 13.
bords = opacite()
poids, nombre = 0, 0
for zoom in (16,) if FINESSE == 2 else (15, 14) if "EXTRAIT" in os.environ else (15, 14, 13):
    taille = int(512 * COTE * 2 ** (zoom - Z))
    niveau = peinture if taille == peinture.shape[0] else cv2.resize(peinture, (taille, taille), interpolation=cv2.INTER_AREA)
    alpha = cv2.resize(bords, (taille, taille), interpolation=cv2.INTER_LINEAR).round().astype("uint8")
    px, py = (int(v * 2 ** (zoom - Z)) for v in INTERIEUR[:2])
    for i in range(taille // 512):
        os.makedirs(f"tuiles/{PEINTURE}/{zoom}/{px + i}", exist_ok=True)
        for j in range(taille // 512):
            carre = slice(j * 512, (j + 1) * 512), slice(i * 512, (i + 1) * 512)
            tuile = niveau[carre] if alpha[carre].min() == 255 else np.dstack([niveau[carre], alpha[carre]])
            chemin = f"tuiles/{PEINTURE}/{zoom}/{px + i}/{py + j}.webp"
            Image.fromarray(tuile).save(chemin, quality=62, method=6)
            poids, nombre = poids + os.path.getsize(chemin), nombre + 1
print(f"{SECTEUR}-{PEINTURE}, finesse {FINESSE} : {nombre} tuiles, {poids / 1e6:.1f} Mo")
