# CrimeScope

<p align="center">
  <img src="assets/logo_crimescope.png" alt="Logo CrimeScope Dakar" width="720">
</p>

CrimeScope est un projet personnel de démonstration et d'apprentissage autour
de la sécurité à Dakar. Il réunit une page d'accueil, un tableau de bord
interactif, une carte, des graphiques, une veille de titres de presse, un
rapport PDF, ainsi que des scripts de traitement local.

**Application en ligne :** <https://ahmad12-hu-crimescope-app-25gxdv.streamlit.app/>

**Feuille de route :** [ROADMAP.md](ROADMAP.md)

> **À lire avant tout**
>
> - **Le mode réel est affiché par défaut.** Le fichier
>   `data/incidents_reels.csv` rassemble des incidents réels publics,
>   sourcés et validés (aucun incident n'est inventé). Chaque ligne ajoutée
>   doit être sourcée et validée.
> - **Les données de démonstration sont fictives.** Elles sont générées par un
>   script, restent dans un mode séparé et ne sont jamais mélangées aux
>   incidents réels.
> - **La veille presse n'est pas vérifiée.** Les titres sont collectés
>   automatiquement par mots-clés et les lieux détectés sont indicatifs.
> - **CrimeScope est un projet personnel et non officiel.** Ce n'est pas un
>   outil de la police, de l'État ou d'une institution officielle, et ce n'est
>   pas un outil de prédiction policière.

## À quoi sert le projet ?

CrimeScope montre comment présenter des données locales de façon lisible et
prudente, en séparant quatre niveaux :

1. **des incidents réels sourcés** dans `data/incidents_reels.csv`, affichés
   par défaut en mode réel ;
2. **une démonstration fictive séparée**, activable dans l'interface pour
   illustrer la carte et les graphiques sans les confondre avec la réalité ;
3. **une veille presse non vérifiée**, qui affiche uniquement des titres et des
   liens vers les articles d'origine ;
4. **des statistiques officielles**, UNODC pour le Sénégal et ANSD pour la
   région de Dakar.

Le projet sert de vitrine technique et pédagogique : exploration de données,
cartographie OpenStreetMap, visualisation, export PDF et exercice de
transparence sur les sources et les limites.

## Fonctionnalités actuelles

### Page d'accueil

- Présentation du projet et des quatre niveaux de données.
- Cartes des sept catégories suivies : vol, agression, cambriolage, accident,
  vandalisme, trafic et incendie.
- Couverture géographique issue d'OpenStreetMap : 5 départements,
  53 communes et 132 quartiers nommés.
- Aperçu schématique de carte adapté au mode actif : mentions « données
  réelles » ou « données fictives ».
- Mise en page adaptée au mobile.

### Tableau de bord

- **Mode réel par défaut** : seuls les incidents validés de
  `data/incidents_reels.csv` alimentent la carte, les indicateurs, les
  graphiques et le PDF. Un message clair s'affiche quand le fichier est vide
  et un avertissement « Peu de données » apparaît sous 10 incidents filtrés.
- **Mode « Démonstration fictive » séparé** : les 500 incidents fictifs de
  `data/incidents.csv` ne sont chargés que lorsque ce mode est choisi
  explicitement. Aucun mélange avec le réel.
- En mode réel, filtres à choix multiple : département, commune, type
  d'incident, mois, statut et source. En démonstration : département, commune,
  quartier, type d'incident, mois et heure.
- Bouton de réinitialisation et résumé des filtres actifs.
- Indicateurs filtrés en réel : nombre d'incidents, type principal, commune
  principale et statut principal. En démonstration : nombre d'incidents, type
  principal, zone principale et pic horaire.
- En mode réel, indicateur de couverture des communes (18 sur 53 actuellement),
  avec la liste des communes sans incident documenté et le nombre d'incidents
  sans commune renseignée ; calcul effectué sur l'ensemble des incidents
  validés, indépendamment des filtres.
- Carte interactive Leaflet avec fond clair ou sombre, affichage des points
  d'incidents et remplissage des communes activables.
- Contours des départements et communes, noms de quartiers et points
  d'incidents affichés selon le niveau de zoom.
- Recherche locale d'une commune ou d'un quartier, légende et mode plein écran.
- Graphiques interactifs ECharts. En réel : communes et mois les plus
  représentés, types, communes, statuts et sources. En démonstration :
  communes, créneaux horaires, types, quartiers et 24 heures de la journée.
- Clic sur une barre ou un point horaire pour filtrer la carte et les autres
  graphiques ; un second clic retire le filtre.
- En mode réel, liste filtrable des incidents sourcés avec date, type, commune,
  statut, source et lien HTTPS ; aucun nom de personne ni texte d'article.
- Onglet « Prévision (démo) » présent uniquement en démonstration :
  extrapolation statistique simple des fréquences observées par créneau de
  4 heures. Aucune prévision n'est calculée sur les incidents réels.
- Onglet « Stats officielles » : graphique et tableau des statistiques
  nationales UNODC pour 2015 et 2016, puis tableau des interventions des
  sapeurs-pompiers (BNSP) dans la région de Dakar en 2023 et 2024 publiées par
  l'ANSD (édition 2024, décembre 2025), avec date de publication et limites.
- Bouton « Télécharger le rapport PDF » : en réel, export des filtres,
  indicateurs, répartitions, statuts et sources citées sans projection ; en
  démonstration, projection illustrative et statistiques officielles UNODC et
  ANSD.

### Incidents réels sourcés

Le fichier `data/incidents_reels.csv` respecte l'en-tête suivant :

```csv
date_evenement,date_publication,type,commune,statut,source,lien
```

Aucune ligne d'incident n'est créée automatiquement, notamment depuis la veille
presse. Chaque ligne doit être ajoutée manuellement à partir d'une source
publique vérifiable et respecter le schéma strict :

- `date_evenement` et `date_publication` au format `AAAA-MM-JJ` (non futures,
  avec `date_evenement <= date_publication`) ;
- `type` parmi `vol`, `agression`, `cambriolage`, `accident`, `vandalisme`,
  `trafic`, `incendie` ;
- `commune` parmi les 53 communes OSM, ou exactement `Non renseigné` ;
- `statut` parmi `rapporté, non confirmé` et `annoncé officiellement` ;
- `source` non vide et `lien` commençant par `https://` sans identifiants ;
- aucune colonne supplémentaire, aucun nom de personne et aucun texte
  d'article.

Les lignes invalides, les colonnes manquantes ou en trop et les doublons sont
rejetés avec leur numéro de ligne. Un doublon est détecté après normalisation
des espaces, de la casse et des accents sur la date de l'événement, le type, la
commune, la source et le lien. Le fichier de travail peut être remplacé pour un
test avec la variable d'environnement `CRIMESCOPE_INCIDENTS_REELS`.

### Veille presse — Sénégal

- Consultation des flux RSS publics de l'[APS](https://aps.sn/feed/), de
  [Dakaractu](https://www.dakaractu.com/xml/syndication.rss), de
  [PressAfrik](https://www.pressafrik.com/xml/syndication.rss), du
  [Soleil](https://lesoleil.sn/feed/), de
  [SeneNews](https://www.senenews.com/feed), de
  [Leral](https://www.leral.net/xml/syndication.rss), du
  [Quotidien](https://lequotidien.sn/feed/) et de
  [Xalima](https://xalimasn.com/feed/).
- Conservation des titres pertinents selon des mots-clés d'incidents et de lieux
  sénégalais, avec le média, la date, le lien d'origine et les lieux détectés.
- Regroupement des titres identiques entre plusieurs flux.
- Aucun texte intégral d'article n'est stocké ni affiché.
- Les lieux détectés sont marqués « non vérifié » et ne sont pas placés sur la
  carte.
- Actualisation quotidienne tant que la page reste ouverte, avec un bouton
  « Actualiser maintenant ».
- Les métadonnées de la veille sont enregistrées dans une base SQLite locale
  `data/crimescope.db`, sans le corps des articles.
- Le workflow GitHub Actions planifié exécute aussi la veille chaque jour,
  publie la base SQLite en artefact téléchargeable (`veille-presse-sqlite`) et
  met à jour le fichier versionné `data/veille_presse.json`, contenant
  uniquement les titres, liens, sources, dates et lieux détectés.
- L'application déployée lit cet instantané JSON en secours si tous les flux en
  direct sont indisponibles, sans jamais le mélanger avec les incidents réels.

### ScopIA — données internationales

Dans l'onglet ScopIA et dans l'assistant flottant, les questions sur un pays
étranger, une région ou le monde entier sont traitées séparément des incidents
de Dakar :

- **UCDP GED 26.1** (Université d'Uppsala) : événements de violence organisée
  (conflits armés étatiques, violences non étatiques et violences unilatérales)
  agrégés par pays, année et type. Un extrait local léger est généré depuis le
  fichier public UCDP avec `python src/ingest_ucdp.py` :
  `data/ucdp_pays.csv` pour les agrégats et `data/ucdp_evenements_recents.csv`
  pour les événements géolocalisés de la dernière année disponible.
- **GDELT DOC 2.0** et **flux RSS internationaux** (RFI, France 24, BBC World,
  ONU Info, Al Jazeera, Le Monde International) : titres et liens de presse
  récents, marqués « presse internationale non vérifiée », sans stockage du
  texte des articles. GDELT peut être momentanément indisponible en cas de
  limite de débit ; les flux RSS prennent alors le relais.
- ScopIA calcule les réponses factuelles en Python, cite ses sources et précise
  que les données UCDP couvrent la violence organisée, pas l'ensemble des
  crimes ordinaires. Les résultats internationaux ne sont jamais mélangés aux
  incidents de Dakar ni au mode fictif.

Exemples de questions : « Combien d'incidents au Mali ? », « Violences en
Afrique ? », « Que dit la presse au Soudan ? », « Crimes dans le monde ».

### Traitement local et rapports

- Nettoyage et analyse des incidents fictifs avec `main.py`.
- Génération de trois graphiques PNG, d'un rapport HTML autonome et d'une carte
  interactive Leaflet.
- Calcul de proximité : nombre d'incidents fictifs à moins de 300 m d'une école
  et d'un marché, à partir de `data/osm_poi.csv` lorsqu'il est présent.
- Générateur reproductible de données fictives avec graine, nombre de lignes et
  date de référence.
- Carte locale des points d'intérêt OpenStreetMap : écoles, hôpitaux,
  pharmacies et marchés, collectés via Overpass pour Dakar ou le Sénégal.

## Installation et lancement sur Ubuntu

Prérequis : Python 3, `venv`, `pip` et une connexion Internet pour les tuiles
OpenStreetMap, les flux RSS et les appels Overpass.

```bash
sudo apt update
sudo apt install -y git python3 python3-venv
git clone https://github.com/Ahmad12-hu/crimescope.git
cd crimescope
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Lancer l'application Streamlit :

```bash
streamlit run app.py
```

Le terminal affiche l'adresse locale, généralement <http://localhost:8501>.
L'application en ligne est disponible à l'adresse
<https://ahmad12-hu-crimescope-app-25gxdv.streamlit.app/>.

## Commandes utiles

### Lancer les tests

```bash
.venv/bin/python -m pytest tests
```

Si l'environnement virtuel est déjà activé :

```bash
python -m pytest tests
```

### Traiter les incidents fictifs en local

```bash
python main.py data/incidents.csv --sortie output
```

Résultats générés : `output/rapport.html`, `output/carte.html`,
`output/par_type.png`, `output/par_quartier.png` et `output/par_heure.png`.
La carte interactive du rapport nécessite Internet pour charger les tuiles
OpenStreetMap.

### Régénérer les données fictives

```bash
python data/generate_data.py --rows 500 --seed 42 --t0 2026-01-01T00:00:00Z --out output/incidents_test.csv
```

Le script crée automatiquement le dossier de sortie s'il n'existe pas. Il
accepte aussi `--bruit` pour ajouter volontairement des lignes invalides
destinées aux tests de nettoyage, et `--out` pour choisir le fichier de sortie.

### Carte locale des points d'intérêt OpenStreetMap

```bash
python src/web_app.py --out data/osm_poi.csv --port 8765
```

Ouvrir ensuite <http://127.0.0.1:8765>, choisir la zone « Dakar » ou
« Sénégal », puis charger les points. Le serveur écoute uniquement en local et
la collecte nécessite Internet pour interroger Overpass. La collecte peut aussi
être lancée directement en ligne de commande :

```bash
python src/ingest_osm.py --scope dakar
```

Pour éviter les mises à jour qui ne modifient que les horodatages de collecte,
suivre la procédure contrôlée décrite dans
[docs/couverture_osm.md](docs/couverture_osm.md).

## Sources et licences

### OpenStreetMap

- **Utilisation :** limites administratives, noms de quartiers, masque de la
  côte, points d'intérêt et fonds de carte.
- **Source :** <https://www.openstreetmap.org/copyright>
- **Licence :** Open Database License (ODbL).
- **Mention :** © les contributeurs OpenStreetMap.

Les fichiers locaux concernés sont notamment `data/dakar_geography_osm.json`,
`data/coastline_dakar.json`, `data/masque_terre_dakar.geojson` et
`data/osm_poi.csv`. Les cartes utilisent Leaflet 1.9.4 et des tuiles
OpenStreetMap sans clé API.

### UNODC

- **Utilisation :** statistiques nationales agrégées pour le Sénégal, années
  2015 et 2016, issues de l'enquête sur les tendances de la criminalité (CTS).
- **Source :** <https://data.unodc.org/datareport/violent-offences>
- **Fichier local :** `data/unodc_senegal_violent_offences.csv`.
- **Fraîcheur :** l'API publique UNODC interrogée pour le Sénégal ne remonte
  pas d'observation CTS postérieure à 2016 ; il n'y a donc pas de série
  nationale plus récente à ajouter côté UNODC.
- **Licence :** le dépôt ne contient pas de licence spécifique pour ces
  données ; se référer aux conditions d'utilisation publiées par l'UNODC sur
  son portail.

### ANSD — Région de Dakar

- **Utilisation :** interventions des sapeurs-pompiers (BNSP) dans la région de
  Dakar en 2023 et 2024 selon leur nature, issues du *Situation Économique et
  Sociale de la région de Dakar*, édition 2024, publiée en décembre 2025
  (tableau IX-1, page 68).
- **Source :** <https://www.ansd.sn/sites/default/files/2026-01/SES%20DAKAR%202024_VERSION%20FINALE.pdf>
- **Fichier local :** `data/ansd_dakar_bnsp_2023_2024.csv`.
- **Limites :** ce sont des sorties de secours à l'échelle régionale, pas des
  incidents CrimeScope ni l'ensemble des crimes. Les niveaux total, grands
  postes et sous-catégories se recoupent : ne pas les additionner entre eux.
  Les détails de la recherche et les séries écartées sont dans
  [docs/sources_officielles.md](docs/sources_officielles.md).

### Flux RSS de presse

- **Sources :** APS, Dakaractu, PressAfrik, Le Soleil, SeneNews, Leral,
  Le Quotidien et Xalima.
- **Contenus :** titres, liens, dates et sources uniquement.
- **Droits :** les contenus restent ceux de leurs médias respectifs ; CrimeScope
  ne stocke pas le texte des articles et renvoie vers la page d'origine. Les
  conditions de réutilisation sont celles de chaque média.

### UCDP, GDELT et presse internationale

- **UCDP GED 26.1 :** <https://ucdp.uu.se/downloads/> — événements de violence
  organisée, données géolocalisées et agrégats par pays. Extrait local :
  `data/ucdp_pays.csv` et `data/ucdp_evenements_recents.csv`. Attribution :
  Uppsala Conflict Data Program (UCDP), Université d'Uppsala.
- **GDELT DOC 2.0 :** <https://www.gdeltproject.org/> — titres et liens
  d'actualité récents, sans texte intégral. Les résultats sont indicatifs et
  non vérifiés.
- **Flux RSS internationaux :** RFI, France 24, BBC World, ONU Info,
  Al Jazeera et Le Monde International — titres, liens et dates uniquement,
  sans stockage du corps des articles ; les contenus restent ceux de leurs
  médias respectifs.

### Incidents réels sourcés

- **Fichier :** `data/incidents_reels.csv`, contenant des incidents réels
  sourcés et validés.
- **Contenu autorisé :** date de l'événement, date de publication, type,
  commune, statut de confirmation, nom de la source et lien HTTPS. Aucun nom de
  personne, aucun texte d'article et aucune donnée interne de police.
- **Responsabilité :** les lignes ajoutées restent sous la responsabilité de
  la personne qui les renseigne ; chaque affirmation doit être vérifiable via
  le lien source cité.

### Données fictives

Les incidents de démonstration, les graphiques de démonstration, la projection
et le rapport PDF en mode fictif reposent sur des données générées par
`data/generate_data.py`. Ce sont des données de démonstration, pas des
statistiques réelles, et elles ne sont jamais mélangées au mode réel.

## Limites

- **Incidents réels :** le fichier livré contient actuellement 27 incidents
  réels sourcés, issus d’APS, de la Gendarmerie nationale et de médias
  sénégalais, dont 5 sans commune renseignée. Ils couvrent 18 communes
  distinctes et les sept catégories suivies. Les raisons précises du maintien
  de ces 5 lignes en « Non renseigné » sont documentées dans
  [docs/incidents_sans_commune.md](docs/incidents_sans_commune.md). Les données
  ne sont pas exhaustives et les statuts « rapporté, non confirmé » ne valent
  pas confirmation officielle. Aucune prévision n'est calculée sur le réel et
  les échantillons de moins de 10 incidents ne permettent pas d'interpréter de
  tendance.
- **Incidents fictifs :** les 500 incidents de démonstration sont générés
  aléatoirement et ne représentent aucun fait réel. Les analyses et le rapport
  PDF de démonstration ne doivent pas être utilisés comme un diagnostic de
  sécurité. Le quartier d’un incident fictif est indicatif : polygone OSM
  couvrant s’il existe, sinon quartier nommé le plus proche de la même commune.
  28 communes OSM ne comportent aucun quartier nommé dans le snapshot.
- **Veille presse non vérifiée :** la collecte est partielle, automatique et
  dépendante de mots-clés. Elle peut manquer des articles, mal classer des
  sujets ou confondre des lieux. Un résultat vide ne signifie pas qu'aucun
  incident n'a eu lieu. Les titres ne sont pas ajoutés à la carte, aux
  projections ou au rapport PDF.
- **Actualisation de la presse :** dans l'application, la veille se met à jour
  lorsqu'une page est ouverte et connectée. Le workflow GitHub Actions planifié
  collecte quotidiennement la veille, publie la base en artefact et met à jour
  l'instantané JSON versionné `data/veille_presse.json`. L'application déployée
  utilise cet instantané en secours lorsque tous les flux en direct sont
  indisponibles ; il peut donc être moins récent que la dernière collecte et
  reste composé de titres non vérifiés.
- **UNODC :** les statistiques sont nationales, agrégées et limitées à 2015 et
  2016 dans ce dépôt. Elles ne décrivent pas Dakar uniquement et certaines
  catégories se recoupent : il ne faut pas les additionner.
- **ANSD :** les chiffres sur les interventions des sapeurs-pompiers portent
  sur la région de Dakar en 2023 et 2024. Ce sont des sorties de secours, pas
  des incidents CrimeScope ni tous les crimes. Les niveaux total, grands postes
  et sous-catégories se recoupent : ne pas les additionner entre eux. Voir
  [docs/sources_officielles.md](docs/sources_officielles.md).
- **Données internationales :** l'extrait UCDP porte sur la violence organisée
  recensée par l'Université d'Uppsala (conflits, violences non étatiques et
  unilatérales) avec un décalage de publication ; il ne couvre pas tous les
  crimes et délits ordinaires et ne remplace pas les statistiques nationales
  officielles. La presse internationale (GDELT et flux RSS) est non vérifiée,
  partielle et dépendante des mots-clés ; un titre n'est pas un incident
  confirmé. En cas de panne réseau de GDELT ou d'un flux, ScopIA l'indique
  explicitement.
- **OpenStreetMap :** le snapshot local n'est pas une source administrative
  officielle exhaustive. Trois objets de quartier sans nom sont omis et
  **28 communes** ne comportent aucun quartier nommé (liste détaillée dans
  [docs/couverture_osm.md](docs/couverture_osm.md)). OSM
  représente souvent un quartier par un point ou un tracé plutôt qu'une
  surface : un incident fictif reçoit d'abord le polygone nommé qui le couvre,
  sinon le quartier nommé le plus proche de la même commune, à titre indicatif.
  Il reste « Non renseigné » si la commune ne comporte aucun quartier nommé.
  Les points d'intérêt et les tuiles dépendent d'Internet et peuvent être
  incomplets ou anciens.
- **Projection :** la prévision par créneau est une extrapolation statistique
  illustrative sur des données fictives. Ce n'est ni une IA entraînée ni une
  prévision fiable d'incidents réels.
- **Projet non officiel :** CrimeScope est un projet personnel de démonstration
  et d'apprentissage. Il n'émane ni de la police ni d'une institution
  officielle.

## Aperçu

![Carte des incidents fictifs](docs/carte-incidents.png)

Carte des incidents fictifs, © contributeurs OpenStreetMap (ODbL).

![Carte des lieux publics de Dakar](docs/carte.png)

Lieux publics de Dakar, © contributeurs OpenStreetMap (ODbL).
