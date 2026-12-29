# Couverture OpenStreetMap et rafraîchissement des POI

Ce document précise les limites de la couverture des quartiers dans le snapshot
OpenStreetMap local et la procédure contrôlée de mise à jour des points
d'intérêt (`data/osm_poi.csv`).

---

## 1. Couverture des quartiers dans le snapshot OSM

- **Fichier source :** `data/dakar_geography_osm.json` (snapshot OSM daté du
  `2026-12-26T13:03:23Z`, licence ODbL).
- **Couverture administrative :** **5 départements** et **53 communes**
  (`boundary=administrative`, `admin_level=8`), découpés sur le masque terrestre
  `data/masque_terre_dakar.geojson`.
- **Couverture des quartiers (`place=neighbourhood`) :**
  - **132 quartiers nommés** rattachés à **25 communes** ;
  - **3 objets sans nom** exclus (`quartiers_sans_nom`) ;
  - **28 communes** ne comportent aucun quartier `place=neighbourhood` nommé
    dans le snapshot.

### Impact dans l'application

- **En mode réel (`data/incidents_reels.csv`) :** les incidents sont rattachés
  à une **commune** et placés à son point de référence (`label_point`) ; la
  colonne `quartier` reste `Non renseigné`. L'absence de quartier nommé n'affecte
  donc pas l'affichage des incidents réels.
- **En mode démonstration (`data/incidents.csv`) :** un incident fictif reçoit le
  polygone de quartier qui le couvre ou, à défaut, le quartier nommé le plus
  proche de la même commune. Dans les 28 communes ci-dessous, il reste
  automatiquement à `Non renseigné`.

### Liste des 28 communes sans quartier nommé dans le snapshot

#### Département de Dakar (3 sur 19)
- Commune de Gorée
- Commune de Parcelles Assainies
- Commune de Sicap-Liberté

#### Département de Guédiawaye (1 sur 5)
- Commune de Medina Gounass

#### Département de Keur Massar (6 sur 6)
- Commune de Jaxaay - Parcelles
- Commune de Keur Massar Nord
- Commune de Keur Massar Sud
- Commune de Malika
- Commune de Yeumbeul Nord
- Commune de Yeumbeul Sud

#### Département de Pikine (10 sur 16)
- Commune de Dalifort
- Commune de Diamaguène-Sicap Mbao
- Commune de Djidah Thiaroye Kaw
- Commune de Guinaw Rail Nord
- Commune de Guinaw Rail Sud
- Commune de Pikine Est
- Commune de Pikine Nord
- Commune de Thiaroye-Gare
- Commune de Thiaroye-sur-Mer
- Commune de Tivaouane Diacksao

#### Département de Rufisque (8 sur 12, dont la communauté rurale de Yenne)
- Communauté rurale de Yenne
- Commune de Bambylor
- Commune de Diamniadio
- Commune de Rufisque Est
- Commune de Rufisque Nord
- Commune de Rufisque Ouest
- Commune de Sendou
- Commune de Sébikhotane

---

## 2. Procédure contrôlée de rafraîchissement des points d'intérêt (`data/osm_poi.csv`)

Le fichier `data/osm_poi.csv` alimente le calcul de proximité (`main.py`,
rayon de 300 m autour des écoles et marchés). Pour éviter des commits inutiles
où seuls les horodatages `date` et `collected_at_utc` changent, toute mise à
jour doit suivre les étapes ci-dessous :

1. **Collecter d'abord dans un fichier temporaire** (sans écraser directement
   `data/osm_poi.csv`) :
   ```bash
   .venv/bin/python src/ingest_osm.py --scope dakar --out output/osm_poi_nouveau.csv --timeout 60
   ```
   *(En test hors ligne, utiliser `--fixture-json tests/fixtures/osm_overpass.json`.)*

2. **Vérifier le contenu utile avant remplacement** :
   - contrôler le nombre de lignes et les catégories présentes (`ecole`, `hopital`,
     `pharmacie`, `marche`) ;
   - comparer `data/osm_poi.csv` et `output/osm_poi_nouveau.csv` **hors colonnes
     d'horodatage** (`date`, `collected_at_utc`) :
     ```bash
     .venv/bin/python -c "
     import csv
     def sans_horodatage(path):
         with open(path, newline='', encoding='utf-8') as f:
             return [{k: v for k, v in r.items() if k not in {'date', 'collected_at_utc'}}
                     for r in csv.DictReader(f)]
     ancien = sans_horodatage('data/osm_poi.csv')
     nouveau = sans_horodatage('output/osm_poi_nouveau.csv')
     print('Ancien:', len(ancien), '| Nouveau:', len(nouveau), '| Diff utile:', ancien != nouveau)
     "
     ```
   - si `Diff utile` est `False`, supprimer `output/osm_poi_nouveau.csv` et **ne
     pas modifier** `data/osm_poi.csv`.

3. **Appliquer et valider uniquement si des POI ont réellement évolué** :
   ```bash
   mv output/osm_poi_nouveau.csv data/osm_poi.csv
   .venv/bin/python -m pytest tests -q
   .venv/bin/python main.py data/incidents.csv --sortie output
   ```
   Vérifier ensuite `git diff --stat` et conserver l'attribution OpenStreetMap
   (`ODbL`).
