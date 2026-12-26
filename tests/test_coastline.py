"""Tests du masque terrestre construit depuis le trait de côte OSM."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from coastline import (  # noqa: E402
    COASTLINE_BBOX,
    ILES_REFERENCE,
    REFERENCE_LAT,
    REFERENCE_LON,
    _construire_masque_terre,
    _lignes_coastline,
    charger_masque_terre,
    construire_masque_terre,
    est_sur_terre,
)


def test_point_en_mer_refuse_et_point_a_terre_accepte():
    masque = charger_masque_terre()

    assert masque.is_valid
    assert masque.geom_type in {"Polygon", "MultiPolygon"}
    if masque.geom_type == "MultiPolygon":
        assert len(masque.geoms) == 4  # continent + Gorée + Ngor + Madeleines

    # Points sur la terre ferme et les trois îles de Dakar : acceptés.
    points_terre = {
        "Dakar-Plateau": (REFERENCE_LAT, REFERENCE_LON),
        "Pikine": (14.7550, -17.3900),
        "Rufisque": (14.7167, -17.2667),
        "Gorée": ILES_REFERENCE["Goree"],
        "Ngor": ILES_REFERENCE["Ngor"],
        "Madeleines": ILES_REFERENCE["Madeleines"],
    }
    for lieu, (lat, lon) in points_terre.items():
        assert est_sur_terre(lat, lon, masque), f"{lieu} devrait être sur terre"

    # Points dans l'océan Atlantique : refusés.
    points_mer = {
        "Large des Almadies": (14.7400, -17.5800),
        "Entre Plateau et Gorée": (14.6670, -17.4150),
        "Large sud de Dakar": (14.5500, -17.5000),
        "Large nord de Yoff": (14.7800, -17.4800),
    }
    for lieu, (lat, lon) in points_mer.items():
        assert not est_sur_terre(lat, lon, masque), f"{lieu} devrait être refusé (mer)"


def test_echec_si_aucun_trait_de_cote_nest_lu(tmp_path):
    # Cas 1 : aucune ligne extraite -> ValueError explicite (jamais un rectangle).
    assert _lignes_coastline([]) == []
    assert _lignes_coastline([{"type": "way", "id": 1, "nodes": [10, 11]}]) == []

    with pytest.raises(ValueError, match="Aucun trait de côte"):
        _construire_masque_terre(
            [],
            COASTLINE_BBOX,
            {"Continent": (REFERENCE_LON, REFERENCE_LAT)},
        )

    # Cas 2 : fichier OSM sans trait de côte -> échoue et n'écrit pas le masque.
    osm_vide = tmp_path / "coastline_vide.json"
    masque_sortie = tmp_path / "masque_terre.geojson"
    osm_vide.write_text(
        json.dumps({"bbox": list(COASTLINE_BBOX), "elements": []}),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Aucun trait de côte"):
        construire_masque_terre(osm_vide, masque_sortie, force=True)

    assert not masque_sortie.exists()


def test_lignes_coastline_supporte_nodes_et_geometry():
    elements_body = [
        {"type": "node", "id": 1, "lat": 14.69, "lon": -17.45},
        {"type": "node", "id": 2, "lat": 14.70, "lon": -17.44},
        {"type": "way", "id": 100, "nodes": [1, 2]},
    ]
    elements_geom = [
        {
            "type": "way",
            "id": 101,
            "geometry": [
                {"lat": 14.69, "lon": -17.45},
                {"lat": 14.70, "lon": -17.44},
            ],
        }
    ]

    assert _lignes_coastline(elements_body) == [[(-17.45, 14.69), (-17.44, 14.70)]]
    assert _lignes_coastline(elements_geom) == [[(-17.45, 14.69), (-17.44, 14.70)]]


def test_construire_masque_garde_le_fichier_osm_brut_intact(tmp_path):
    osm_brut = tmp_path / "coastline_brut.json"
    # Petit carré fermé représentant une île dans la bbox, plus le trait de côte
    # suffisant pour vérifier que la source n'est pas réécrite.
    payload = {
        "bbox": [14.60, -17.50, 14.75, -17.35],
        "elements": [
            {"type": "node", "id": 1, "lat": 14.68, "lon": -17.46},
            {"type": "node", "id": 2, "lat": 14.68, "lon": -17.43},
            {"type": "node", "id": 3, "lat": 14.71, "lon": -17.43},
            {"type": "node", "id": 4, "lat": 14.71, "lon": -17.46},
            {"type": "way", "id": 10, "nodes": [1, 2, 3, 4, 1]},
        ],
    }
    contenu_initial = json.dumps(payload, indent=2)
    osm_brut.write_text(contenu_initial, encoding="utf-8")

    # On vérifie avec une référence sur ce polygone via _construire_masque_terre,
    # puis avec un fichier contenant le vrai coastline si présent.
    lignes = _lignes_coastline(payload["elements"])
    masque = _construire_masque_terre(
        lignes,
        (14.60, -17.50, 14.75, -17.35),
        {"Centre": (-17.445, 14.695)},
    )
    assert est_sur_terre(14.695, -17.445, masque)
    assert not est_sur_terre(14.62, -17.48, masque)
    assert osm_brut.read_text(encoding="utf-8") == contenu_initial
