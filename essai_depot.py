"""Essai réel du stockage : dépose un petit fichier, le relit par l'adresse publique, et vérifie que les verrous tiennent.

Coûte trois écritures par passage. Le fichier `essai/temoin.json` reste en place : il sert de témoin.
"""
import json
import os
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

import depot

PUBLIC = "https://topo-donnees.flamfest.org"


def demander(adresse):
    requete = urllib.request.Request(adresse, headers={"User-Agent": "topo-donnees/1", "Origin": "https://topo.flamfest.org"})
    try:
        with urllib.request.urlopen(requete, timeout=30) as reponse:
            return reponse.status, dict(reponse.headers), reponse.read()
    except urllib.error.HTTPError as erreur:
        return erreur.code, dict(erreur.headers), b""


def verifier(nom, vrai, detail=""):
    print(("ok     " if vrai else "ECHEC  ") + nom, detail)
    if not vrai:
        raise SystemExit(1)


r2 = depot.ouvrir()
with tempfile.TemporaryDirectory() as dossier:
    # L'heure change à chaque essai : il y a toujours quelque chose à envoyer.
    contenu = json.dumps({"essai": f"{datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S}"}).encode()
    with open(os.path.join(dossier, "temoin.json"), "wb") as fichier:
        fichier.write(contenu)
    place_max, depot.PLACE_MAX = depot.PLACE_MAX, 1
    try:
        depot.deposer(dossier, "essai", r2)
        refuse = False
    except depot.Refus as refus:
        refuse, message = True, str(refus)
    verifier("un dépôt trop lourd est refusé", refuse, message if refuse else "")
    depot.PLACE_MAX = place_max
    depot.deposer(dossier, "essai", r2)

lu = r2.get_object(Bucket=depot.STOCKAGE, Key="essai/temoin.json")["Body"].read()
verifier("le fichier est dans le stockage", lu == contenu)

for _ in range(10):  # l'adresse vient peut-être d'être créée, et la copie gardée dure cinq minutes
    try:
        etat, entetes, corps = demander(f"{PUBLIC}/essai/temoin.json")
    except urllib.error.URLError as erreur:
        etat, entetes, corps = 0, {}, str(erreur).encode()
    if etat == 200:
        break
    time.sleep(20)
entetes = {cle.lower(): valeur for cle, valeur in entetes.items()}
verifier("l'adresse publique répond", etat == 200 and "essai" in json.loads(corps), f"{etat} {entetes.get('content-type')} {entetes.get('cache-control')}")
verifier("lisible depuis le web, Android et iOS", entetes.get("access-control-allow-origin") == "*")
verifier("le compte des écritures reste caché", demander(f"{PUBLIC}/{depot.nom_du_compte()}")[0] == 404)
verifier("un fichier absent répond 404", demander(f"{PUBLIC}/essai/rien.json")[0] == 404)
verifier("le stockage refuse une lecture directe", demander(f"{depot.ADRESSE}/{depot.STOCKAGE}/essai/temoin.json")[0] in (400, 401, 403))
