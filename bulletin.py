"""Récupère le bulletin avalanche du jour de chaque massif et le range en JSON dans site/avalanche/.

Usage : METEOFRANCE_API_KEY=... python bulletin.py
La clé vient du portail des API de Météo-France (API « Données Publiques BRA »). Un identifiant d'application convient aussi. Elle ne doit jamais être écrite ici.
"""
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

from site_actuel import reprendre

ADRESSE = "https://public-api.meteofrance.fr/public/DPBRA/v1/massif/BRA?id-massif={}&format=xml"

JETON = "https://portail-api.meteofrance.fr/token"

# Le contour de l'Andorre existe encore chez Météo-France, mais plus son bulletin (réponse 404 le 30/12/2026).
SANS_BULLETIN = {"andorre"}


def entier(valeur):
    """Null si la valeur manque ; -1 veut dire « sans objet » chez Météo-France."""
    texte = (valeur or "").strip()
    return int(texte) if texte.isdigit() else None


def texte(racine, chemin):
    contenu = racine.findtext(chemin)
    return contenu.strip() if contenu and contenu.strip() else None


def neige_fraiche(racine):
    """Neige tombée en 24 h, sur les jours passés. L'autre liste du bulletin va jusqu'au lendemain : ce sont des prévisions."""
    liste = racine.find("BSH/NEIGEFRAICHE")
    if liste is None:
        return None
    return {
        "altitude": entier(liste.get("ALTITUDESS")),
        "jours": [{"date": (j.get("DATE") or "")[:10], "min": entier(j.get("SS24Min")), "max": entier(j.get("SS24Max"))} for j in liste.findall("NEIGE24H")],
    }


def lire(xml, attendu):
    """Reprend les champs du bulletin sans rien interpréter : un champ absent reste absent."""
    racine = ET.fromstring(xml)
    if racine.get("TYPEBULLETIN") != "BRA" or racine.get("ID") != str(attendu):
        raise ValueError(f"Bulletin inattendu : {racine.get('TYPEBULLETIN')} {racine.get('ID')}")
    risque = racine.find("CARTOUCHERISQUE/RISQUE")
    risque = risque.attrib if risque is not None else {}
    neige = racine.find("ENNEIGEMENT")
    return {
        "massif": racine.get("MASSIF"),
        "emis": racine.get("DATEBULLETIN"),
        "valableJusqua": racine.get("DATEVALIDITE"),
        # Risque de 1 à 5. Deux valeurs quand il change avec l'altitude, et une évolution dans la journée.
        "risque": {
            "maximum": entier(risque.get("RISQUEMAXI")),
            "bas": entier(risque.get("RISQUE1")),
            "basEvolution": entier(risque.get("EVOLURISQUE1")),
            "haut": entier(risque.get("RISQUE2")),
            "hautEvolution": entier(risque.get("EVOLURISQUE2")),
            "altitude": entier(risque.get("ALTITUDE")),
            "commentaire": (risque.get("COMMENTAIRE") or "").strip() or None,
        },
        "lendemain": texte(racine, "CARTOUCHERISQUE/RisqueJ2"),
        "resume": texte(racine, "CARTOUCHERISQUE/RESUME"),
        "stabilite": texte(racine, "STABILITE/TEXTE"),
        "qualite": texte(racine, "QUALITE/TEXTE"),
        "enneigement": None if neige is None else {
            "limiteSud": entier(neige.get("LimiteSud")),
            "limiteNord": entier(neige.get("LimiteNord")),
            "niveaux": [{"altitude": entier(n.get("ALTI")), "nord": entier(n.get("N")), "sud": entier(n.get("S"))} for n in neige.findall("NIVEAU")],
        },
        "neigeFraiche": neige_fraiche(racine),
        "source": "Météo-France",
    }


def est_identifiant(cle):
    """Identifiant d'application du portail : « client:secret » en base 64."""
    try:
        morceaux = base64.b64decode(cle, validate=True).decode("ascii").split(":")
    except ValueError:
        return False
    return len(morceaux) == 2 and all(morceaux)


def est_tronquee(cle):
    """Début d'une clé d'API, copié jusqu'au premier point : on y lit l'en-tête, pas la suite."""
    try:
        entete = json.loads(base64.urlsafe_b64decode(cle + "=" * (-len(cle) % 4)))
    except ValueError:
        return False
    return isinstance(entete, dict) and "alg" in entete


def acces(cle):
    """En-tête à joindre aux demandes. Un identifiant d'application s'échange contre un jeton d'une heure."""
    if not est_identifiant(cle):
        return {"apikey": cle}
    demande = urllib.request.Request(JETON, data=b"grant_type=client_credentials", headers={"Authorization": f"Basic {cle}"})
    try:
        with urllib.request.urlopen(demande, timeout=60) as reponse:
            jeton = json.loads(reponse.read())["access_token"]
    except urllib.error.HTTPError as erreur:
        try:
            reponse = json.loads(erreur.read())
            motif = f"{reponse.get('error')} : {reponse.get('error_description')}"
        except (ValueError, AttributeError):
            motif = "sans explication"
        raise SystemExit(f"Météo-France refuse l'identifiant d'application (code {erreur.code}, {motif})")
    print("Identifiant d'application accepté")
    return {"Authorization": f"Bearer {jeton}"}


def raison(erreur, cle):
    """Explique un refus sans rien montrer de la clé : le journal de ce dépôt est public."""
    try:
        reponse = json.loads(erreur.read())
        lignes = [f"Réponse : {reponse.get('code')} {reponse.get('message')}"]
    except (ValueError, AttributeError):
        lignes = ["Réponse sans explication"]
    parties = cle.split(".")
    if len(parties) != 3:
        indices = [nom for nom, vrai in {
            "clé coupée au premier point": est_tronquee(cle),
            "espaces ou retours à la ligne": any(c.isspace() for c in cle),
            "guillemets": any(c in cle for c in "\"'"),
            "commande curl": "curl" in cle,
        }.items() if vrai]
        return lignes + [f"Le secret n'a pas la forme d'une clé d'API. Indices : {', '.join(indices) or 'aucun'}"]
    try:
        contenu = json.loads(base64.urlsafe_b64decode(parties[1] + "=" * (-len(parties[1]) % 4)))
    except ValueError:
        return lignes + ["Le secret ressemble à une clé, mais il est abîmé : copie incomplète ?"]
    if "exp" in contenu:
        lignes.append("Clé expirée" if contenu["exp"] < time.time() else "Clé encore valable")
    apis = [str(api.get("name")) for api in contenu.get("subscribedAPIs") or []]
    lignes.append(f"Type : {contenu.get('token_type') or 'non précisé'}, API couvertes : {', '.join(apis) or 'aucune indiquée'}")
    return lignes


def telecharger(numero, cle, entete):
    demande = urllib.request.Request(ADRESSE.format(numero), headers={**entete, "accept": "application/xml"})
    for essai in range(3):
        try:
            with urllib.request.urlopen(demande, timeout=60) as reponse:
                return reponse.read()
        except urllib.error.HTTPError as erreur:
            if erreur.code in (401, 403):
                raise SystemExit("\n".join([f"Météo-France refuse la clé (code {erreur.code})", *raison(erreur, cle)]))
            if essai == 2:
                raise
        except urllib.error.URLError:
            if essai == 2:
                raise
        time.sleep(10)


def numeros():
    """Numéro du bulletin de chaque massif qui en a un."""
    with open("fiches.json", encoding="utf-8") as fichier:
        return {nom: fiche["avalanche"] for nom, fiche in json.load(fichier)["massifs"].items() if nom not in SANS_BULLETIN}


def main():
    massifs = numeros()
    if 6 <= time.gmtime().tm_mon <= 10:
        print("Hors saison : Météo-France publie le bulletin de novembre à mai")
        return
    for nom in massifs:
        reprendre(f"avalanche/{nom}.json")
    cle = os.environ.get("METEOFRANCE_API_KEY", "").strip()
    if not cle:
        raise SystemExit("Secret METEOFRANCE_API_KEY absent")
    entete = acces(cle)
    os.makedirs("site/avalanche", exist_ok=True)
    echecs = []
    for nom, numero in massifs.items():
        time.sleep(1.2)  # 60 demandes par minute au plus
        try:
            bulletin = lire(telecharger(numero, cle, entete), numero)
        except (OSError, ValueError, ET.ParseError) as erreur:
            # Celui d'hier reste en ligne avec sa date : l'appli dit elle-même qu'il est dépassé.
            echecs.append(f"{nom} : {type(erreur).__name__} {erreur}")
            continue
        with open(f"site/avalanche/{nom}.json", "w", encoding="utf-8") as fichier:
            json.dump(bulletin, fichier, ensure_ascii=False, indent=1)
        print(f"{nom} : risque {bulletin['risque']['maximum']}, valable jusqu'au {bulletin['valableJusqua']}")
    if echecs:
        raise SystemExit("\n".join(echecs))


if __name__ == "__main__":
    sys.exit(main())
