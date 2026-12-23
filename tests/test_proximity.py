"""Tests du module de proximité."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from proximity import compter_proximite, haversine_km  # noqa: E402

ECOLE = (14.7000, -17.4500)


def test_distance_connue():
    # Un degré de latitude fait environ 111,2 km.
    assert haversine_km(14.0, -17.0, 15.0, -17.0) == pytest.approx(111.2, abs=0.1)


def test_dedans_et_dehors():
    incidents = [(14.7020, -17.4500),  # environ 222 m
                 (14.7030, -17.4500)]  # environ 334 m
    assert compter_proximite(incidents, [ECOLE]) == 1


def test_incident_compte_une_seule_fois():
    assert compter_proximite([ECOLE], [ECOLE, ECOLE]) == 1


def test_listes_vides():
    assert compter_proximite([], [ECOLE]) == 0
    assert compter_proximite([ECOLE], []) == 0