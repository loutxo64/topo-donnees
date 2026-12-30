"""Annonce les données de terrain (refuges, eau, nature, itinéraires, treks) puis les dépose dans R2.

Usage : python terrain.py            écrit terrain/sommaire.json, à commiter avec les fichiers
        python terrain.py deposer    dépose terrain/ dans R2
Le sommaire donne, par massif, la date et l'empreinte de chaque fichier : l'appli ne redemande que ce qui a changé.
Une version ratée se retire en remettant les anciens fichiers, puis en relançant ce script : la date avance, l'appli suit.
"""
import hashlib
import json
import os
import sys
from datetime import datetime, timezone

DOSSIER = "terrain"
SOMMAIRE = f"{DOSSIER}/sommaire.json"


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
