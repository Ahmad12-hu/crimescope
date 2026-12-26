# CrimeScope

Outil Python d'analyse et de cartographie d'incidents à Dakar.

> **Avertissement : tous les incidents sont fictifs**, générés par un script.
> Ils ne viennent pas de la police et ne décrivent pas la réalité.
> C'est un projet personnel d'apprentissage.

## Fonctions

- Génération, nettoyage et analyse des incidents fictifs
- Graphiques, carte et rapport HTML
- Carte web des écoles, hôpitaux, pharmacies et marchés (OpenStreetMap)

Le générateur place les incidents fictifs dans les limites locales d'OpenStreetMap
des cinq départements de Dakar. Le snapshot livré dans `data/` comprend 53
relations nommées `admin_level=8` et 132 noms de quartiers; ces objets extraits
d'OSM ne certifient pas l'exhaustivité de la liste administrative officielle.
La carte utilise les tuiles OpenStreetMap sans clé API, avec fond clair par
défaut, un contour rouge pointillé autour de la région, les limites communales,
un remplissage désactivable, les points d'incidents et un mode plein écran. La
recherche locale zoome sur les communes et les quartiers présents dans le
snapshot; elle indique lorsqu'aucun résultat n'est trouvé. Les trois objets de
quartier sans nom sont exclus. OSM représente souvent les quartiers par un point
ou un tracé plutôt que par une surface : un incident fictif n'est rattaché à un
quartier que si une limite polygonale nommée le couvre, sinon le quartier reste
« Non renseigné ».
Les limites et toponymes sont crédités à © OpenStreetMap contributors, ODbL.

## Tableau de bord Streamlit

```bash
streamlit run app.py
```

Le bouton « Télécharger le rapport PDF » exporte les indicateurs, répartitions
et la projection de démonstration selon les filtres actifs, avec une section
distincte pour les statistiques nationales UNODC.

L’onglet « UNODC (Sénégal) » présente un instantané de statistiques nationales
agrégées publié par l’[UNODC](https://data.unodc.org/datareport/violent-offences).
Ces données (2015–2016) sont séparées des incidents fictifs : elles ne décrivent
pas les quartiers de Dakar et ne servent pas à la projection locale.

## Veille presse quotidienne

La rubrique « Veille presse — Sénégal » consulte les flux RSS publics de
l’[APS](https://aps.sn/feed/), de
[Dakaractu](https://www.dakaractu.com/xml/syndication.rss) et de
[PressAfrik](https://www.pressafrik.com/xml/syndication.rss). Elle affiche les
titres correspondant aux mots-clés d’incidents et de lieux sénégalais, avec
leur média, leur date et un lien vers la publication d’origine. Les titres
identiques sont regroupés et aucun texte intégral d’article n’est copié.

Cette veille est partielle et automatisée : un article de presse n’est pas une
confirmation officielle, les mots-clés peuvent manquer ou mal classer des
articles, et l’absence de résultat ne signifie pas l’absence d’incidents. Ces
publications ne sont pas ajoutées à la carte, aux projections ou au rapport PDF.
La vérification s’actualise chaque jour tant que la page reste ouverte et
connectée ; si l’application est arrêtée ou qu’aucune session n’est ouverte,
aucune collecte n’a lieu. Une collecte en arrière-plan
nécessiterait un serveur et un ordonnanceur configurés séparément.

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
