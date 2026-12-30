"""Récupère la dernière neige vue par Sentinel-2 sur chaque massif et la range dans site/neige/.

Usage : CDSE_S3_KEY=... CDSE_S3_SECRET=... python neige.py    (demande boto3, numpy, pillow et rasterio)
Source : Copernicus Land Monitoring Service, couverture neigeuse à 20 m. Les clés ne doivent jamais être écrites ici.

Pour chaque massif : <massif>.json (date, zone, image) et une image dont le rouge porte la part de neige au sol
et le vert la qualité, avec les codes de la source (205 nuage, 210 eau, 255 hors image).
"""
import datetime
import json
import math
import os
import re
import time
import urllib.parse
import urllib.request
from functools import lru_cache

import boto3
import numpy as np
import rasterio
from botocore.exceptions import BotoCoreError, ClientError
from PIL import Image
from rasterio.io import MemoryFile
from rasterio.transform import from_bounds
from rasterio.warp import Resampling, reproject

from site_actuel import reprendre

CATALOGUE = "https://catalogue.dataspace.copernicus.eu/odata/v1/Products"
JOURS = 25
# Un passage compte s'il montre au moins ce tiers du massif : le plus récent l'emporte, jamais un mélange de dates.
VISIBLE = 0.3
METRES = 20
MARGE = 0.012  # degrés autour du contour : les sommets de frontière tombent parfois juste dehors
HORS_IMAGE = 255
NOM = re.compile(r"CLMS_WSI_FSC_020m_T(\w{5})_(\d{4})(\d\d)(\d\d)T\d{6}_S2\w_V(\d+)")


def passages(zone):
    """Produits qui touchent la zone, groupés par jour, du plus récent au plus ancien."""
    ouest, sud, est, nord = zone
    coins = ",".join(f"{x} {y}" for x, y in ((ouest, sud), (est, sud), (est, nord), (ouest, nord), (ouest, sud)))
    depuis = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=JOURS)).strftime("%Y-%m-%dT00:00:00Z")
    filtre = f"contains(Name,'WSI_FSC_020m') and ContentDate/Start gt {depuis} and OData.CSC.Intersects(area=geography'SRID=4326;POLYGON(({coins}))')"
    adresse = f"{CATALOGUE}?{urllib.parse.urlencode({'$filter': filtre, '$orderby': 'ContentDate/Start desc', '$top': 100})}"
    for essai in range(3):
        try:
            with urllib.request.urlopen(adresse, timeout=90) as reponse:
                produits = json.load(reponse)["value"]
            break
        except OSError:
            if essai == 2:
                raise
            time.sleep(15)
    jours = {}
    for produit in produits:
        if nom := NOM.fullmatch(produit["Name"]):
            jours.setdefault("-".join(nom.groups()[1:4]), []).append(produit)
    return sorted(jours.items(), reverse=True)


def taille(zone):
    ouest, sud, est, nord = zone
    hauteur = (nord - sud) * 111_320
    largeur = (est - ouest) * 111_320 * math.cos(math.radians((sud + nord) / 2))
    return round(largeur / METRES), round(hauteur / METRES)


def lire_couche(contenu, zone):
    largeur, hauteur = taille(zone)
    grille = np.full((hauteur, largeur), HORS_IMAGE, "uint8")
    with MemoryFile(contenu) as memoire, memoire.open() as source:
        # Au plus proche : une moyenne mélangerait la neige avec les codes « nuage » et « eau ».
        reproject(rasterio.band(source, 1), grille, dst_transform=from_bounds(*zone, largeur, hauteur), dst_crs="EPSG:4326", dst_nodata=HORS_IMAGE, resampling=Resampling.nearest)
    return grille


@lru_cache(maxsize=24)
def telecharger(s3, chemin, sorte):
    """Une image couvre plusieurs massifs voisins : elle ne se demande qu'une fois."""
    dossier = chemin.removeprefix("/eodata/")
    cles = [objet["Key"] for objet in s3.list_objects_v2(Bucket="eodata", Prefix=f"{dossier}/").get("Contents", [])]
    cle = next((c for c in cles if c.endswith(f"_{sorte}.tif")), None)
    if cle is None:
        raise RuntimeError(f"{chemin} : couche {sorte} absente")
    return s3.get_object(Bucket="eodata", Key=cle)["Body"].read()


def assembler(couches):
    """Réunit les images voisines d'un même jour : là où l'une ne voit rien, l'autre peut voir."""
    neige, qualite = couches[0]
    for autre_neige, autre_qualite in couches[1:]:
        mieux = (neige > 100) & ((autre_neige <= 100) | (neige == HORS_IMAGE))
        neige, qualite = np.where(mieux, autre_neige, neige), np.where(mieux, autre_qualite, qualite)
    return neige, qualite


def visible(neige):
    """Part du massif vraiment vue. L'eau (210) n'est pas un manque."""
    return float(((neige <= 100) | (neige == 210)).mean())


def choisir(jours, lire_jour):
    """Premier jour assez dégagé en remontant le temps ; à défaut, le plus dégagé."""
    meilleur = None
    for date, produits in jours:
        neige, qualite = lire_jour(produits)
        part = visible(neige)
        print(f"  {date} : {part:.0%} visible")
        if meilleur is None or part > meilleur[0]:
            meilleur = (part, date, neige, qualite)
        if part >= VISIBLE:
            break
    return meilleur


def publier(nom, zone, s3):
    en_ligne = reprendre(f"neige/{nom}.json")
    en_ligne = json.loads(en_ligne) if en_ligne else None
    if en_ligne:
        reprendre(f"neige/{en_ligne['image']}")
    jours = passages(zone)
    if not jours:
        print(f"{nom} : aucun passage depuis {JOURS} jours")
        return
    vus = [produit["Name"] for _, produits in jours for produit in produits]
    if en_ligne and en_ligne.get("dernierPassage") == vus[0]:
        print(f"{nom} : rien de nouveau, neige du {en_ligne['date']}")
        return

    def lire_jour(produits):
        return assembler([(lire_couche(telecharger(s3, p["S3Path"], "FSCOG"), zone), lire_couche(telecharger(s3, p["S3Path"], "FSCOG-QA"), zone)) for p in produits])

    part, date, neige, qualite = choisir(jours, lire_jour)
    if part == 0:
        print(f"{nom} : rien de visible depuis {JOURS} jours")
        return
    os.makedirs("site/neige", exist_ok=True)
    image = f"{nom}-{date}.png"
    Image.fromarray(np.dstack([neige, qualite, np.zeros_like(neige)])).save(f"site/neige/{image}", optimize=True)
    with open(f"site/neige/{nom}.json", "w", encoding="utf-8") as fichier:
        json.dump({"date": date, "box": zone, "image": image, "visible": round(part, 2), "dernierPassage": vus[0], "source": "Copernicus Land Monitoring Service"}, fichier, ensure_ascii=False)
    print(f"{nom} : neige du {date}, {part:.0%} du massif visible")


def main():
    with open("fiches.json", encoding="utf-8") as fichier:
        massifs = {nom: [round(bord + marge, 3) for bord, marge in zip(fiche["cadre"], (-MARGE, -MARGE, MARGE, MARGE))] for nom, fiche in json.load(fichier)["massifs"].items()}
    cle, secret = (os.environ.get(nom, "").strip() for nom in ("CDSE_S3_KEY", "CDSE_S3_SECRET"))
    s3 = boto3.client("s3", endpoint_url="https://eodata.dataspace.copernicus.eu", aws_access_key_id=cle or "absente", aws_secret_access_key=secret or "absente", region_name="default")
    echecs = []
    for nom, zone in massifs.items():
        try:
            publier(nom, zone, s3)
        except ClientError as erreur:
            # Le code seul : le journal de ce dépôt est public.
            echecs.append(f"{nom} : Copernicus refuse ({erreur.response['Error'].get('Code')})")
        except (BotoCoreError, OSError, RuntimeError) as erreur:
            echecs.append(f"{nom} : {type(erreur).__name__}")
    if not cle or not secret:
        echecs.append("Secret CDSE_S3_KEY ou CDSE_S3_SECRET absent")
    if echecs:
        raise SystemExit("\n".join(echecs))


if __name__ == "__main__":
    main()
