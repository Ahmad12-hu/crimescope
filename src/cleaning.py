"""Module 2 - Charger et nettoyer (src/cleaning.py).

Ordre corrigé : VALIDER d'abord (type, champs vides, date, coordonnées), puis
DÉDUPLIQUER. On ne déduplique pas des lignes invalides qu'on allait jeter.

Règles de nettoyage :
  - ligne incomplète (mauvais nombre de colonnes)          -> supprimée
  - champ vide                                              -> supprimée
  - type hors de TYPES_AUTORISES                            -> supprimée
  - quartier hors de QUARTIERS                              -> supprimée
  - date non ISO 8601 avec fuseau                            -> supprimée
  - latitude/longitude non numérique, hors bornes ou de Dakar -> supprimée
  - doublon exact sur (date, type, quartier, latitude, longitude) -> supprimée
Retourne un DataFrame propre ; expose aussi `nettoyer_avec_rapport` qui donne
les compteurs de rejets utiles au rapport.
"""
from __future__ import annotations

import csv
import re
from pathlib import Path

import pandas as pd

from coastline import est_sur_terre
from data.generate_data import QUARTIERS, QUARTIER_NON_RENSEIGNE
from osm_geography import charger_geographie, commune_contenant

TYPES_AUTORISES = {
    "vol", "agression", "cambriolage", "accident", "vandalisme", "trafic", "incendie"
}
QUARTIERS_AUTORISES = (
    set(QUARTIERS)
    | {quartier.nom for quartier in charger_geographie().quartiers}
    | {QUARTIER_NON_RENSEIGNE}
)
LAT_MIN, LAT_MAX = -90.0, 90.0
LON_MIN, LON_MAX = -180.0, 180.0
COLONNES = ["id", "date", "type", "quartier", "latitude", "longitude"]

_MOTIF_DATE_ISO_AVEC_FUSEAU = re.compile(
    r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?"
    r"(?:Z|[+-]\d{2}:?\d{2})"
)


def _lire_lignes(fichier: str | Path):
    """Lit le CSV et renvoie (en-tête_valide, lignes brutes)."""
    with open(fichier, newline="", encoding="utf-8") as f:
        reader = csv.reader(f)
        try:
            header = [h.strip() for h in next(reader)]
        except StopIteration:
            return False, []
        if header != COLONNES:
            return False, []
        return True, list(reader)


def _parse_date(s: str) -> pd.Timestamp | None:
    """Parse un horodatage ISO 8601 avec fuseau. None si invalide."""
    if not _MOTIF_DATE_ISO_AVEC_FUSEAU.fullmatch(s):
        return None
    try:
        ts = pd.Timestamp(s)
    except (TypeError, ValueError, OverflowError):
        return None
    if ts is None or pd.isna(ts):
        return None
    if ts.tzinfo is None:
        return None
    return ts


def _est_valide(row: dict, date: pd.Timestamp | None) -> str | None:
    """Renvoie None si valide, sinon la raison du rejet."""
    if any(v is None or str(v).strip() == "" for v in row.values()):
        return "champ_vide"
    if row["quartier"].strip() not in QUARTIERS_AUTORISES:
        return "quartier_inconnu"
    if row["type"].strip() not in TYPES_AUTORISES:
        return "type_inconnu"
    if date is None:
        return "date_invalide"
    try:
        lat = float(row["latitude"])
        lon = float(row["longitude"])
    except (TypeError, ValueError):
        return "coord_non_numerique"
    if not (LAT_MIN <= lat <= LAT_MAX and LON_MIN <= lon <= LON_MAX):
        return "coord_hors_bornes"
    if not est_sur_terre(lat, lon) or commune_contenant(lat, lon) is None:
        return "coord_hors_zone"
    return None


def nettoyer_avec_rapport(fichier: str | Path):
    """Nettoie et renvoie (DataFrame propre, rapport de nettoyage)."""
    ok, lignes = _lire_lignes(fichier)
    if not ok:
        raise ValueError(f"En-tête CSV invalide dans {fichier} : attendu {COLONNES}")

    rejets = {"ligne_incomplete": 0, "champ_vide": 0, "quartier_inconnu": 0,
              "type_inconnu": 0,
              "date_invalide": 0, "coord_non_numerique": 0, "coord_hors_bornes": 0,
              "coord_hors_zone": 0}
    valides: list[dict] = []

    for raw in lignes:
        if len(raw) != len(COLONNES):
            rejets["ligne_incomplete"] += 1
            continue
        row = dict(zip(COLONNES, (c.strip() for c in raw)))
        date = _parse_date(row["date"])
        raison = _est_valide(row, date)
        if raison:
            rejets[raison] += 1
            continue
        row["date"] = date
        valides.append(row)

    df = pd.DataFrame(valides, columns=COLONNES)
    if df.empty:
        df["date"] = pd.Series(dtype="object")
        return df, {"rejets": rejets, "doublons": 0,
                    "lignes_valides_avant_dedup": 0, "total_lignes": len(lignes)}

    # Dédoublonnage APRÈS validation, sur la clé métier (pas sur l'id, qui est
    # arbitraire et peut différer entre deux copies d'un même incident).
    cle = ["date", "type", "quartier", "latitude", "longitude"]
    df["latitude"] = df["latitude"].astype(float)
    df["longitude"] = df["longitude"].astype(float)
    avant = len(df)
    df = df.drop_duplicates(subset=cle).reset_index(drop=True)
    n_doublons = avant - len(df)
    rejets["doublons"] = n_doublons

    # On réindexe proprement : id séquentiel stable, date en Timestamp.
    df["id"] = range(1, len(df) + 1)
    df["date"] = pd.to_datetime(df["date"], utc=True)
    return df, {"rejets": rejets, "doublons": n_doublons,
                "lignes_valides_avant_dedup": avant,
                "total_lignes": len(lignes)}


def nettoyer(fichier: str | Path) -> pd.DataFrame:
    """Point d'entrée simple : renvoie le DataFrame propre."""
    df, _ = nettoyer_avec_rapport(fichier)
    return df


if __name__ == "__main__":
    import sys
    df, rap = nettoyer_avec_rapport(sys.argv[1] if len(sys.argv) > 1 else "data/incidents.csv")
    print(f"{len(df)} lignes propres, rapport : {rap}")
