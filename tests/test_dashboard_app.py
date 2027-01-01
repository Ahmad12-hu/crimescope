from __future__ import annotations

import importlib.util
import itertools
from pathlib import Path
import sys

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]

_NEWS_SPEC = importlib.util.spec_from_file_location(
    "news_monitor", ROOT / "src" / "news_monitor.py"
)
assert _NEWS_SPEC and _NEWS_SPEC.loader
news_monitor = importlib.util.module_from_spec(_NEWS_SPEC)
sys.modules["news_monitor"] = news_monitor
_NEWS_SPEC.loader.exec_module(news_monitor)

_VISUALIZATION_SPEC = importlib.util.spec_from_file_location(
    "crimescope_visualization_test", ROOT / "src" / "visualization.py"
)
assert _VISUALIZATION_SPEC and _VISUALIZATION_SPEC.loader
visualization = importlib.util.module_from_spec(_VISUALIZATION_SPEC)
_VISUALIZATION_SPEC.loader.exec_module(visualization)

_PREDICTION_SPEC = importlib.util.spec_from_file_location(
    "crimescope_prediction_test", ROOT / "src" / "prediction.py"
)
assert _PREDICTION_SPEC and _PREDICTION_SPEC.loader
prediction = importlib.util.module_from_spec(_PREDICTION_SPEC)
_PREDICTION_SPEC.loader.exec_module(prediction)

_PDF_REPORT_SPEC = importlib.util.spec_from_file_location(
    "crimescope_pdf_report_test", ROOT / "src" / "pdf_report.py"
)
assert _PDF_REPORT_SPEC and _PDF_REPORT_SPEC.loader
pdf_report = importlib.util.module_from_spec(_PDF_REPORT_SPEC)
_PDF_REPORT_SPEC.loader.exec_module(pdf_report)

APP = ROOT / "app.py"
INCIDENTS = ROOT / "data" / "incidents.csv"


def _ouvrir_demo():
    app = AppTest.from_file(str(APP), default_timeout=10).run()
    app.radio(key="mode_donnees").set_value("Démonstration fictive").run()
    return app


@pytest.fixture
def presse_de_test(monkeypatch):
    def collecter_veille_factice():
        return (
            [
                {
                    "title": "Signalement test : cambriolage à Dakar",
                    "url": "https://example.test/article",
                    "published_at": "2026-01-02T10:00:00+00:00",
                    "sources": [
                        {"name": "APS", "url": "https://example.test/article"}
                    ],
                    "commune_detectee": "Commune de Yoff",
                    "quartier_detectee": "Yoff Mbenguéne",
                }
            ],
            {},
        )

    monkeypatch.setattr(news_monitor, "collecter_veille", collecter_veille_factice)


def test_tableau_de_bord_affiche_les_kpi_et_24_heures(presse_de_test):
    app = _ouvrir_demo()

    assert not app.exception
    assert len(app.metric) == 1
    assert app.metric[0].label == "Résultats filtrés"
    assert len(app.download_button) == 1
    assert len(app.echarts_chart) == 7
    assert app.segmented_control(key="map_basemap").value == "Clair"
    assert app.toggle(key="map_show_points").value
    assert app.toggle(key="map_show_fill").value

    entete = app.html[0].value
    feuille_style = (ROOT / "assets" / "style.css").read_text(encoding="utf-8")
    assert "DONNÉES FICTIVES" in entete
    assert len(app.warning) == 1
    assert (
        "Démonstration : toutes les données sont fictives et ne reflètent "
        "aucun incident réel à Dakar."
    ) in app.warning[0].value
    # La grille 4 colonnes des KPI est définie dans la feuille de style unique.
    assert "repeat(4, minmax(0, 1fr))" in feuille_style
    for libelle in ("Incidents", "Type principal", "Zone principale", "Pic horaire"):
        assert libelle in entete
    assert "…" not in entete

    graphique_types = app.echarts_chart[2].spec
    points_types = graphique_types["series"][0]["data"]
    assert points_types
    for point in points_types:
        assert (
            point["itemStyle"]["color"]
            == visualization.COULEURS_TYPE[point["name"]]
        )

    graphique_heures = app.echarts_chart[4].spec
    assert graphique_heures["xAxis"]["data"] == [
        f"{heure:02d} h" for heure in range(24)
    ]
    assert len(graphique_heures["series"][0]["data"]) == 24

    graphique_prevision = app.echarts_chart[5].spec
    assert graphique_prevision["xAxis"]["data"] == [
        "00–04 h",
        "04–08 h",
        "08–12 h",
        "12–16 h",
        "16–20 h",
        "20–24 h",
    ]
    assert len(graphique_prevision["series"][0]["data"]) == 6

    graphique_unodc = app.echarts_chart[6].spec
    assert len(graphique_unodc["series"][0]["data"]) == 8
    assert "Veille presse — Sénégal" in [item.value for item in app.subheader]
    assert len(app.link_button) == 1
    assert app.link_button[0].label == "Signalement test : cambriolage à Dakar"


def test_graphiques_reels_affichent_les_mois_en_francais_et_axes_entiers(
    presse_de_test,
):
    app = AppTest.from_file(str(APP), default_timeout=10).run()

    assert not app.exception
    graphique_mois = app.echarts_chart[1].spec
    categories = graphique_mois["yAxis"]["data"]
    assert "avril 2025" in categories
    assert all("-" not in libelle for libelle in categories)
    noms = [point["name"] for point in graphique_mois["series"][0]["data"]]
    assert "2025-04" in noms
    assert graphique_mois["xAxis"]["minInterval"] == 1
    assert graphique_mois["xAxis"]["interval"] == 1
    assert graphique_mois["xAxis"]["max"] == 5
    assert graphique_mois["series"][0]["barMaxWidth"] == 18

    app.multiselect(key="filter_mois").set_value(["2025-04"]).run()
    assert not app.exception
    assert 0 < int(app.metric[0].value) < 16


def test_snapshot_unodc_contient_seulement_des_statistiques_agregees_publiques():
    donnees = pd.read_csv(ROOT / "data" / "unodc_senegal_violent_offences.csv")

    assert len(donnees) == 8
    assert set(donnees["country"]) == {"Senegal"}
    assert set(donnees["year"]) == {2015, 2016}
    assert set(donnees["source"]) == {"CTS"}
    assert donnees.loc[donnees["category"] == "Robbery", "value"].item() == 2503


def test_snapshot_ansd_contient_des_statistiques_officielles_recentes_et_coherentes():
    donnees = pd.read_csv(ROOT / "data" / "ansd_dakar_bnsp_2023_2024.csv")

    assert len(donnees) == 34
    assert set(donnees["region"]) == {"Dakar"}
    assert set(donnees["annee"]) == {2023, 2024}
    assert set(donnees["niveau"]) == {0, 1, 2}
    assert set(donnees["date_publication"]) == {"2025-12"}
    assert donnees["source"].str.contains("ANSD").all()
    assert donnees["lien"].str.startswith("https://www.ansd.sn/").all()
    total = donnees.loc[
        donnees["categorie"] == "Total des interventions"
    ].set_index("annee")["valeur"].to_dict()
    assert total == {2023: 24255, 2024: 24371}

    niveau_1 = (
        donnees.loc[donnees["niveau"] == 1]
        .groupby("annee")["valeur"]
        .sum()
        .to_dict()
    )
    assert niveau_1 == total

    secours = donnees.loc[
        donnees["categorie"] == "Secours aux victimes"
    ].set_index("annee")["valeur"].to_dict()
    accidents = (
        donnees.loc[
            donnees["categorie"].str.startswith("Accidents ")
        ]
        .groupby("annee")["valeur"]
        .sum()
        .to_dict()
    )
    assert accidents == secours


def test_onglet_stats_officielles_affiche_ansd_et_ses_limites(presse_de_test):
    app = AppTest.from_file(str(APP), default_timeout=10).run()

    assert not app.exception
    assert "Stats officielles" in [onglet.label for onglet in app.tabs]
    textes = "\n".join(
        [element.value for element in app.caption]
        + [element.value for element in app.info]
        + [element.value for element in app.markdown]
    )
    assert "ANSD" in textes
    assert "décembre 2025" in textes
    assert "sapeurs-pompiers" in textes
    assert "ne doivent pas être additionnés" in textes
    tableau_ansd = next(
        dataframe.value
        for dataframe in app.dataframe
        if {"Catégorie", "Niveau", "Valeur"} <= set(dataframe.value.columns)
    )
    assert len(tableau_ansd) == 34
    assert set(tableau_ansd["Année"]) == {2023, 2024}


def test_styles_mobile_evitent_le_debordement_et_gardent_les_onglets_visibles(
    presse_de_test,
):
    app = AppTest.from_file(str(APP), default_timeout=10).run()

    assert not app.exception
    contenus = "\n".join(element.value for element in app.markdown)
    assert '[data-testid="stSidebar"][data-collapsed="false"]' in contenus
    assert "overflow-x: clip !important;" in contenus
    assert "flex-wrap: wrap !important;" in contenus
    assert "stTabsScrollRight" in contenus
    assert "width: 60px !important;" in contenus
    assert "calc(5rem + env(safe-area-inset-bottom, 0px))" in contenus
    assert (
        'body:has([data-testid="stSidebar"][data-collapsed="false"])' in contenus
    )


def test_rapport_pdf_inclut_les_statistiques_ansd(monkeypatch):
    tableaux = []
    tableau_original = pdf_report._tableau

    def capturer_tableau(titre, elements, largeur):
        tableaux.append((titre, elements))
        return tableau_original(titre, elements, largeur)

    monkeypatch.setattr(pdf_report, "_tableau", capturer_tableau)
    donnees = pd.DataFrame(
        {
            "date": ["2026-01-01T01:00:00Z"],
            "type": ["vol"],
            "quartier": ["Plateau"],
            "heure": ["01 h"],
        }
    )
    prevision = [(f"{heure:02d}–{heure + 4:02d} h", 0.1) for heure in range(0, 24, 4)]
    donnees_ansd = pd.read_csv(ROOT / "data" / "ansd_dakar_bnsp_2023_2024.csv")

    pdf_report.generer_rapport_pdf(
        donnees,
        prevision,
        {},
        donnees_ansd=donnees_ansd,
    )

    elements_ansd = dict(tableaux)["Catégorie (niveau)"]
    assert elements_ansd[0] == (
        "Total des interventions (niveau 0)",
        "2023 : 24255 sorties · 2024 : 24371 sorties",
    )
    assert any(
        libelle == "Incendies (niveau 1)"
        and valeur == "2023 : 1763 sorties · 2024 : 1296 sorties"
        for libelle, valeur in elements_ansd
    )


def test_flux_presse_ne_garde_que_les_sujets_pertinents_au_senegal():
    flux = """<?xml version="1.0"?>
    <rss><channel>
      <item>
        <title>Arrestation après un cambriolage à Dakar</title>
        <link>https://example.test/dakar</link>
        <pubDate>Fri, 02 Jan 2026 10:00:00 +0000</pubDate>
        <category>APS-TV</category>
        <description><![CDATA[La police enquête sur des faits à Dakar.]]></description>
      </item>
      <item>
        <title>Un cambriolage signalé à Bruxelles</title>
        <link>https://example.test/bruxelles</link>
        <description>Une enquête est en cours.</description>
      </item>
      <item>
        <title>Un festival culturel à Dakar</title>
        <link>https://example.test/festival</link>
        <description>La ville organise une fête.</description>
      </item>
      <item>
        <title>Une nécrologie à Dakar</title>
        <link>https://example.test/necrologie</link>
        <description>Le journaliste évoque un cambriolage ancien dans sa biographie.</description>
      </item>
      <item>
        <title>Une agression signalée à Dakar</title>
        <link>javascript:alert(1)</link>
        <description>Une enquête est en cours.</description>
      </item>
    </channel></rss>""".encode("utf-8")

    articles = news_monitor.analyser_flux(flux, "APS")

    assert len(articles) == 1
    assert articles[0]["title"] == "Arrestation après un cambriolage à Dakar"
    assert articles[0]["sources"][0]["name"] == "APS · APS-TV"
    assert articles[0]["published_at"] == "2026-01-02T10:00:00+00:00"


def test_collecte_fusionne_les_titres_repris_et_expose_les_erreurs(monkeypatch):
    def lire_flux(source, _url):
        titre = "Cambriolage signalé à Dakar"
        hote = source.lower().replace(" ", "-")
        article = {
            "title": titre,
            "url": f"https://{hote}.test/article",
            "published_at": "2026-01-02T10:00:00+00:00",
            "sources": [{"name": source, "url": f"https://{hote}.test/article"}],
        }
        erreur = "Flux indisponible" if source == "PressAfrik" else None
        return source, [article] if not erreur else [], erreur

    monkeypatch.setattr(news_monitor, "_lire_flux", lire_flux)
    articles, erreurs = news_monitor.collecter_veille()

    assert len(articles) == 1
    assert {source["name"] for source in articles[0]["sources"]} == {
        source for source, _ in news_monitor.FLUX if source != "PressAfrik"
    }
    assert erreurs == {"PressAfrik": "Flux indisponible"}


def test_prevision_projection_par_creneau_et_gere_les_donnees_vides():
    donnees = pd.DataFrame(
        {
            "date": [
                "2026-01-01T01:00:00Z",
                "2026-01-01T02:00:00Z",
                "2026-01-02T05:00:00Z",
            ]
        }
    )

    projection = prediction.prevoir_par_creneau(donnees)
    assert projection[0] == ("00–04 h", 1.0)
    assert projection[1] == ("04–08 h", 0.5)
    assert sum(valeur for _, valeur in projection) == 1.5
    assert all(
        valeur == 0
        for _, valeur in prediction.prevoir_par_creneau(pd.DataFrame())
    )


def test_rapport_pdf_genere_un_fichier_telechargeable():
    donnees = pd.DataFrame(
        {
            "date": ["2026-01-01T01:00:00Z"],
            "type": ["vol"],
            "quartier": ["Plateau"],
            "heure": ["01 h"],
        }
    )
    prevision = [(f"{heure:02d}–{heure + 4:02d} h", 0.1) for heure in range(0, 24, 4)]
    donnees_unodc = pd.DataFrame(
        {
            "category": ["Robbery"],
            "year": [2015],
            "unitofmeasurement": ["Counts"],
            "value": [2503],
        }
    )

    contenu = pdf_report.generer_rapport_pdf(
        donnees,
        prevision,
        {"Quartier": ["Plateau"], "Type": [], "Mois": []},
        donnees_unodc,
    )

    assert contenu.startswith(b"%PDF-")
    assert contenu.rstrip().endswith(b"%%EOF")


def test_rapport_pdf_utilise_la_commune_comme_zone_principale(monkeypatch):
    tableaux = []
    tableau_original = pdf_report._tableau

    def capturer_tableau(titre, elements, largeur):
        tableaux.append((titre, elements))
        return tableau_original(titre, elements, largeur)

    monkeypatch.setattr(pdf_report, "_tableau", capturer_tableau)
    donnees = pd.DataFrame(
        {
            "date": ["2026-01-01T01:00:00Z"],
            "type": ["vol"],
            "quartier": ["Non renseigné"],
            "commune": ["Commune de Sam Notaire"],
            "heure": ["01 h"],
        }
    )
    prevision = [(f"{heure:02d}–{heure + 4:02d} h", 0.1) for heure in range(0, 24, 4)]

    pdf_report.generer_rapport_pdf(donnees, prevision, {})

    indicateurs = next(elements for titre, elements in tableaux if titre == "Indicateur")
    assert ("Zone principale", "Commune de Sam Notaire (1)") in indicateurs
    assert any(titre == "Commune" for titre, _ in tableaux)
    assert any(titre == "Quartier" for titre, _ in tableaux)


def test_carte_affiche_osm_clair_contour_regional_et_recherche_locale(tmp_path):
    donnees = pd.read_csv(INCIDENTS).head(3)
    contenu = visualization.carte(donnees, tmp_path / "carte.html").read_text(
        encoding="utf-8"
    )

    assert "tile.openstreetmap.org" in contenu
    assert "basemaps.cartocdn.com" not in contenu
    assert ".dark-map-tiles" in contenu
    assert "L.control.layers" in contenu
    assert "Dakar-Plateau" in contenu
    assert "Yoff Mbenguéne" in contenu
    assert "COMMUNES" in contenu
    assert "const REGION" in contenu
    assert "const DEPARTEMENTS" in contenu
    assert "dashArray: '8 7'" in contenu
    assert "synchroniserCouchesZoom" in contenu
    assert "totauxDepartementsLayer" in contenu
    assert "totauxCommunesLayer" in contenu
    assert "pointsLayer" in contenu
    assert "ZOOM_COMMUNES = 12" in contenu
    assert "ZOOM_POINTS = 14" in contenu
    assert "cadrerRegion()" in contenu
    assert "legende-toggle" in contenu
    assert "@media (max-width: 600px)" in contenu
    assert "border-radius: 12px" in contenu
    assert "rgba(148, 163, 184, .16)" in contenu
    assert "AFFICHER_REMPLISSAGE ? 0.08 : 0" in contenu
    assert "Aucun quartier ou commune trouvé pour" in contenu
    assert "Plein écran" in contenu
    assert "requestFullscreen" in contenu
    assert "maps.google.com" not in contenu
    assert "markerClusterGroup" not in contenu
    assert "zone-total" in contenu


def test_carte_nutilise_pas_de_fond_externe_avec_une_cle_carto(tmp_path, monkeypatch):
    donnees = pd.read_csv(INCIDENTS).head(3)
    monkeypatch.setenv("CARTO_BASEMAP_API_KEY", "cle/test")
    contenu = visualization.carte(
        donnees,
        tmp_path / "carte-carto.html",
    ).read_text(encoding="utf-8")

    assert "basemaps.cartocdn.com" not in contenu
    assert "cle%2Ftest" not in contenu


def test_carte_peut_masquer_les_points_et_le_remplissage(tmp_path):
    contenu = visualization.carte(
        pd.read_csv(INCIDENTS).head(3),
        tmp_path / "carte-sans-remplissage.html",
        fond="Sombre",
        afficher_points=False,
        afficher_remplissage=False,
    ).read_text(encoding="utf-8")

    assert 'const FOND_INITIAL = "Sombre"' in contenu
    assert "const AFFICHER_POINTS = false" in contenu
    assert "const AFFICHER_REMPLISSAGE = false" in contenu


def test_bouton_reinitialiser_efface_les_filtres(presse_de_test):
    app = _ouvrir_demo()
    app.multiselect(key="filter_types").set_value(["vol"]).run()

    assert app.metric[0].value != "500"
    app.button(key="reset_filters").click().run()

    assert not app.exception
    assert app.metric[0].value == "500"
    assert app.multiselect(key="filter_departements").value == []
    assert app.multiselect(key="filter_communes").value == []
    assert app.multiselect(key="filter_quartiers").value == []
    assert app.multiselect(key="filter_types").value == []
    assert app.multiselect(key="filter_mois").value == []


def test_filtres_departement_et_commune_reduisent_les_resultats(presse_de_test):
    app = _ouvrir_demo()
    app.multiselect(key="filter_departements").set_value(
        ["Département de Guédiawaye"]
    ).run()

    communes = app.multiselect(key="filter_communes")
    assert set(communes.options) == {
        "Commune de Medina Gounass",
        "Commune de Wakhinane Nimzatt",
        "Commune de Sam Notaire",
        "Commune de Ndiarème Limamoulaye",
        "Commune du Golf Sud",
    }

    communes.set_value(["Commune de Sam Notaire"]).run()
    assert not app.exception
    assert 0 < int(app.metric[0].value) < 500


def test_veille_affiche_le_lieu_detecte_comme_non_verifie(presse_de_test):
    app = _ouvrir_demo()

    assert not app.exception
    textes = [element.value for element in app.caption]
    assert any("lieu détecté, non vérifié" in texte.lower() for texte in textes)
    assert any(
        "Commune de Yoff" in texte and "Yoff Mbenguéne" in texte
        for texte in textes
    )


def test_bouton_actualiser_la_veille_recharge_les_titres(presse_de_test):
    app = _ouvrir_demo()
    app.button(key="refresh_press_monitor").click().run()

    assert not app.exception
    assert app.link_button[0].label == "Signalement test : cambriolage à Dakar"


def test_filtres_sans_resultat_affichent_un_etat_vide(presse_de_test):
    donnees = pd.read_csv(INCIDENTS)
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

    app = _ouvrir_demo()
    app.multiselect(key="filter_quartiers").set_value([choix_vides[0]])
    app.multiselect(key="filter_types").set_value([choix_vides[1]])
    app.multiselect(key="filter_mois").set_value([choix_vides[2]])
    app.run()

    assert not app.exception
    assert app.metric[0].value == "0"
    assert "Aucun résultat" in app.html[0].value
    assert app.info
    assert len(app.echarts_chart) == 1


def test_veille_utilise_archive_sqlite_si_tous_les_flux_echouent(monkeypatch):
    import streamlit as st
    import database

    st.cache_data.clear()
    erreurs_completes = {
        source: "Indisponible" for source, _ in news_monitor.FLUX
    }
    monkeypatch.setattr(
        news_monitor,
        "collecter_veille",
        lambda: ([], erreurs_completes),
    )
    monkeypatch.setattr(
        database,
        "charger_veille_archivee",
        lambda limit=30: (
            [
                {
                    "title": "Titre archivé hors ligne",
                    "url": "https://example.test/archive",
                    "published_at": "2026-01-04T09:00:00+00:00",
                    "sources": [{"name": "Le Soleil", "url": "https://example.test/archive"}],
                    "commune_detectee": "Commune de Ngor",
                    "quartier_detectee": "Almadies",
                }
            ],
            "2026-01-04T10:00:00+00:00",
        ),
    )

    try:
        app = AppTest.from_file(str(APP), default_timeout=10).run()

        assert not app.exception
        assert any(
            "Tous les flux de presse sont indisponibles" in err.value
            for err in app.error
        )
        assert any(
            btn.label == "Titre archivé hors ligne" for btn in app.link_button
        )
        assert any(
            "archive locale sqlite" in cap.value.lower() for cap in app.caption
        )
    finally:
        st.cache_data.clear()


def test_veille_utilise_instantane_json_si_sqlite_vide_et_flux_echouent(
    monkeypatch,
):
    import streamlit as st
    import database

    st.cache_data.clear()
    erreurs_completes = {
        source: "Indisponible" for source, _ in news_monitor.FLUX
    }
    monkeypatch.setattr(
        news_monitor,
        "collecter_veille",
        lambda: ([], erreurs_completes),
    )
    monkeypatch.setattr(database, "enregistrer_veille", lambda *_args, **_kwargs: 0)
    monkeypatch.setattr(
        database,
        "charger_veille_archivee",
        lambda limit=30: ([], None),
    )
    monkeypatch.setattr(
        database,
        "charger_veille_json",
        lambda limit=30: (
            [
                {
                    "title": "Titre depuis l'instantané versionné",
                    "url": "https://example.test/instantane",
                    "published_at": "2026-01-05T09:00:00+00:00",
                    "sources": [
                        {
                            "name": "APS",
                            "url": "https://example.test/instantane",
                        }
                    ],
                    "commune_detectee": "Commune de Yoff",
                    "quartier_detectee": "Non renseigné",
                }
            ],
            "2026-01-05T10:00:00+00:00",
        ),
    )

    try:
        app = AppTest.from_file(str(APP), default_timeout=10).run()

        assert not app.exception
        assert any(
            btn.label == "Titre depuis l'instantané versionné"
            for btn in app.link_button
        )
        assert any(
            "instantané versionné" in cap.value.lower() for cap in app.caption
        )
    finally:
        st.cache_data.clear()

