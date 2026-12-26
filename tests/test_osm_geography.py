from __future__ import annotations

import importlib.util
from pathlib import Path
import sys

import pandas as pd
from shapely.geometry import Point

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from osm_geography import charger_geographie, commune_contenant  # noqa: E402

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
