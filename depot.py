"""Dépose des fichiers dans le stockage R2 `topo-donnees`, sans jamais dépasser la part gratuite.

Usage : python depot.py <dossier> [préfixe]
Cloudflare n'a pas de plafond pour R2 : les verrous sont ici. Tout dépôt passe par ce script, un seul à la fois
(groupe `depot` des automatismes), et rien ne s'ajoute à la main. Part gratuite par mois : 10 Go et 1 million d'écritures.
"""
import gzip
import hashlib
import json
import mimetypes
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

STOCKAGE = "topo-donnees"
ADRESSE = "https://beb8f230f66480019bd40baba2a7373a.r2.cloudflarestorage.com"
PLACE_MAX = 9_000_000_000  # octets
ECRITURES_MAX = 800_000  # par mois ; lister compte aussi, par millier de fichiers
PAR_PAGE = 1000
mimetypes.add_type("image/webp", ".webp")


class Refus(SystemExit):
    """Dépôt refusé avant le premier envoi."""


def nom_du_compte(jour=None):
    return f"_compte/{(jour or datetime.now(timezone.utc)):%Y-%m}.json"


def duree(cle):
    """Combien de temps garder une copie. Un dossier daté ne change jamais ; le reste est remplacé sur place."""
    if any(len(m) == 8 and m.isdigit() for m in cle.split("/")):
        return "public, max-age=31536000, immutable"
    return "public, max-age=86400" if cle.endswith(".webp") else "public, max-age=300"


def prevoir(existants, nouveaux, ecritures):
    """Ce qu'il faut envoyer, ou un refus. `existants` et `nouveaux` : clé -> (taille, empreinte)."""
    envois = [cle for cle, fiche in nouveaux.items() if existants.get(cle) != fiche]
    # Compté comme si l'ancienne et la nouvelle version cohabitaient : c'est le pic qui est facturé.
    place = sum(taille for taille, _ in existants.values()) + sum(nouveaux[cle][0] for cle in envois)
    if envois and place > PLACE_MAX:
        raise Refus(f"Refusé : le stockage monterait à {place / 1e9:.2f} Go, pour {PLACE_MAX / 1e9:.0f} Go permis. Rien n'est envoyé.")
    total = ecritures + len(envois) + 1
    if envois and total > ECRITURES_MAX:
        raise Refus(f"Refusé : {total} écritures ce mois-ci, pour {ECRITURES_MAX} permises. Rien n'est envoyé.")
    return envois, place, total


def contenu(chemin, cle):
    """Octets à ranger. Les données de terrain pèsent cinq fois moins une fois compressées ; le navigateur les ouvre tout seul."""
    with open(chemin, "rb") as fichier:
        octets = fichier.read()
    return gzip.compress(octets, 9, mtime=0) if compresse(cle) else octets


def compresse(cle):
    return cle.startswith("terrain/") and cle.endswith(".json")


def lire_dossier(dossier, prefixe=""):
    fiches, chemins = {}, {}
    for racine, _, noms in os.walk(dossier):
        for nom in noms:
            chemin = os.path.join(racine, nom)
            cle = "/".join(filter(None, (prefixe.strip("/"), os.path.relpath(chemin, dossier).replace(os.sep, "/"))))
            if cle.startswith("_"):
                raise Refus(f"Refusé : {cle}, les noms en _ sont réservés.")
            octets = contenu(chemin, cle)
            fiches[cle] = (len(octets), hashlib.md5(octets).hexdigest())
            chemins[cle] = chemin
    return fiches, chemins


def ouvrir():
    import boto3
    from botocore.config import Config

    return boto3.client(
        "s3", endpoint_url=ADRESSE, region_name="auto", aws_access_key_id=os.environ["R2_ACCESS_KEY_ID"].strip(), aws_secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"].strip(),
        config=Config(max_pool_connections=32, retries={"max_attempts": 4, "mode": "standard"}, request_checksum_calculation="when_required", response_checksum_validation="when_required"),
    )


def inventaire(r2):
    """Tout ce que contient le stockage, et le nombre de demandes que cette lecture a coûté."""
    fiches, pages = {}, 0
    for page in r2.get_paginator("list_objects_v2").paginate(Bucket=STOCKAGE):
        pages += 1
        fiches.update({objet["Key"]: (objet["Size"], objet["ETag"].strip('"')) for objet in page.get("Contents", [])})
    return fiches, pages


def ecritures_du_mois(r2, existants):
    if nom_du_compte() not in existants:
        return 0
    return json.load(r2.get_object(Bucket=STOCKAGE, Key=nom_du_compte())["Body"])["ecritures"]


def deposer(dossier, prefixe="", r2=None):
    r2 = r2 or ouvrir()
    nouveaux, chemins = lire_dossier(dossier, prefixe)
    existants, pages = inventaire(r2)
    envois, place, total = prevoir(existants, nouveaux, ecritures_du_mois(r2, existants) + pages)
    if envois:
        # Compté avant d'envoyer : un dépôt coupé en route ne doit pas faire oublier ses écritures.
        r2.put_object(Bucket=STOCKAGE, Key=nom_du_compte(), Body=json.dumps({"ecritures": total}).encode(), ContentType="application/json")

    def envoyer(cle):
        r2.put_object(
            Bucket=STOCKAGE, Key=cle, Body=contenu(chemins[cle], cle), ContentType=mimetypes.guess_type(cle)[0] or "application/octet-stream", CacheControl=duree(cle),
            **({"ContentEncoding": "gzip"} if compresse(cle) else {}),
        )

    # Le sommaire annonce les autres fichiers : il part en dernier.
    envois.sort(key=lambda cle: cle.endswith("sommaire.json"))
    fin = [cle for cle in envois if cle.endswith("sommaire.json")]
    with ThreadPoolExecutor(24) as equipe:
        list(equipe.map(envoyer, envois[: len(envois) - len(fin)]))
    for cle in fin:
        envoyer(cle)
    print(f"{len(envois)} envoyés, {len(nouveaux) - len(envois)} déjà à jour. Stockage : {place / 1e9:.2f} Go sur {PLACE_MAX / 1e9:.0f}. Écritures du mois : {total} sur {ECRITURES_MAX}.")
    return envois


if __name__ == "__main__":
    deposer(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "")
