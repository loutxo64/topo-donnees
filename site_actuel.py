"""Reprise de ce qui est déjà en ligne : chaque publication remplace tout le site, une panne ne doit donc rien effacer."""
import os
import urllib.error
import urllib.request

SITE = "https://loutxo64.github.io/topo-donnees"


def reprendre(chemin):
    """Copie un fichier publié dans site/ et le renvoie. None s'il n'existe pas encore."""
    try:
        with urllib.request.urlopen(f"{SITE}/{chemin}", timeout=60) as reponse:
            contenu = reponse.read()
    except urllib.error.URLError:
        return None
    os.makedirs(os.path.dirname(f"site/{chemin}"), exist_ok=True)
    with open(f"site/{chemin}", "wb") as fichier:
        fichier.write(contenu)
    return contenu
