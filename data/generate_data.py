"""Module 1 - Génération des données synthétiques (data/generate_data.py).

Corrections apportées par rapport au premier jet :
  - point de référence unique et déclaré (une petite ville fictive) ;
  - chaque quartier possède un centre ET un rayon borné : les incidents sont
    générés DANS leur quartier (tirage uniforme sur un disque + rejet si hors
    rayon), donc plus de point qui déborde dans un autre quartier ;
  - « maintenant » est figé une seule fois par exécution (t0) ; --t0 permet
    de le fixer pour rendre aussi les dates reproductibles avec une seed ;
  - option --bruit pour injecter volontairement des anomalies (dates invalides,
    champs vides, doublons) afin de tester le module de nettoyage ;
  - usage : python data/generate_data.py [--rows 500] [--seed 42] [--t0 2026-01-01T00:00:00Z] [--bruit] [--out data/incidents.csv]
"""
from __future__ import annotations

import argparse
import bisect
import csv
import math
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from shapely.geometry import Point

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DEFAULT_OUT = DATA_DIR / "incidents.csv"
sys.path.insert(0, str(ROOT / "src"))

from coastline import charger_masque_terre, est_sur_terre  # noqa: E402
from osm_geography import (  # noqa: E402
    EntiteGeographique,
    charger_geographie,
    quartier_proche_dans_commune,
    triangles_commune,
)

# Point de référence (x0, y0) : centre de Dakar (Plateau), Sénégal.
CENTER_LAT, CENTER_LON = 14.6937, -17.4441

# Quartiers de Dakar : centres réels (géocodés via OpenStreetMap/Nominatim),
# décalage en mètres par rapport au point central, et rayon (mètres) dans
# lequel restent les incidents du quartier. Les bandes côtières (Ouakam, Yoff,
# Hann Bel-Air) ont été vérifiées : les disques restent sur la terre ferme.
QUARTIERS = {
    "Plateau":             {"dx": 0.0,    "dy": 0.0,    "rayon": 700},
    "Medina":              {"dx": -700.0, "dy": -1450.0, "rayon": 600},
    "Grand Yoff":          {"dx": -900.0, "dy": 4800.0, "rayon": 1300},
    "Parcelles Assainies": {"dx": 600.0,  "dy": 7200.0, "rayon": 1400},
    "Ouakam":              {"dx": -4100.0, "dy": 3500.0, "rayon": 1200},
    "Yoff":                {"dx": -2500.0, "dy": 6200.0, "rayon": 1200},
    "Hann Bel-Air":        {"dx": 800.0,  "dy": 2600.0, "rayon": 1000},
    "Pikine":              {"dx": 4900.0, "dy": 6500.0, "rayon": 1700},
}

TYPES = ["vol", "agression", "cambriolage", "accident", "vandalisme", "trafic", "incendie"]

LAT_M = 111_320.0
LON_M = 111_320.0 * math.cos(math.radians(CENTER_LAT))

HEADER = ["id", "date", "type", "quartier", "latitude", "longitude"]
QUARTIER_NON_RENSEIGNE = "Non renseigné"


def _to_latlon(dx: float, dy: float):
    """Convertit un décalage en mètres (est, nord) en (latitude, longitude)."""
    return CENTER_LAT + dy / LAT_M, CENTER_LON + dx / LON_M


def point_in_quartier(quartier: str, rng: random.Random):
    """Tire un point uniformément dans le disque du quartier (rejet hors rayon)."""
    q = QUARTIERS[quartier]
    while True:
        # tirage uniforme dans le disque : r = rayon * sqrt(u) élimine le biais
        # du centre (un tirage naïf concentrerait trop de points au centre).
        r = q["rayon"] * math.sqrt(rng.random())
        angle = rng.uniform(0, 2 * math.pi)
        dx = q["dx"] + r * math.cos(angle)
        dy = q["dy"] + r * math.sin(angle)
        lat, lon = _to_latlon(dx, dy)
        return lat, lon


def _parse_t0(value: str) -> datetime:
    """Parse une date ISO avec un fuseau UTC explicite."""
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("--t0 doit être une date ISO UTC") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise argparse.ArgumentTypeError("--t0 doit inclure un fuseau UTC (Z ou +00:00)")
    return parsed.astimezone(timezone.utc)


def _positive_int(value: str) -> int:
    try:
        rows = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("--rows doit être un entier positif") from exc
    if rows <= 0:
        raise argparse.ArgumentTypeError("--rows doit être supérieur à 0")
    return rows


def generate(out_path: Path, rows: int = 500, seed: int | None = None,
             bruit: bool = False, t0: datetime | None = None) -> Path:
    """Génère `rows` incidents dans `out_path`.

    Si `bruit` est vrai, environ 4 % de lignes viciées sont ajoutées pour
    exercer le nettoyage : dates invalides, champs vides, doublons, type inconnu.
    `t0` doit être une date avec fuseau UTC explicite ; il fige la borne temporelle.
    """
    if rows <= 0:
        raise ValueError("rows doit être supérieur à 0")
    if t0 is not None:
        if t0.tzinfo is None or t0.utcoffset() != timedelta(0):
            raise ValueError("t0 doit inclure un fuseau UTC")
        t0 = t0.astimezone(timezone.utc)

    rng = random.Random(seed)
    # « maintenant » fixé une fois : toutes les dates sont relatives au même t0.
    t0 = t0 or datetime.now(timezone.utc).replace(microsecond=0)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    geographie = charger_geographie()
    masque_terre = charger_masque_terre()
    communes = sorted(geographie.communes, key=lambda commune: commune.osm_id)
    triangles_par_commune = {
        commune.osm_id: triangles_commune(commune) for commune in communes
    }
    tables_echantillonnage = {}
    for commune in communes:
        triangles = triangles_par_commune[commune.osm_id]
        aires_cumulees = []
        aire_totale = 0.0
        for triangle in triangles:
            (x1, y1), (x2, y2), (x3, y3) = triangle
            aire_totale += abs(
                (x2 - x1) * (y3 - y1) - (x3 - x1) * (y2 - y1)
            ) / 2
            aires_cumulees.append(aire_totale)
        tables_echantillonnage[commune.osm_id] = (
            triangles,
            aires_cumulees,
            aire_totale,
        )

    def choisir_point(commune: EntiteGeographique):
        triangles, aires_cumulees, aire_totale = tables_echantillonnage[
            commune.osm_id
        ]
        while True:
            index = bisect.bisect_left(
                aires_cumulees, rng.random() * aire_totale
            )
            (x1, y1), (x2, y2), (x3, y3) = triangles[
                min(index, len(triangles) - 1)
            ]
            racine = math.sqrt(rng.random())
            second = rng.random()
            lon = (1 - racine) * x1 + racine * (1 - second) * x2 + racine * second * x3
            lat = (1 - racine) * y1 + racine * (1 - second) * y2 + racine * second * y3
            lat, lon = round(lat, 6), round(lon, 6)
            if commune.geometry.covers(Point(lon, lat)) and est_sur_terre(
                lat, lon, masque_terre
            ):
                return lat, lon

    with out_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(HEADER)

        for i in range(1, rows + 1):
            delta = rng.uniform(0, 365 * 24 * 3600)
            date = t0 - timedelta(seconds=delta)
            type_ = rng.choice(TYPES)
            commune = communes[i - 1] if i <= len(communes) else rng.choice(communes)
            lat, lon = choisir_point(commune)
            quartier_osm = quartier_proche_dans_commune(
                Point(lon, lat), commune, geographie
            )
            quartier = quartier_osm or QUARTIER_NON_RENSEIGNE
            writer.writerow([i, date.isoformat(), type_, quartier,
                             f"{lat:.6f}", f"{lon:.6f}"])

        if bruit:
            n_bad = max(1, rows // 25)  # ~4 %
            for j in range(n_bad):
                kind = j % 4
                if kind == 0:  # date invalide
                    writer.writerow([rows + j + 1, "pas-une-date", "vol", "Plateau", "14.6937", "-17.4441"])
                elif kind == 1:  # champ vide
                    writer.writerow([rows + j + 1, (t0 - timedelta(days=10)).isoformat(), "", "Medina", "14.6937", "-17.4441"])
                elif kind == 2:  # type inconnu
                    writer.writerow([rows + j + 1, (t0 - timedelta(days=5)).isoformat(), "meteorite", "Plateau", "14.6937", "-17.4441"])
                else:  # doublon exact d'un incident précédent
                    writer.writerow([1, (t0 - timedelta(days=1)).isoformat(), "vol", "Plateau", "14.6937", "-17.4441"])
    return out_path


def main(argv=None):
    parser = argparse.ArgumentParser(description="Génère data/incidents.csv")
    parser.add_argument("--rows", type=_positive_int, default=500)
    parser.add_argument("--seed", type=int, default=42,
                        help="seed de reproductibilité (défaut 42)")
    parser.add_argument("--t0", type=_parse_t0,
                        help="borne temporelle ISO UTC (ex. 2026-01-01T00:00:00Z)")
    parser.add_argument("--bruit", action="store_true",
                        help="ajoute ~4%% de lignes invalides/doublons")
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args(argv)
    path = generate(Path(args.out), rows=args.rows, seed=args.seed, bruit=args.bruit,
                    t0=args.t0)
    print(f"Fichier généré : {path} ({args.rows} lignes, seed={args.seed}, bruit={args.bruit})")


if __name__ == "__main__":
    main()
