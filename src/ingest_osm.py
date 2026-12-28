"""Collecte des points d'intérêt OSM via Overpass et export CSV."""
from __future__ import annotations

import argparse
import csv
import json
import logging
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from geography import DAKAR_BBOX
from url_security import contient_formule_tableur, url_https_publique_reseau

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
TAILLE_MAX_REPONSE_OVERPASS = 20_000_000
ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / "data" / "osm_poi.csv"
CSV_COLUMNS = [
    "id",
    "date",
    "type",
    "quartier",
    "latitude",
    "longitude",
    "source_name",
    "source_license",
    "collected_at_utc",
    "is_synthetic",
    "osm_ref",
]
SCOPE_BBOX = {
    "dakar": ",".join(map(str, DAKAR_BBOX)),
    "senegal": "12.3,-17.6,16.7,-11.3",
}
AMENITY_TYPES = {
    "school": "ecole",
    "hospital": "hopital",
    "clinic": "hopital",
    "pharmacy": "pharmacie",
    "marketplace": "marche",
}
NEIGHBORHOOD_TAGS = (
    "addr:suburb",
    "addr:neighbourhood",
    "addr:city_district",
    "addr:district",
    "addr:city",
)

logger = logging.getLogger(__name__)


def _positive_timeout(value: str) -> float:
    try:
        timeout = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("--timeout doit être un nombre positif") from exc
    if not math.isfinite(timeout) or timeout <= 0:
        raise argparse.ArgumentTypeError("--timeout doit être supérieur à 0")
    return timeout


def _query(scope: str, timeout: float) -> str:
    bbox = SCOPE_BBOX[scope]
    amenities = "school|hospital|clinic|pharmacy|marketplace"
    selectors = "\n".join(
        f'  {element_type}["amenity"~"^({amenities})$"]({bbox});'
        for element_type in ("node", "way", "relation")
    )
    return f"[out:json][timeout:{timeout:g}];\n(\n{selectors}\n);\nout center tags;"


def _load_fixture(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as file:
        data = json.load(file)
    if not isinstance(data, dict) or not isinstance(data.get("elements"), list):
        raise ValueError("La fixture Overpass doit contenir une liste `elements`")
    return data


def _fetch_overpass(scope: str, timeout: float) -> dict[str, Any]:
    if not url_https_publique_reseau(OVERPASS_URL):
        raise RuntimeError("URL Overpass non sécurisée.")
    query = _query(scope, timeout)
    request = Request(
        OVERPASS_URL,
        data=urlencode({"data": query}).encode("utf-8"),
        headers={"User-Agent": "CrimeScope/1.0 (OpenStreetMap public data ingestion)"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            contenu = response.read(TAILLE_MAX_REPONSE_OVERPASS + 1)
    except (URLError, TimeoutError) as exc:
        raise RuntimeError(f"Échec de la requête Overpass : {exc}") from exc
    if len(contenu) > TAILLE_MAX_REPONSE_OVERPASS:
        raise ValueError("Réponse Overpass trop volumineuse.")
    try:
        data = json.loads(contenu)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Échec de la requête Overpass : {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("elements"), list):
        raise ValueError("Réponse Overpass invalide : liste `elements` absente")
    if data.get("remark"):
        raise RuntimeError(f"Overpass a signalé une erreur : {data['remark']}")
    return data


def _coordinates(element: dict[str, Any]) -> tuple[float, float] | None:
    location = element.get("center", element)
    try:
        latitude = float(location["lat"])
        longitude = float(location["lon"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        return None
    return latitude, longitude


def _first_tag(tags: dict[str, Any], keys: tuple[str, ...], fallback: str) -> str:
    for key in keys:
        value = tags.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return fallback


def _assainir_champ_csv(valeur: str) -> str:
    """Neutralise caractères de contrôle et préfixes de formule tableur."""
    texte = "".join(
        " " if ord(caractere) < 32 or ord(caractere) == 127 else caractere
        for caractere in valeur
    )
    if contient_formule_tableur(texte):
        return "'" + texte
    return texte


def _rows(elements: list[Any], collected_at: str) -> tuple[list[dict[str, Any]], int]:
    rows = []
    skipped = 0
    for element in elements:
        if not isinstance(element, dict):
            skipped += 1
            continue
        tags = element.get("tags")
        if not isinstance(tags, dict):
            skipped += 1
            continue
        amenity = tags.get("amenity")
        poi_type = AMENITY_TYPES.get(amenity) if isinstance(amenity, str) else None
        coordinates = _coordinates(element)
        osm_type = element.get("type")
        osm_id = element.get("id")
        if (poi_type is None or coordinates is None
                or not isinstance(osm_type, str)
                or osm_type not in {"node", "way", "relation"}
                or osm_id is None):
            skipped += 1
            continue

        osm_ref = _assainir_champ_csv(f"{osm_type}/{osm_id}")
        latitude, longitude = coordinates
        rows.append({
            "id": osm_ref,
            "date": collected_at,
            "type": poi_type,
            "quartier": _assainir_champ_csv(
                _first_tag(tags, NEIGHBORHOOD_TAGS, "Non renseigne")
            ),
            "latitude": latitude,
            "longitude": longitude,
            "source_name": _assainir_champ_csv(
                _first_tag(tags, ("name",), "Non renseigne")
            ),
            "source_license": "ODbL",
            "collected_at_utc": collected_at,
            "is_synthetic": False,
            "osm_ref": osm_ref,
        })
    return rows, skipped


def _write_csv(rows: list[dict[str, Any]], output: Path) -> Path:
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    return output


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Collecte des écoles, hôpitaux, pharmacies et marchés OSM."
    )
    parser.add_argument("--scope", choices=tuple(SCOPE_BBOX), default="dakar")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--timeout", type=_positive_timeout, default=60.0)
    parser.add_argument(
        "--fixture-json",
        type=Path,
        help="lit une réponse Overpass JSON locale au lieu d'appeler le réseau",
    )
    args = parser.parse_args(argv)

    try:
        response = (
            _load_fixture(args.fixture_json)
            if args.fixture_json
            else _fetch_overpass(args.scope, args.timeout)
        )
        collected_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        rows, skipped = _rows(response["elements"], collected_at)
        _write_csv(rows, args.out)
    except (OSError, ValueError, RuntimeError) as exc:
        logger.error("Collecte OSM impossible : %s", exc)
        return 1

    if skipped:
        logger.warning("%d élément(s) Overpass ignoré(s), non exploitable(s).", skipped)
    print(f"{len(rows)} point(s) OSM enregistré(s) dans {args.out}")
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    raise SystemExit(main())
