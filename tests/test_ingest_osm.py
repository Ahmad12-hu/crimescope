from __future__ import annotations

import csv
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from ingest_osm import CSV_COLUMNS, main  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "osm_overpass.json"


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
