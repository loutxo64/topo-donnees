"""Dit s'il faut publier : les passages du soir sont nombreux, car GitHub en saute, et un seul suffit.

Écrit « publier=true » ou « publier=false » pour le workflow. Dans le doute, on publie.
"""
import json
import os
import urllib.error
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

from site_actuel import SITE


def a_jour(validites, maintenant):
    """Vrai si chaque bulletin en ligne vaut encore demain : c'est celui paru cet après-midi."""
    return bool(validites) and all(v is not None and v[:10] > maintenant.strftime("%Y-%m-%d") for v in validites)


def validite(nom):
    try:
        with urllib.request.urlopen(f"{SITE}/avalanche/{nom}.json", timeout=60) as reponse:
            return json.loads(reponse.read()).get("valableJusqua")
    except (urllib.error.URLError, ValueError):
        return None


def main():
    maintenant = datetime.now(ZoneInfo("Europe/Paris"))
    # Le matin, on republie toujours : le bulletin a pu être corrigé dans la nuit.
    soir = os.environ.get("EVENEMENT") == "schedule" and maintenant.hour >= 16 and maintenant.month not in range(6, 11)
    with open("fiches.json", encoding="utf-8") as fichier:
        validites = [validite(nom) for nom in json.load(fichier)["massifs"]] if soir else []
    publier = not a_jour(validites, maintenant)
    print(f"Bulletins en ligne : {validites or 'non vérifiés'}")
    print(f"publier={str(publier).lower()}")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as sortie:
        sortie.write(f"publier={str(publier).lower()}\n")


if __name__ == "__main__":
    main()
