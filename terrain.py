"""Annonce les données de terrain (refuges, eau, nature, itinéraires, treks) puis les dépose dans R2.

Un dossier par secteur (refuges, eau, commerces, sentiers, itinéraires, lieux) et un par massif (nature, treks).

Usage : python terrain.py            écrit terrain/sommaire.json et terrain/itineraires.json, à commiter avec les fichiers
        python terrain.py deposer    dépose terrain/ dans R2
Le sommaire donne, par dossier, la date et l'empreinte de chaque fichier : l'appli ne redemande que ce qui a changé.
Une version ratée se retire en remettant les anciens fichiers, puis en relançant ce script : la date avance, l'appli suit.
"""
import glob
import hashlib
import json
import os
import sys
from datetime import datetime, timezone

DOSSIER = "terrain"
SOMMAIRE = f"{DOSSIER}/sommaire.json"
# Nombre d'itinéraires par massif : la carte vue de loin le montre sans rien charger d'autre.
COMPTES = f"{DOSSIER}/itineraires.json"


def resumer(ancien, maintenant):
    sommaire = {}
    for massif in sorted(m for m in os.listdir(DOSSIER) if os.path.isdir(f"{DOSSIER}/{m}")):
        fichiers = {}
        for nom in sorted(os.listdir(f"{DOSSIER}/{massif}")):
            with open(f"{DOSSIER}/{massif}/{nom}", "rb") as fichier:
                contenu = fichier.read()
            json.loads(contenu)  # un fichier coupé ne doit jamais partir
            fichiers[nom.removesuffix(".json")] = hashlib.md5(contenu).hexdigest()[:8]
        avant = ancien.get(massif, {})
        sommaire[massif] = {"date": avant["date"] if avant.get("fichiers") == fichiers else maintenant, "fichiers": fichiers}
    return sommaire


def massif_de(lon, lat, contours):
    """Massif qui contient ce point, sinon celui dont un sommet du contour est le plus proche : on part souvent de la vallée."""
    proche = (float("inf"), None)
    for nom, contour in contours.items():
        dedans = False
        for (x1, y1), (x2, y2) in zip(contour, contour[1:] + contour[:1]):
            if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1:
                dedans = not dedans
        if dedans:
            return nom
        # Sous nos latitudes, un degré de longitude vaut environ 0,71 degré de latitude.
        proche = min(proche, (min(((lon - x) * 0.71) ** 2 + (lat - y) ** 2 for x, y in contour), nom))
    return proche[1]


def compter(contours):
    comptes = {}
    for chemin in sorted(glob.glob(f"{DOSSIER}/*/itineraires-*.json")):
        with open(chemin, encoding="utf-8") as fichier:
            for itineraire in json.load(fichier)["routes"]:
                nom = massif_de(*itineraire["points"][0][:2], contours)
                comptes[nom] = comptes.get(nom, 0) + 1
    return comptes


def lire():
    try:
        with open(SOMMAIRE, encoding="utf-8") as fichier:
            return json.load(fichier)
    except FileNotFoundError:
        return {}


if __name__ == "__main__":
    if sys.argv[1:] == ["deposer"]:
        import depot

        if resumer(lire(), "") != lire():
            raise SystemExit("Sommaire en retard sur les fichiers : lancer python terrain.py, puis commiter")
        depot.deposer(DOSSIER, DOSSIER)
    else:
        nouveau = resumer(lire(), f"{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ}")
        with open(SOMMAIRE, "w", encoding="utf-8") as fichier:
            json.dump(nouveau, fichier, indent=1, sort_keys=True)
            fichier.write("\n")
        with open("fiches.json", encoding="utf-8") as fichier:
            contours = {nom: fiche["contour"] for nom, fiche in json.load(fichier)["massifs"].items()}
        with open(COMPTES, "w", encoding="utf-8") as fichier:
            json.dump(compter(contours), fichier, indent=1, sort_keys=True)
            fichier.write("\n")
