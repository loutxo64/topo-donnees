# topo-donnees

Données ouvertes préparées chaque jour pour Topo, une application personnelle de randonnée.

| Dossier publié | Contenu | Source | Rythme |
| --- | --- | --- | --- |
| `avalanche/<massif>.json` | Bulletin d'estimation du risque d'avalanche, repris sans interprétation | Météo-France | Chaque jour, de novembre à mai |
| `gouache/<massif>/<saison>/{z}/{x}/{y}.webp` | Peinture calculée du massif, tuiles de 512 px, zooms 13 à 15 | IGN (LiDAR HD, BD Forêt, Plan IGN) et Copernicus pour la neige de l'hiver en Ossau ; Mapterhorn hors de France | À la demande |

Ces fichiers ne remplacent pas le [bulletin officiel](https://meteofrance.com/meteo-montagne). Chacun porte sa date de validité : au-delà, il ne faut plus s'y fier.

## Fonctionnement

- `massifs.json` : nom du massif et numéro du bulletin. Ajouter un massif, c'est ajouter une ligne.
- `bulletin.py` lit l'API « Données Publiques BRA » et écrit dans `site/`, publié sur GitHub Pages.
- La clé est rangée dans le secret `METEOFRANCE_API_KEY` du dépôt, jamais dans un fichier.
- `python3 test_bulletin.py` vérifie la lecture sur deux vrais bulletins, gardés dans `essais/`.
