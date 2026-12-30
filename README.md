# topo-donnees

Données ouvertes préparées chaque jour pour Topo, une application personnelle de randonnée.

| Dossier publié | Contenu | Source | Rythme |
| --- | --- | --- | --- |
| `avalanche/<massif>.json` | Bulletin d'estimation du risque d'avalanche, repris sans interprétation | Météo-France | Chaque jour, de novembre à mai |
| `neige/<massif>.json` et son image | Neige au sol vue par Sentinel-2, 20 m, dernier passage montrant au moins 30 % du massif | Copernicus Land Monitoring Service | Tous les quelques jours, selon les nuages |
| `gouache/<massif>/<saison>/{z}/{x}/{y}.webp` | Peinture calculée du massif, tuiles de 512 px, zooms 13 à 15, et 16 autour du sommet | IGN (LiDAR HD, BD Forêt, Plan IGN) et Copernicus pour la neige de l'hiver en Ossau ; Mapterhorn hors de France | À la demande |
| `app/` | Renvoi de l'ancienne adresse vers [topo.flamfest.org](https://topo.flamfest.org) | | Plus mis à jour |

Ces fichiers ne remplacent pas le [bulletin officiel](https://meteofrance.com/meteo-montagne). Chacun porte sa date de validité : au-delà, il ne faut plus s'y fier.

## Fonctionnement

- `massifs.json` : numéro du bulletin et zone de chaque massif. En ajouter un, c'est ajouter une ligne.
- `bulletin.py` lit l'API « Données Publiques BRA » et écrit dans `site/`, publié sur GitHub Pages.
- `neige.py` cherche les passages dans le catalogue de Copernicus et télécharge les images.
- Les clés sont rangées dans les secrets `METEOFRANCE_API_KEY`, `CDSE_S3_KEY` et `CDSE_S3_SECRET` du dépôt, jamais dans un fichier.
- `python3 -m unittest test_bulletin test_neige` vérifie la lecture, dont deux vrais bulletins gardés dans `essais/`.

## Stockage R2

Les données trop lourdes pour GitHub Pages vont dans le stockage Cloudflare R2 `topo-donnees`, lu par `https://topo-donnees.flamfest.org`. Tout doit rester dans la part gratuite :

- `depot.py` est la seule façon d'écrire. Il refuse de dépasser 9 Go (10 gratuits) et 800 000 écritures par mois (1 million gratuit), et n'envoie que ce qui change. Rien ne s'ajoute à la main dans le stockage.
- `lecture/` est la seule façon de lire. Le stockage reste privé, et l'offre gratuite de Workers s'arrête d'elle-même à 100 000 requêtes par jour, soit 3,1 millions de lectures par mois au plus (10 millions gratuites).
- `essai_depot.py` vérifie les deux pour de vrai, à chaque changement.

## Massifs, secteurs et peinture

- `fiches.py` écrit `fiches.json` : les 34 massifs et les 153 secteurs d'environ 18 km, tirés des contours officiels de Météo-France (15/02/2024, Licence Ouverte 2.0) et du relief de Mapterhorn. Rien n'est rempli à la main, sauf les accents des noms.
- `peinture/gouache.py` peint un secteur. Le résultat ne dépend pas du carré peint : deux voisins se touchent sans couture, ce que `peinture/raccord.py` mesure.
- `peinture/publier.py` ajoute les vues de loin et le sommaire (version et poids de chaque secteur), puis dépose le tout.
- L'automatisme « Peinture » les enchaîne, à la demande.
