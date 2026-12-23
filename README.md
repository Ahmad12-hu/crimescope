# Pipeline d'analyse des incidents — Dakar

Génération → nettoyage → analyse → graphiques + carte → rapport HTML.

Les données sont **fictives** : elles sont générées par `data/generate_data.py`
et localisées sur la ville de **Dakar, Sénégal**. Les quartiers sont des noms
réels de Dakar, et leurs centres ont été géocodés via OpenStreetMap
(Nominatim) — en revanche les incidents, leurs dates et leurs types sont
purement synthétiques.

## Quartiers modélisés

| Quartier | Centre (lat, lon) | Rayon |
|---|---|---|
| Plateau | 14.6768, -17.4393 | 700 m |
| Medina | 14.6805, -17.4509 | 600 m |
| Grand Yoff | 14.7367, -17.4528 | 1300 m |
| Parcelles Assainies | 14.7594, -17.4385 | 1400 m |
| Ouakam | 14.7247, -17.4851 | 1200 m |
| Yoff | 14.7604, -17.4681 | 1200 m |
| Hann Bel-Air | 14.7156, -17.4356 | 1000 m |
| Pikine | 14.7515, -17.3964 | 1700 m |

Les rayons ont été ajustés pour que les disques restent sur la terre ferme
(les quartiers côtiers — Ouakam, Yoff, Hann Bel-Air — ne débordent pas dans
l'océan).

## Lancer

### Installation

Depuis la racine du projet :

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Sur Debian/Ubuntu, si `python3 -m venv` indique que le module `venv` manque :

```bash
sudo apt install python3-venv
```

### Exécution

```bash
# 1. Générer les données (500 incidents)
python data/generate_data.py --rows 500 --seed 42 --t0 2026-01-01T00:00:00Z

# 2. Exécuter le pipeline complet
python main.py data/incidents.csv --sortie output

# Rapport : output/rapport.html
# Carte : output/carte.html
```

### Tests

```bash
python -m pytest tests/ -v
```

Le rapport est écrit dans `output/rapport.html` (autonome, images en base64)
et la carte dans `output/carte.html` (Leaflet + OSM, clusters).
Pour reproduire exactement les données, utiliser ensemble `--seed` et `--t0`.
Sans `--t0`, les dates sont calculées depuis l'heure courante.

## Options

| Commande | Effet |
|---|---|
| `--rows N` | nombre d'incidents générés (entier strictement positif) |
| `--seed N` | graine aléatoire → tirages reproductibles (ajouter `--t0` pour les dates) |
| `--t0 ISO_UTC` | borne temporelle fixe, par exemple `2026-01-01T00:00:00Z` |
| `--bruit` | injecte ~4 % de lignes invalides (dates, champs vides, doublons) pour tester le nettoyage |
| `--out PATH` | fichier de sortie du générateur |
| `main.py --sortie DIR` | dossier de sortie des graphiques/rapport/carte |
| `main.py --tz TZ` | fuseau horaire pour l'heure de pointe (défaut `Africa/Dakar`) |

## Architecture

```
data/generate_data.py   Module 1 — génération
src/cleaning.py         Module 2 — chargement + nettoyage
src/analysis.py         Module 3 — statistiques
src/visualization.py    Module 4 — graphiques PNG + carte Leaflet
src/report.py           Module 5 — rapport HTML
main.py                 orchestration (CLI)
tests/test_pipeline.py  16 tests
```

## Corrections appliquées au pseudocode initial

| Problème | Correction |
|---|---|
| Générateur sans bornes géographiques (points hors quartier) | Chaque quartier a un centre + un rayon ; tirage uniforme dans le disque (`r = rayon·√u`), rejet hors rayon. **0 incident hors quartier** (vérifié par test). |
| Quartier inconnu dans le CSV | Le nettoyage rejette tout quartier absent de `QUARTIERS` et le compte dans `quartier_inconnu`. |
| Doublons supprimés avant la validation de la date | Ordre inversé : **valider d'abord, dédupliquer ensuite**, sur la clé métier `(date, type, quartier, lat, lon)` — pas sur `id`. |
| « Heure la plus chargée » ambiguë | Heure **locale** explicitement (`Africa/Dakar`), conversion UTC → local via `tz_convert`, format `HH:00`. |
| Égalités non déterministes | Tri total : compte décroissant puis libellé croissant → résultat reproductible. |
| 500 marqueurs bruts sur la carte | **Clusters Leaflet** + couleur par type + cercles de zone + légende. |
| Types et coordonnées non validés | Contrôle `type ∈ TYPES_AUTORISES` et bornes `-90..90 / -180..180`. |
| `main.py` plante si fichier absent | Vérification d'existence + message d'erreur clair (code retour 1). |
| « Maintenant » réévalué à chaque ligne | `t0` figé une fois par exécution + `--seed` → données reproductibles. |
| Coordonnées de zones codées en dur dans la visualisation | Importées depuis le générateur (source unique de vérité). |

## Complexité

Tout le pipeline est **O(n)** (n = nombre d'incidents), avec un tri **O(k log k)**
sur k catégories (k ≤ 24 ici, négligeable). Aucune dépendance à `n` au-delà du
linéaire : les marqueurs de la carte sont les seuls éléments qui pourraient
devenir coûteux, d'où le clustering.
