from __future__ import annotations

import csv
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import ingest_osm  # noqa: E402
from ingest_osm import CSV_COLUMNS, _rows, _fetch_overpass, main  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "osm_overpass.json"


def test_rows_neutralise_injection_csv_et_caracteres_controle():
    elements = [
        {
            "type": "node",
            "id": 1,
            "lat": 14.7,
            "lon": -17.45,
            "tags": {
                "amenity": "school",
                "name": "=CMD|' /C calc'!A0",
                "addr:suburb": "@SUM(1;2)\nSuite",
            },
        }
    ]

    rows, skipped = _rows(elements, "2026-01-02T00:00:00+00:00")

    assert skipped == 0
    assert rows[0]["source_name"].startswith("'=")
    assert rows[0]["quartier"].startswith("'@")
    assert "\n" not in rows[0]["quartier"]


def test_fetch_overpass_refuse_reponse_trop_volumineuse(monkeypatch):
    class ReponseFactice:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, taille=-1):
            return b"x" * (ingest_osm.TAILLE_MAX_REPONSE_OVERPASS + 1)

    monkeypatch.setattr(ingest_osm, "url_https_publique_reseau", lambda url: True)
    monkeypatch.setattr(ingest_osm, "urlopen", lambda *a, **k: ReponseFactice())

    try:
        _fetch_overpass("dakar", 3.0)
    except ValueError as exc:
        assert "trop volumineuse" in str(exc)
    else:
        raise AssertionError("La réponse surfacturée aurait dû être refusée")


def test_fetch_overpass_refuse_domaine_non_public(monkeypatch):
    def interdit(*args, **kwargs):
        raise AssertionError("La connexion ne doit pas être tentée.")

    monkeypatch.setattr(ingest_osm, "url_https_publique_reseau", lambda url: False)
    monkeypatch.setattr(ingest_osm, "urlopen", interdit)

    try:
        _fetch_overpass("dakar", 3.0)
    except RuntimeError as exc:
        assert "non sécurisée" in str(exc)
    else:
        raise AssertionError("Le domaine non public aurait dû être refusé")


def test_ingestion_osm_depuis_fixture_sans_reseau(tmp_path):
    output = tmp_path / "nested" / "poi.csv"

    assert main([
        "--scope", "dakar",
        "--out", str(output),
        "--timeout", "3",
        "--fixture-json", str(FIXTURE),
    ]) == 0

    with output.open(newline="", encoding="utf-8") as file:
        reader = csv.DictReader(file)
        rows = list(reader)

    assert reader.fieldnames == CSV_COLUMNS
    assert [row["type"] for row in rows] == [
        "ecole", "hopital", "hopital", "pharmacie", "marche"
    ]
    assert rows[0]["quartier"] == "Plateau"
    assert rows[1]["quartier"] == "Non renseigne"
    assert (rows[1]["latitude"], rows[1]["longitude"]) == ("14.6901", "-17.4402")
    assert rows[0]["osm_ref"] == "node/101"
    assert rows[1]["osm_ref"] == "way/202"
    assert rows[2]["osm_ref"] == "relation/303"
    assert all(row["source_license"] == "ODbL" for row in rows)
    assert all(row["is_synthetic"] == "False" for row in rows)
    assert all(row["source_name"] != "" for row in rows)
    assert all(row["date"] == row["collected_at_utc"] for row in rows)
    assert datetime.fromisoformat(rows[0]["collected_at_utc"]).utcoffset().total_seconds() == 0
