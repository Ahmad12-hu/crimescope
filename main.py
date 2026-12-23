"""Programme principal (main.py).

Usage :
    python main.py [fichier_entree] [--sortie dossier] [--tz Africa/Dakar]

Pipeline : nettoyer -> analyser -> visualiser -> rapport.
Exemple : python main.py data/incidents.csv --sortie output
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from cleaning import nettoyer_avec_rapport  # noqa: E402
from analysis import analyser  # noqa: E402
from visualization import visualiser  # noqa: E402
from report import generer_rapport  # noqa: E402

DEFAULT_INPUT = ROOT / "data" / "incidents.csv"
DEFAULT_OUTPUT = ROOT / "output"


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
