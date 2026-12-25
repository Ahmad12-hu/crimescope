from __future__ import annotations

import itertools
import sys
from pathlib import Path

import pandas as pd
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cleaning import nettoyer  # noqa: E402
from visualization import COULEURS_TYPE  # noqa: E402

APP = ROOT / "app.py"
INCIDENTS = ROOT / "data" / "incidents.csv"


def test_tableau_de_bord_affiche_les_kpi_et_24_heures():
    app = AppTest.from_file(str(APP), default_timeout=10).run()

    assert not app.exception
    assert len(app.metric) == 4
    assert len(app.echarts_chart) == 3

    graphique_types = app.echarts_chart[0].spec
    points_types = graphique_types["series"][0]["data"]
    assert points_types
    for point in points_types:
        assert point["itemStyle"]["color"] == COULEURS_TYPE[point["name"]]

    graphique_heures = app.echarts_chart[2].spec
    assert graphique_heures["xAxis"]["data"] == [
        f"{heure:02d} h" for heure in range(24)
    ]
    assert len(graphique_heures["series"][0]["data"]) == 24


def test_filtres_sans_resultat_affichent_un_etat_vide():
    donnees = nettoyer(INCIDENTS)
    dates = pd.to_datetime(donnees["date"], utc=True).dt.tz_convert("Africa/Dakar")
    donnees["mois"] = dates.dt.strftime("%Y-%m")
    combinaisons = set(zip(donnees["quartier"], donnees["type"], donnees["mois"]))

    choix_vides = next(
        combinaison
        for combinaison in itertools.product(
            sorted(donnees["quartier"].unique()),
            sorted(donnees["type"].unique()),
            sorted(donnees["mois"].unique()),
        )
        if combinaison not in combinaisons
    )

    app = AppTest.from_file(str(APP), default_timeout=10).run()
    app.multiselect(key="filter_quartiers").set_value([choix_vides[0]])
    app.multiselect(key="filter_types").set_value([choix_vides[1]])
    app.multiselect(key="filter_mois").set_value([choix_vides[2]])
    app.run()

    assert not app.exception
    assert app.metric[0].value == "0"
    assert [metric.value for metric in app.metric[1:]] == ["—", "—", "—"]
    assert app.info
    assert not app.echarts_chart
