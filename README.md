# CrimeScope

Outil Python d'analyse et de cartographie d'incidents à Dakar.

> **Avertissement : tous les incidents sont fictifs**, générés par un script.
> Ils ne viennent pas de la police et ne décrivent pas la réalité.
> C'est un projet personnel d'apprentissage.

## Fonctions

- Génération, nettoyage et analyse des incidents fictifs
- Graphiques, carte et rapport HTML
- Carte web des écoles, hôpitaux, pharmacies et marchés (OpenStreetMap)

## Installation

```bash
git clone https://github.com/Ahmad12-hu/crimescope.git
cd crimescope
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Analyse des incidents

```bash
python main.py data/incidents.csv --sortie output
```

Résultats : `output/rapport.html` et `output/carte.html`.

Pour régénérer les données :

```bash
python data/generate_data.py --rows 500 --seed 42 --t0 2026-01-01T00:00:00Z
```

## Carte des lieux publics

Une connexion internet est nécessaire.

```bash
python src/web_app.py --out data/osm_poi.csv --port 8765
```

Ouvrir http://127.0.0.1:8765, choisir une zone, puis « Charger les points ».

## Tests

```bash
python -m pytest
```

## Source des données

Lieux : © les contributeurs d'[OpenStreetMap](https://www.openstreetmap.org/copyright),
licence ODbL.
## Proximité

Le rapport compte les incidents fictifs à moins de 300 m d'une école et d'un marché, à partir de `data/osm_poi.csv`.

## Aperçu

![Carte des lieux publics de Dakar](docs/carte.png)

Lieux publics de Dakar, © contributeurs OpenStreetMap (ODbL).

## Aperçu

![Carte des lieux publics de Dakar](docs/carte.png)

Lieux publics de Dakar, © contributeurs OpenStreetMap (ODbL).

## Aperçu

![Carte des lieux publics de Dakar](docs/carte.png)

Lieux publics de Dakar, © contributeurs OpenStreetMap (ODbL).
