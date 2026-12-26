"""Téléchargement et construction du masque terrestre depuis OpenStreetMap.

Le fichier `data/dakar_geography_osm.json` ne contient pas de trait de côte
(`natural=coastline`). Ce module :
  1. lit ou télécharge les données OSM brutes (`data/coastline_dakar.json`)
     sans les modifier ;
  2. reconstruit les tracés du trait de côte à partir des nœuds (`node`) et
     chemins (`way`) OSM ;
  3. construit les polygones de terre (continent + Gorée, Ngor, Madeleines) et
     les enregistre dans un fichier GeoJSON séparé (`data/masque_terre_dakar.geojson`).
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from shapely.geometry import MultiLineString, MultiPolygon, Point, Polygon, box, mapping, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import polygonize, unary_union

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
COASTLINE_PATH = DATA_DIR / "coastline_dakar.json"
MASQUE_TERRE_PATH = DATA_DIR / "masque_terre_dakar.geojson"

COASTLINE_BBOX = (14.40, -17.70, 14.95, -17.10)
OVERPASS_URL = "https://overpass-api.de/api/interpreter"

# Points de référence (latitude, longitude) sur la terre ferme :
# le continent (Plateau) et les trois îles principales de Dakar.
REFERENCE_LAT, REFERENCE_LON = 14.6937, -17.4441
ILES_REFERENCE: dict[str, tuple[float, float]] = {
    "Goree": (14.66720, -17.39836),
    "Ngor": (14.75602, -17.51386),
    "Madeleines": (14.65417, -17.47120),
}


def _query_coastline(bbox: tuple[float, float, float, float], timeout: float) -> str:
    min_lat, min_lon, max_lat, max_lon = bbox
    return (
        f"[out:json][timeout:{timeout:g}];\n"
        f"way[\"natural\"=\"coastline\"]({min_lat},{min_lon},{max_lat},{max_lon});\n"
        f"(._;>;);\n"
        f"out body;"
    )


def _lignes_coastline(elements: list[dict[str, Any]]) -> list[list[tuple[float, float]]]:
    """Extrait les polylignes (lon, lat) des chemins `natural=coastline` OSM.

    Gère les deux formats Overpass :
      - `out body;` : coordonnées stockées dans les `node` et référencées par
        `way["nodes"]` ;
      - `out geom;` : coordonnées embarquées directement dans `way["geometry"]`.
    """
    noeuds: dict[int, tuple[float, float]] = {}
    for element in elements:
        if element.get("type") != "node":
            continue
        try:
            noeuds[int(element["id"])] = (float(element["lon"]), float(element["lat"]))
        except (KeyError, TypeError, ValueError):
            continue

    lignes: list[list[tuple[float, float]]] = []
    for element in elements:
        if element.get("type") != "way":
            continue

        coords: list[tuple[float, float]] = []
        geometrie = element.get("geometry")
        if isinstance(geometrie, list) and len(geometrie) >= 2:
            try:
                coords = [
                    (float(point["lon"]), float(point["lat"]))
                    for point in geometrie
                ]
            except (KeyError, TypeError, ValueError):
                coords = []
        else:
            node_ids = element.get("nodes")
            if isinstance(node_ids, list):
                coords = [
                    noeuds[int(node_id)]
                    for node_id in node_ids
                    if isinstance(node_id, (int, str)) and int(node_id) in noeuds
                ]

        if len(coords) >= 2:
            lignes.append(coords)
    return lignes


def _fetch_overpass(bbox: tuple[float, float, float, float], timeout: float) -> dict[str, Any]:
    query = _query_coastline(bbox, timeout)
    request = Request(
        OVERPASS_URL,
        data=urlencode({"data": query}).encode("utf-8"),
        headers={"User-Agent": "CrimeScope/1.0 (coastline ingestion; ODbL)"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read())
    except (URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Échec de la requête Overpass coastline : {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("elements"), list):
        raise ValueError("Réponse Overpass coastline invalide : liste `elements` absente")
    if data.get("remark"):
        raise RuntimeError(f"Overpass a signalé une erreur : {data['remark']}")
    return data


def _construire_masque_terre(
    lignes_coast: list[list[tuple[float, float]]],
    bbox: tuple[float, float, float, float],
    points_reference: dict[str, tuple[float, float]],
) -> BaseGeometry:
    """Construit la géométrie de terre à partir des tracés coastline.

    `points_reference` associe un nom de lieu à `(lon, lat)`.
    Échoue avec une erreur claire si aucun trait de côte n'est fourni,
    si un lieu de référence n'est couvert par aucun polygone, ou si le
    résultat dégénère en rectangle complet de la bbox.
    """
    if not lignes_coast:
        raise ValueError(
            "Aucun trait de côte (natural=coastline) n'a été lu dans les "
            "données OSM ; impossible de construire le masque terrestre."
        )

    min_lat, min_lon, max_lat, max_lon = bbox
    toutes_lignes: list[list[tuple[float, float]]] = list(lignes_coast)
    toutes_lignes.extend([
        [(min_lon, min_lat), (max_lon, min_lat)],
        [(max_lon, min_lat), (max_lon, max_lat)],
        [(max_lon, max_lat), (min_lon, max_lat)],
        [(min_lon, max_lat), (min_lon, min_lat)],
    ])

    union = unary_union(MultiLineString(toutes_lignes))
    polygones = list(polygonize(union))
    if not polygones:
        raise ValueError(
            "Aucun polygone terrestre n'a pu être construit depuis le trait de côte."
        )

    terre_polys: list[Polygon] = []
    for poly in polygones:
        if not isinstance(poly, Polygon) or poly.is_empty or not poly.is_valid:
            continue
        if any(poly.covers(Point(lon, lat)) for lon, lat in points_reference.values()):
            terre_polys.append(poly)

    if not terre_polys:
        raise ValueError(
            "Aucun polygone terrestre trouvé. Les points de référence ne tombent "
            "dans aucun polygone construit depuis le trait de côte."
        )

    resultat = unary_union(terre_polys)
    if resultat.is_empty or not resultat.is_valid:
        raise ValueError("Le masque terrestre construit est invalide.")

    manquants = [
        nom
        for nom, (lon, lat) in points_reference.items()
        if not resultat.covers(Point(lon, lat))
    ]
    if manquants:
        raise ValueError(
            "Certains territoires de référence ne sont pas couverts par le masque "
            f"terrestre : {', '.join(manquants)}."
        )

    bbox_poly = box(min_lon, min_lat, max_lon, max_lat)
    if resultat.area >= bbox_poly.area * 0.99:
        raise ValueError(
            "Le masque terrestre couvre presque toute la zone englobante ; "
            "le trait de côte semble incomplet ou non lu."
        )

    return resultat


def _points_reference_terre() -> dict[str, tuple[float, float]]:
    """Renvoie les points de contrôle `(lon, lat)` pour continent et îles."""
    points = {"Continent": (REFERENCE_LON, REFERENCE_LAT)}
    for nom, (lat, lon) in ILES_REFERENCE.items():
        points[nom] = (lon, lat)
    return points


def construire_masque_terre(
    chemin_osm: Path | None = None,
    chemin_masque: Path | None = None,
    force: bool = False,
) -> Path:
    """Construit le masque terrestre depuis les données OSM brutes sans les modifier."""
    source = chemin_osm or COASTLINE_PATH
    cible = chemin_masque or MASQUE_TERRE_PATH

    if not source.exists():
        raise FileNotFoundError(
            f"Fichier OSM brut introuvable : {source}. "
            "Lancez d'abord le téléchargement coastline."
        )

    if cible.exists() and not force:
        return cible

    donnees_osm = json.loads(source.read_text(encoding="utf-8"))
    elements = donnees_osm.get("elements")
    if not isinstance(elements, list):
        raise ValueError(f"Données OSM invalides dans {source} : liste `elements` absente.")

    bbox_raw = donnees_osm.get("bbox", COASTLINE_BBOX)
    if not isinstance(bbox_raw, (list, tuple)) or len(bbox_raw) != 4:
        raise ValueError(f"Bbox invalide dans {source} : {bbox_raw!r}")
    bbox = (
        float(bbox_raw[0]),
        float(bbox_raw[1]),
        float(bbox_raw[2]),
        float(bbox_raw[3]),
    )

    lignes = _lignes_coastline(elements)
    masque_terre = _construire_masque_terre(lignes, bbox, _points_reference_terre())

    payload = {
        "type": "Feature",
        "properties": {
            "name": "Masque terrestre région de Dakar (continent et îles)",
            "attribution": donnees_osm.get("attribution", "© OpenStreetMap contributors, ODbL"),
            "license": donnees_osm.get("license", "ODbL"),
            "source_osm": source.name,
            "bbox": list(bbox),
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        },
        "geometry": mapping(masque_terre),
    }

    cible.parent.mkdir(parents=True, exist_ok=True)
    cible.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return cible


def telecharger_et_construire(
    bbox: tuple[float, float, float, float] = COASTLINE_BBOX,
    timeout: float = 60.0,
    force: bool = False,
) -> Path:
    """Télécharge les données OSM brutes si absentes, puis écrit le masque séparé."""
    COASTLINE_PATH.parent.mkdir(parents=True, exist_ok=True)

    if not COASTLINE_PATH.exists() or force:
        data = _fetch_overpass(bbox, timeout)
        elements = data.get("elements", [])
        if not _lignes_coastline(elements):
            raise ValueError(
                "Aucun trait de côte (natural=coastline) n'a été retourné par Overpass."
            )
        payload_brut = {
            "version": data.get("version", 0.6),
            "generator": data.get("generator", "Overpass API"),
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "attribution": "© OpenStreetMap contributors, ODbL",
            "license": "ODbL",
            "bbox": list(bbox),
            "elements": elements,
        }
        COASTLINE_PATH.write_text(
            json.dumps(payload_brut, ensure_ascii=False), encoding="utf-8"
        )

    return construire_masque_terre(
        COASTLINE_PATH,
        MASQUE_TERRE_PATH,
        force=force or not MASQUE_TERRE_PATH.exists(),
    )


@lru_cache(maxsize=4)
def _charger_masque_terre_cache(chemin_str: str) -> BaseGeometry:
    cible = Path(chemin_str)
    if not cible.exists():
        raise FileNotFoundError(
            f"Fichier masque terrestre introuvable : {cible}. "
            "Exécutez `python src/coastline.py` pour le construire."
        )
    data = json.loads(cible.read_text(encoding="utf-8"))
    if data.get("type") == "Feature" and "geometry" in data:
        return shape(data["geometry"])
    if data.get("type") == "FeatureCollection" and data.get("features"):
        return unary_union([shape(f["geometry"]) for f in data["features"]])
    raise ValueError(f"Format GeoJSON de masque terrestre invalide dans {cible}.")


def charger_masque_terre(chemin: Path | None = None) -> BaseGeometry:
    """Charge le masque terrestre depuis le fichier GeoJSON séparé."""
    cible = (chemin or MASQUE_TERRE_PATH).resolve()
    return _charger_masque_terre_cache(str(cible))


def extraire_polygones(geometrie: BaseGeometry) -> BaseGeometry:
    """Conserve uniquement les composantes polygonales (Polygon / MultiPolygon)."""
    if geometrie.geom_type in {"Polygon", "MultiPolygon"}:
        return geometrie
    polygones: list[Polygon] = []
    for sous_geom in getattr(geometrie, "geoms", []):
        if sous_geom.geom_type == "Polygon" and not sous_geom.is_empty:
            polygones.append(sous_geom)
        elif sous_geom.geom_type == "MultiPolygon" and not sous_geom.is_empty:
            polygones.extend(
                poly for poly in sous_geom.geoms if not poly.is_empty
            )
    if not polygones:
        return Polygon()
    return polygones[0] if len(polygones) == 1 else MultiPolygon(polygones)


def est_sur_terre(
    latitude: float,
    longitude: float,
    masque: BaseGeometry | None = None,
) -> bool:
    """Renvoie True si le point (latitude, longitude) est sur la terre ferme."""
    geometrie_terre = masque if masque is not None else charger_masque_terre()
    return bool(geometrie_terre.covers(Point(float(longitude), float(latitude))))


if __name__ == "__main__":
    import logging

    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    path = construire_masque_terre(force=True)
    print(f"Masque terrestre enregistré dans {path}")
