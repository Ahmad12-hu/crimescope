"""Module 3 - Analyser (src/analysis.py).

Corrections par rapport au pseudocode :
  - compter_par est un compteur générique O(n) ; le TRI est fait à part avec un
    tri total déterministe (compte décroissant, puis libellé croissant) pour
    que les égalités soient gérées et reproductibles ;
  - heure_la_plus_chargée : on extrait explicitement l'heure LOCALE (df["date"]
    est en UTC, on convertit en Africa/Dakar par défaut, configurable) et on
    travaille par tranche horaire (HH:00) ;
  - toutes les fonctions sont O(n) ou O(n log k) avec k = nombre de catégories.
"""
from __future__ import annotations

import pandas as pd

TZ_DEFAUT = "Africa/Dakar"


def compter_par(donnees: pd.DataFrame, colonne: str) -> list[tuple[str, int]]:
    """Compte les occurrences de `colonne` et renvoie [(valeur, compte), ...]
    trié par compte décroissant puis valeur croissante (déterministe)."""
    compteur: dict[str, int] = {}
    for v in donnees[colonne]:
        compteur[str(v)] = compteur.get(str(v), 0) + 1
    return sorted(compteur.items(), key=lambda kv: (-kv[1], kv[0]))


def zone_la_plus_touchee(donnees: pd.DataFrame) -> tuple[str, int]:
    """Quartier le plus touché. En cas d'égalité, le premier par ordre
    alphabétique (choix explicite, voir compter_par)."""
    items = compter_par(donnees, "quartier")
    return items[0] if items else ("", 0)


def _heures_locales(donnees: pd.DataFrame, tz: str = TZ_DEFAUT) -> pd.Series:
    """Convertit la colonne date (UTC) en heures locales, format 'HH'."""
    if donnees.empty:
        return pd.Series(dtype="object")
    dates = pd.to_datetime(donnees["date"], utc=True).dt.tz_convert(tz)
    return dates.dt.strftime("%H")


def heure_la_plus_chargee(donnees: pd.DataFrame, tz: str = TZ_DEFAUT) -> tuple[str, int]:
    """Heure locale la plus chargée, renvoyée en 'HH:00' (+ compte).
    Egalité départagée par heure croissante."""
    heures = _heures_locales(donnees, tz)
    items = compter_par(pd.DataFrame({"h": heures}), "h")
    if not items:
        return ("", 0)
    h, n = items[0]
    return f"{h}:00", n


def analyser(donnees: pd.DataFrame, tz: str = TZ_DEFAUT) -> dict:
    """Calcule toutes les statistiques et les renvoie dans un dictionnaire."""
    if donnees.empty:
        return {"total": 0, "par_type": [], "par_quartier": [], "par_heure": [],
                "zone_plus_touchee": ("", 0), "heure_plus_chargee": ("", 0),
                "doublons": 0}

    par_type = compter_par(donnees, "type")
    par_quartier = compter_par(donnees, "quartier")

    heures = _heures_locales(donnees, tz)
    par_heure = compter_par(pd.DataFrame({"h": heures}), "h")

    return {
        "total": int(len(donnees)),
        "par_type": par_type,
        "par_quartier": par_quartier,
        "par_heure": [(f"{h}:00", n) for h, n in par_heure],
        "zone_plus_touchee": (par_quartier[0][0], par_quartier[0][1]),
        "heure_plus_chargee": heure_la_plus_chargee(donnees, tz),
    }


if __name__ == "__main__":
    import json
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from cleaning import nettoyer
    df = nettoyer(sys.argv[1] if len(sys.argv) > 1 else "data/incidents.csv")
    print(json.dumps(analyser(df), ensure_ascii=False, indent=2))
