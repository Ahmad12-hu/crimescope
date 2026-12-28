from __future__ import annotations

import importlib.util
from pathlib import Path
import sys

import pandas as pd
from shapely.geometry import Point, Polygon

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from coastline import ILES_REFERENCE, charger_masque_terre, est_sur_terre  # noqa: E402
from osm_geography import (  # noqa: E402
    EntiteGeographique,
    Geographie,
    charger_geographie,
    commune_contenant,
    quartier_dans_commune,
    quartier_proche_dans_commune,
)

_GENERATOR_SPEC = importlib.util.spec_from_file_location(
    "generate_data", ROOT / "data" / "generate_data.py"
)
assert _GENERATOR_SPEC and _GENERATOR_SPEC.loader
generate_data = importlib.util.module_from_spec(_GENERATOR_SPEC)
_GENERATOR_SPEC.loader.exec_module(generate_data)


def test_snapshot_osm_contient_les_departements_communes_et_quartiers_nommes():
    geographie = charger_geographie()

    assert len(geographie.departements) == 5
    assert len(geographie.communes) == 53
    assert len(geographie.quartiers) == 132
    assert geographie.quartiers_sans_nom == (327818478, 1457900473, 1463235768)
    assert {
        departement.nom.removeprefix("Département de ")
        for departement in geographie.departements
    } == {"Dakar", "Pikine", "Guédiawaye", "Keur Massar", "Rufisque"}
    assert all(commune.departement_id in {d.osm_id for d in geographie.departements}
               for commune in geographie.communes)
    assert all(commune.geometry.is_valid for commune in geographie.communes)
    assert all(departement.geometry.is_valid for departement in geographie.departements)


def test_generation_fictive_couvre_toutes_les_communes_quand_rows_le_permet(tmp_path):
    geographie = charger_geographie()
    sortie = generate_data.generate(
        tmp_path / "incidents.csv",
        rows=len(geographie.communes),
        seed=17,
    )
    incidents = pd.read_csv(sortie)

    assert len(incidents) == len(geographie.communes)
    communes_observees = {
        commune_contenant(float(row.latitude), float(row.longitude), geographie).osm_id
        for row in incidents.itertuples(index=False)
    }
    assert communes_observees == {commune.osm_id for commune in geographie.communes}


def test_un_point_osm_de_quartier_peut_etre_resolu_dans_sa_commune():
    geographie = charger_geographie()
    quartier = next(q for q in geographie.quartiers if q.commune_id is not None)
    point = quartier.label_point

    commune = commune_contenant(point.y, point.x, geographie)

    assert commune is not None
    assert commune.osm_id == quartier.commune_id
    assert commune.geometry.covers(Point(point.x, point.y))


def test_communes_et_region_excluent_la_mer_et_gardent_les_iles():
    geographie = charger_geographie()
    masque = charger_masque_terre()

    # Toutes les communes découpées restent sur la terre ferme (tolérance minuscule d'arrondi).
    for commune in geographie.communes:
        surface_mer = commune.geometry.difference(masque).area
        assert surface_mer < 1e-12, f"{commune.nom} déborde en mer"

    # Les 3 îles de Dakar restent dans le contour régional (départements) et
    # Gorée / Ngor restent dans leur commune respective.
    for nom_ile, (lat, lon) in ILES_REFERENCE.items():
        pt = Point(lon, lat)
        assert any(d.geometry.covers(pt) for d in geographie.departements), nom_ile
    assert commune_contenant(*ILES_REFERENCE["Goree"], geographie).nom == "Commune de Gorée"
    assert commune_contenant(*ILES_REFERENCE["Ngor"], geographie).nom == "Commune de Ngor"


def test_tous_les_500_incidents_fictifs_sont_sur_terre():
    incidents = pd.read_csv(ROOT / "data" / "incidents.csv")
    masque = charger_masque_terre()
    geographie = charger_geographie()

    assert len(incidents) == 500
    for row in incidents.itertuples(index=False):
        assert est_sur_terre(row.latitude, row.longitude, masque), (
            f"Incident {row.id} en mer : ({row.latitude}, {row.longitude})"
        )
        assert commune_contenant(row.latitude, row.longitude, geographie) is not None

def test_quartier_proche_respecte_la_commune_et_priorise_le_polygone_couvrant():
    departement_id = 10
    commune_a = EntiteGeographique(
        1, "relation", "Commune A", Polygon([(0, 0), (4, 0), (4, 4), (0, 4)]),
        departement_id,
    )
    commune_b = EntiteGeographique(
        2, "relation", "Commune B", Polygon([(4, 0), (8, 0), (8, 4), (4, 4)]),
        departement_id,
    )
    commune_sans_quartier = EntiteGeographique(
        3, "relation", "Commune C", Polygon([(8, 0), (12, 0), (12, 4), (8, 4)]),
        departement_id,
    )
    quartier_a1 = EntiteGeographique(
        11, "node", "Quartier A1", Point(0.5, 0.5), departement_id, 1
    )
    quartier_a2 = EntiteGeographique(
        12, "node", "Quartier A2", Point(3.5, 3.5), departement_id, 1
    )
    quartier_polygone = EntiteGeographique(
        13, "way", "Quartier Polygone",
        Polygon([(1, 1), (3, 1), (3, 3), (1, 3)]), departement_id, 1
    )
    quartier_b = EntiteGeographique(
        14, "node", "Quartier B", Point(4.1, 3.9), departement_id, 2
    )
    geographie = Geographie(
        departements=(),
        communes=(commune_a, commune_b, commune_sans_quartier),
        quartiers=(quartier_a1, quartier_a2, quartier_polygone, quartier_b),
        quartiers_sans_nom=(),
        quartiers_sans_geometrie=(),
        attribution="test",
        licence="test",
        instantane_osm="test",
    )

    # Le polygone couvrant prime sur les quartiers ponctuels.
    assert quartier_dans_commune(
        Point(2.0, 2.0), commune_a, geographie
    ) == "Quartier Polygone"
    assert quartier_proche_dans_commune(
        Point(2.0, 2.0), commune_a, geographie
    ) == "Quartier Polygone"

    # Hors polygone, le quartier le plus proche de la même commune est retenu,
    # même si un quartier d'une commune voisine est plus proche.
    assert quartier_proche_dans_commune(
        Point(3.9, 3.9), commune_a, geographie
    ) == "Quartier A2"
    assert quartier_proche_dans_commune(
        Point(3.9, 3.9), commune_b, geographie
    ) == "Quartier B"

    # Une commune sans quartier nommé reste non renseignée.
    assert quartier_proche_dans_commune(
        Point(10.0, 2.0), commune_sans_quartier, geographie
    ) is None
