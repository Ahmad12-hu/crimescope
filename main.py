"""Programme principal (main.py).

Usage :
    python main.py [fichier_entree] [--sortie dossier] [--tz Africa/Dakar]

Pipeline : nettoyer -> analyser -> visualiser -> rapport.
Exemple : python main.py data/incidents.csv --sortie output
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from cleaning import nettoyer_avec_rapport  # noqa: E402
from analysis import analyser  # noqa: E402
from visualization import visualiser  # noqa: E402
from report import generer_rapport  # noqa: E402
from proximity import compter_proximite  # noqa: E402

DEFAULT_INPUT = ROOT / "data" / "incidents.csv"
DEFAULT_OUTPUT = ROOT / "output"


def _lire_pois(chemin: Path) -> dict[str, list[tuple[float, float]]]:
    """Lit osm_poi.csv et renvoie {'ecole': [(lat,lon), ...], 'marche': [(lat,lon), ...]}.

    Si le fichier est absent, AFFICHE un avertissement et renvoie deux listes vides.
    L'appelant doit vérifier si les listes sont vides avant de calculer la proximité.
    """
    ecoles: list[tuple[float, float]] = []
    marches: list[tuple[float, float]] = []
    if not chemin.exists():
        print("Avertissement : data/osm_poi.csv introuvable, proximité désactivée.", file=sys.stderr)
        return {"ecole": ecoles, "marche": marches}
    with open(chemin, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            try:
                lat = float(row["latitude"])
                lon = float(row["longitude"])
                t = str(row["type"]).strip().lower()
                if t == "ecole":
                    ecoles.append((lat, lon))
                elif t == "marche":
                    marches.append((lat, lon))
            except (ValueError, KeyError):
                continue
    return {"ecole": ecoles, "marche": marches}


def _lire_incidents(donnees: pd.DataFrame) -> list[tuple[float, float]]:
    """Extrait les (lat, lon) des incidents valides."""
    incidents: list[tuple[float, float]] = []
    for _, r in donnees.iterrows():
        try:
            lat = float(r["latitude"])
            lon = float(r["longitude"])
            incidents.append((lat, lon))
        except (ValueError, KeyError):
            continue
    return incidents


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Pipeline incidents : nettoyer, analyser, cartographier, rapporter.")
    parser.add_argument("fichier", nargs="?", default=str(DEFAULT_INPUT),
                        help=f"CSV d'entrée (défaut: {DEFAULT_INPUT})")
    parser.add_argument("--sortie", default=str(DEFAULT_OUTPUT),
                        help=f"dossier de sortie (défaut: {DEFAULT_OUTPUT})")
    parser.add_argument("--tz", default="Africa/Dakar", help="fuseau pour l'heure de pointe")
    args = parser.parse_args(argv)

    try:
        ZoneInfo(args.tz)
    except (ZoneInfoNotFoundError, ValueError):
        print(f"Erreur : fuseau horaire invalide : {args.tz}", file=sys.stderr)
        return 1

    fichier = Path(args.fichier)
    if not fichier.exists():
        print(f"Erreur : fichier introuvable : {fichier}", file=sys.stderr)
        return 1

    dossier = Path(args.sortie)
    dossier.mkdir(parents=True, exist_ok=True)

    try:
        donnees, rap_nettoyage = nettoyer_avec_rapport(fichier)
    except ValueError as e:
        print(f"Erreur : {e}", file=sys.stderr)
        return 1
    stats = analyser(donnees, tz=args.tz)

    # ---- Proximité d'écoles et de marchés ----
    pois_path = ROOT / "data" / "osm_poi.csv"
    pois = _lire_pois(pois_path)
    incidents = _lire_incidents(donnees)

    # Vérifier que les données de proximité sont disponibles
    if not pois["ecole"] and not pois["marche"]:
        # Pas de données OSM, on n'ajoute pas de stats de proximité
        pass
    else:
        proximite = {}
        for categorie in ("ecole", "marche"):
            if pois[categorie]:  # Si la liste n'est pas vide
                count = compter_proximite(incidents, pois[categorie], rayon_m=300)
                proximite[categorie] = count
            else:
                proximite[categorie] = None  # Marque comme non calculé
        stats["proximite"] = proximite

    # Affichage des résultats de proximité
    if "proximite" in stats:
        p = stats["proximite"]
        if p["ecole"] is not None:
            print(f"Incidents à moins de 300 m d'une école : {p['ecole']}")
        if p["marche"] is not None:
            print(f"Incidents à moins de 300 m d'un marché : {p['marche']}")
    elif "proximite" in stats:
        print("Proximité : non calculée (données OSM manquantes)")

    images, carte_path = visualiser(donnees, stats, dossier, tz=args.tz)
    rapport_path = generer_rapport(stats, images, carte_path, dossier / "rapport.html",
                                   source=str(fichier), rapport_nettoyage=rap_nettoyage)

    print(f"Lignes traitées : {stats['total']} incidents valides "
          f"(doublons: {rap_nettoyage.get('doublons', 0)}, rejets: "
          f"{sum(v for k, v in rap_nettoyage.get('rejets', {}).items() if k != 'doublons')})")
    print(f"Zone la plus touchée : {stats['zone_plus_touchee'][0]} "
          f"({stats['zone_plus_touchee'][1]})")
    print(f"Heure la plus chargée : {stats['heure_plus_chargee'][0]} "
          f"({stats['heure_plus_chargee'][1]})")
    print(f"Rapport généré : {rapport_path}")
    print(f"Carte : {carte_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
