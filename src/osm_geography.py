"""Chargement local des limites administratives et quartiers OpenStreetMap."""
from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from shapely import constrained_delaunay_triangles
from shapely.geometry import LineString, MultiPolygon, Point, Polygon, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import polygonize, unary_union

from coastline import (
    MASQUE_TERRE_PATH,
    charger_masque_terre,
    extraire_polygones,
)

ROOT = Path(__file__).resolve().parent.parent
FICHIER_OSM = ROOT / "data" / "dakar_geography_osm.json"


@dataclass(frozen=True)
class EntiteGeographique:
    osm_id: int
    osm_type: str
    nom: str
    geometry: BaseGeometry
    departement_id: int | None = None
    commune_id: int | None = None

    @property
    def label_point(self) -> Point:
        if self.geometry.geom_type == "Point":
            return self.geometry
        if self.geometry.geom_type == "Polygon":
            return self.geometry.representative_point()
        if self.geometry.geom_type == "MultiPolygon":
            plus_grand = max(self.geometry.geoms, key=lambda poly: poly.area)
            return plus_grand.representative_point()
        return self.geometry.interpolate(0.5, normalized=True)


@dataclass(frozen=True)
class Geographie:
    departements: tuple[EntiteGeographique, ...]
    communes: tuple[EntiteGeographique, ...]
    quartiers: tuple[EntiteGeographique, ...]
    quartiers_sans_nom: tuple[int, ...]
    quartiers_sans_geometrie: tuple[int, ...]
    attribution: str
    licence: str
    instantane_osm: str


def _polygonal_relation(element: dict[str, Any]) -> BaseGeometry:
    lignes: dict[str, list[LineString]] = {"outer": [], "inner": []}
    for membre in element.get("members", []):
        role = membre.get("role")
        geometrie = membre.get("geometry")
        if role not in lignes or not geometrie:
            continue
        coordonnees = [
            (float(point["lon"]), float(point["lat"])) for point in geometrie
        ]
        if len(coordonnees) >= 2:
            lignes[role].append(LineString(coordonnees))

    contours = list(polygonize(unary_union(lignes["outer"])))
    if not contours:
        raise ValueError(
            f"La relation OSM {element.get('id')} n'a aucun contour extérieur fermé."
        )
    trous = list(polygonize(unary_union(lignes["inner"]))) if lignes["inner"] else []
    trous_par_contour: list[list[list[tuple[float, float]]]] = [
        [] for _ in contours
    ]
    for trou in trous:
        candidats = [
            index
            for index, contour in enumerate(contours)
            if contour.covers(trou.representative_point())
        ]
        if candidats:
            index = min(candidats, key=lambda i: contours[i].area)
            trous_par_contour[index].append(list(trou.exterior.coords))

    polygones = [
        Polygon(contour.exterior.coords, trous_polygone)
        for contour, trous_polygone in zip(contours, trous_par_contour)
    ]
    resultat: BaseGeometry = (
        polygones[0] if len(polygones) == 1 else MultiPolygon(polygones)
    )
    if resultat.is_empty or not resultat.is_valid:
        raise ValueError(f"Géométrie invalide pour la relation OSM {element.get('id')}.")
    return resultat


def _geometrie_element(element: dict[str, Any]) -> BaseGeometry | None:
    type_osm = element.get("type")
    if type_osm == "relation":
        try:
            return _polygonal_relation(element)
        except ValueError:
            return None
    if type_osm == "node":
        try:
            return Point(float(element["lon"]), float(element["lat"]))
        except (KeyError, TypeError, ValueError):
            return None
    if type_osm == "way":
        try:
            coordonnees = [
                (float(point["lon"]), float(point["lat"]))
                for point in element.get("geometry", [])
            ]
        except (KeyError, TypeError, ValueError):
            return None
        if len(coordonnees) < 2:
            return None
        if len(coordonnees) >= 4 and coordonnees[0] == coordonnees[-1]:
            polygone = Polygon(coordonnees)
            return polygone if polygone.is_valid and not polygone.is_empty else None
        return LineString(coordonnees)
    return None


def _commune_pour_point(
    point: Point, communes: tuple[EntiteGeographique, ...]
) -> EntiteGeographique | None:
    correspondances = [commune for commune in communes if commune.geometry.covers(point)]
    return correspondances[0] if len(correspondances) == 1 else None


def _decouper_sur_terre(
    geometrie: BaseGeometry,
    masque_terre: BaseGeometry,
    nom: str,
) -> BaseGeometry:
    """Découpe une limite OSM avec le masque terrestre pour exclure la mer."""
    decoupee = extraire_polygones(geometrie.intersection(masque_terre))
    if decoupee.is_empty or not decoupee.is_valid:
        raise ValueError(
            f"La géométrie terrestre découpée est vide ou invalide pour {nom}."
        )
    return decoupee


@lru_cache(maxsize=2)
def charger_geographie(
    fichier: str | Path = FICHIER_OSM,
    fichier_masque: str | Path = MASQUE_TERRE_PATH,
) -> Geographie:
    """Reconstruit les polygones OSM découpés sur la terre ferme."""
    chemin = Path(fichier)
    masque_terre = charger_masque_terre(Path(fichier_masque))
    try:
        donnees = json.loads(chemin.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Impossible de lire le snapshot OSM {chemin}: {exc}") from exc
    elements = donnees.get("elements")
    if not isinstance(elements, list):
        raise ValueError(f"Snapshot OSM invalide : liste `elements` absente ({chemin}).")

    relations = [
        element for element in elements if element.get("type") == "relation"
    ]
    scope = donnees.get("snapshot_scope", {})
    ids_departements = set(scope.get("department_relation_ids", []))
    relations_departement = [
        element
        for element in relations
        if element.get("id") in ids_departements
        and element.get("tags", {}).get("boundary") == "administrative"
    ]
    if len(relations_departement) != 5:
        raise ValueError(
            "Le snapshot OSM doit fournir les cinq relations de département."
        )

    departements = tuple(
        EntiteGeographique(
            osm_id=int(element["id"]),
            osm_type="relation",
            nom=str(element["tags"]["name"]),
            geometry=_decouper_sur_terre(
                _polygonal_relation(element),
                masque_terre,
                str(element["tags"]["name"]),
            ),
        )
        for element in relations_departement
    )
    relations_communes = [
        element
        for element in relations
        if element.get("tags", {}).get("boundary") == "administrative"
        and element.get("tags", {}).get("admin_level") == "8"
        and element.get("tags", {}).get("name", "").strip()
    ]

    communes_list: list[EntiteGeographique] = []
    for element in relations_communes:
        nom_commune = str(element["tags"]["name"])
        geometry = _decouper_sur_terre(
            _polygonal_relation(element),
            masque_terre,
            nom_commune,
        )
        point = geometry.representative_point()
        departements_parents = [
            departement
            for departement in departements
            if departement.geometry.covers(point)
        ]
        if len(departements_parents) != 1:
            raise ValueError(
                f"La commune OSM {element['id']} ({nom_commune}) "
                f"correspond à {len(departements_parents)} départements."
            )
        communes_list.append(
            EntiteGeographique(
                osm_id=int(element["id"]),
                osm_type="relation",
                nom=nom_commune,
                geometry=geometry,
                departement_id=departements_parents[0].osm_id,
            )
        )
    communes = tuple(communes_list)
    if len(communes) != 53:
        raise ValueError(
            f"Le snapshot contient {len(communes)} limites admin_level=8 nommées; "
            "53 étaient attendues."
        )

    quartiers: list[EntiteGeographique] = []
    quartiers_sans_nom: list[int] = []
    quartiers_sans_geometrie: list[int] = []
    for element in elements:
        tags = element.get("tags", {})
        if tags.get("place") != "neighbourhood":
            continue
        nom = tags.get("name")
        if not isinstance(nom, str) or not nom.strip():
            quartiers_sans_nom.append(int(element["id"]))
            continue
        geometry = _geometrie_element(element)
        if geometry is None or geometry.is_empty:
            quartiers_sans_geometrie.append(int(element["id"]))
            continue
        commune = _commune_pour_point(
            geometry.representative_point(), communes
        )
        departement_id = None
        if commune is not None:
            departement_id = commune.departement_id
        quartiers.append(
            EntiteGeographique(
                osm_id=int(element["id"]),
                osm_type=str(element["type"]),
                nom=nom.strip(),
                geometry=geometry,
                departement_id=departement_id,
                commune_id=commune.osm_id if commune is not None else None,
            )
        )

    metadata = donnees.get("osm3s", {})
    quartiers_sans_nom.extend(
        int(osm_id)
        for osm_id in scope.get("excluded_unnamed_neighborhood_ids", [])
    )
    return Geographie(
        departements=departements,
        communes=communes,
        quartiers=tuple(quartiers),
        quartiers_sans_nom=tuple(sorted(quartiers_sans_nom)),
        quartiers_sans_geometrie=tuple(sorted(quartiers_sans_geometrie)),
        attribution=str(donnees.get("attribution", "© OpenStreetMap contributors")),
        licence=str(donnees.get("license", "ODbL")),
        instantane_osm=str(metadata.get("timestamp_osm_base", "")),
    )


def commune_contenant(
    latitude: float, longitude: float, geographie: Geographie | None = None
) -> EntiteGeographique | None:
    """Renvoie la commune unique contenant le point, sinon None."""
    geographie = geographie or charger_geographie()
    return _commune_pour_point(
        Point(float(longitude), float(latitude)), geographie.communes
    )


def quartier_dans_commune(
    point: Point, commune: EntiteGeographique, geographie: Geographie
) -> str | None:
    """Retourne un nom OSM seulement si le point est dans une zone OSM nommée."""
    quartiers_contenants = [
        quartier
        for quartier in geographie.quartiers
        if quartier.commune_id == commune.osm_id
        and quartier.geometry.geom_type in {"Polygon", "MultiPolygon"}
        and quartier.geometry.covers(point)
    ]
    if not quartiers_contenants:
        return None
    quartier = min(quartiers_contenants, key=lambda item: item.geometry.area)
    return quartier.nom


def quartier_proche_dans_commune(
    point: Point, commune: EntiteGeographique, geographie: Geographie
) -> str | None:
    """Nomme le quartier d'un point : polygone couvrant, sinon le plus proche.

    Le quartier le plus proche est recherché uniquement parmi les quartiers
    OSM nommés rattachés à la même commune. Si la commune n'a aucun quartier
    nommé, la fonction renvoie None.
    """
    quartier = quartier_dans_commune(point, commune, geographie)
    if quartier is not None:
        return quartier
    candidats = [
        quartier
        for quartier in geographie.quartiers
        if quartier.commune_id == commune.osm_id
        and not quartier.geometry.is_empty
    ]
    if not candidats:
        return None
    plus_proche = min(
        candidats,
        key=lambda item: (item.geometry.distance(point), item.nom),
    )
    return plus_proche.nom


def triangles_commune(
    commune: EntiteGeographique,
) -> tuple[tuple[tuple[float, float], ...], ...]:
    """Découpe une commune en triangles d'aire connue pour l'échantillonnage."""
    triangles = constrained_delaunay_triangles(commune.geometry)
    resultat = tuple(
        tuple((float(x), float(y)) for x, y in list(triangle.exterior.coords)[:3])
        for triangle in triangles.geoms
        if isinstance(triangle, Polygon) and triangle.area > 0
    )
    if not resultat:
        raise ValueError(f"Aucun triangle d'échantillonnage pour {commune.nom}.")
    return resultat


def zone_geojson(entites: tuple[EntiteGeographique, ...]) -> dict[str, Any]:
    """Sérialise des limites OSM en FeatureCollection GeoJSON."""
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {
                    "osm_id": entite.osm_id,
                    "name": entite.nom,
                    "departement_id": entite.departement_id,
                },
                "geometry": shape(entite.geometry).__geo_interface__,
            }
            for entite in entites
        ],
    }
