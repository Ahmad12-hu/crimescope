from __future__ import annotations

import sys
from pathlib import Path
import tomllib

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import cleaning  # noqa: E402
import database  # noqa: E402
import news_monitor  # noqa: E402
import real_incidents  # noqa: E402
import visualization  # noqa: E402

APP = ROOT / "app.py"
INCIDENTS = ROOT / "data" / "incidents.csv"
FEUILLE_STYLE = ROOT / "assets" / "style.css"
CSS_APPLICATION = FEUILLE_STYLE.read_text(encoding="utf-8")
COULEUR_FOND = "#0B1220"


def _luminance_relative(couleur: str) -> float:
    rgb = [int(couleur[i : i + 2], 16) / 255 for i in (1, 3, 5)]

    def corriger(valeur: float) -> float:
        return valeur / 12.92 if valeur <= 0.04045 else ((valeur + 0.055) / 1.055) ** 2.4

    rouge, vert, bleu = (corriger(composante) for composante in rgb)
    return 0.2126 * rouge + 0.7152 * vert + 0.0722 * bleu


def _contraste(couleur_a: str, couleur_b: str) -> float:
    luminance_a = _luminance_relative(couleur_a)
    luminance_b = _luminance_relative(couleur_b)
    claire, foncee = max(luminance_a, luminance_b), min(luminance_a, luminance_b)
    return (claire + 0.05) / (foncee + 0.05)


def test_palette_des_types_cohérente_lisible_et_configurée_dans_streamlit():
    couleurs = list(visualization.COULEURS_TYPE.values())

    assert set(visualization.COULEURS_TYPE) == {
        "vol",
        "agression",
        "cambriolage",
        "accident",
        "vandalisme",
        "trafic",
        "incendie",
    }
    assert set(visualization.COULEURS_TYPE) == cleaning.TYPES_AUTORISES
    assert set(visualization.COULEURS_TYPE) == set(real_incidents.TYPES_AUTORISES)
    assert len(couleurs) == len(set(couleurs))
    for couleur in couleurs:
        assert _contraste(couleur, COULEUR_FOND) >= 4.5

    configuration = tomllib.loads(
        (ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8")
    )
    assert configuration["theme"]["chartCategoricalColors"] == couleurs


@pytest.fixture
def application_dashboard(monkeypatch, tmp_path):
    monkeypatch.setattr(
        news_monitor,
        "collecter_veille",
        lambda: ([], {}),
    )
    monkeypatch.setattr(
        database,
        "enregistrer_veille",
        lambda *_args, **_kwargs: 0,
    )
    app = AppTest.from_file(str(APP), default_timeout=10).run()
    app.radio(key="mode_donnees").set_value("Démonstration fictive").run()
    assert not app.exception
    return app


def test_graphiques_utilisent_un_theme_sombre_lisible_et_des_barres_arrondies(
    application_dashboard,
):
    app = application_dashboard
    assert len(app.echarts_chart) == 7

    for index, graphique in enumerate(app.echarts_chart):
        specification = graphique.spec
        assert specification["tooltip"]["backgroundColor"] == "#0F172A", index
        assert specification["tooltip"]["borderColor"] == "#475569", index
        assert specification["tooltip"]["textStyle"]["color"] == "#F1F5F9", index
        for axe in ("xAxis", "yAxis"):
            assert specification[axe]["axisLabel"]["color"] == "#CBD5E1", index
            assert specification[axe]["axisLine"]["lineStyle"]["color"] == "#475569", index

    graphique_types = app.echarts_chart[2].spec
    assert graphique_types["series"][0]["itemStyle"]["borderRadius"] == [4, 4, 0, 0]

    graphique_quartiers = app.echarts_chart[3].spec
    assert graphique_quartiers["series"][0]["itemStyle"]["borderRadius"] == [0, 4, 4, 0]

    graphique_unodc = app.echarts_chart[6].spec
    assert graphique_unodc["series"][0]["itemStyle"]["borderRadius"] == [0, 4, 4, 0]


def test_graphiques_avec_peu_de_donnees_restent_compacts_et_entiers(
    application_dashboard,
):
    app = application_dashboard

    for index in (0, 1, 2, 3, 4, 6):
        specification = app.echarts_chart[index].spec
        axe_valeurs = (
            specification["xAxis"]
            if specification["xAxis"]["type"] == "value"
            else specification["yAxis"]
        )
        assert axe_valeurs["minInterval"] == 1, index

    for index in (0, 1, 3, 6):
        assert app.echarts_chart[index].spec["series"][0]["barMaxWidth"] <= 22, index
    assert app.echarts_chart[2].spec["series"][0]["barMaxWidth"] <= 28
    assert "minInterval" not in app.echarts_chart[5].spec["yAxis"]


def test_graphique_des_heures_devient_une_courbe_avec_aire_et_24_points(
    application_dashboard,
):
    graphique = application_dashboard.echarts_chart[4].spec
    serie = graphique["series"][0]

    assert graphique["xAxis"]["data"] == [f"{heure:02d} h" for heure in range(24)]
    assert len(serie["data"]) == 24
    assert serie["type"] == "line"
    assert serie.get("smooth")
    assert serie["areaStyle"]
    assert serie["lineStyle"]["width"] >= 2
    assert serie["symbol"] == "circle"


def test_carte_charge_leaflet_avec_integrite_et_echappe_les_donnees_js(tmp_path):
    donnees = pd.read_csv(INCIDENTS).head(1).copy()
    donnees.loc[0, "quartier"] = "</script><script>alert(1)</script>"
    donnees.loc[0, "type"] = "vol & <test>"

    contenu = visualization.carte(donnees, tmp_path / "carte.html").read_text(
        encoding="utf-8"
    )

    assert "https://unpkg.com/leaflet@1.9.4/dist/leaflet.js" in contenu
    assert 'integrity="sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo="' in contenu
    assert (
        'integrity="sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY="' in contenu
    )
    assert contenu.count('crossorigin=""') >= 2
    assert "</script><script>alert(1)" not in contenu
    assert "<test>" not in contenu
    assert "\\u003c/script\\u003e" in contenu
    assert "vol \\u0026 \\u003ctest\\u003e" in contenu


def test_classements_affichent_nombre_et_pourcentage(application_dashboard):
    app = application_dashboard

    for index in (0, 1, 2, 3):
        points = app.echarts_chart[index].spec["series"][0]["data"]
        assert points, index
        for point in points:
            formatter = point.get("label", {}).get("formatter")
            assert formatter, (index, point)
            assert str(point["value"]) in formatter
            assert "%" in formatter

    points_unodc = app.echarts_chart[6].spec["series"][0]["data"]
    assert all(
        "formatter" not in point.get("label", {}) for point in points_unodc
    )


def test_bloc_sources_et_fraicheur_donnees_est_affiche(application_dashboard):
    textes_html = [element.value for element in application_dashboard.html]
    bloc = next(
        texte
        for texte in textes_html
        if "Source et fraîcheur des données" in texte
    )
    incidents = pd.read_csv(INCIDENTS)
    dates = pd.to_datetime(incidents["date"], utc=True).dt.tz_convert("Africa/Dakar")

    assert "DONNÉES FICTIVES" in bloc
    assert "500" in bloc
    assert f"{dates.min():%d/%m/%Y}" in bloc
    assert f"{dates.max():%d/%m/%Y}" in bloc
    assert "Veille presse" in bloc
    assert "NON VÉRIFIÉ" in bloc
    assert "UNODC" in bloc
    assert "2015" in bloc and "2016" in bloc
    assert "Aucun texte d’article n’est stocké" in bloc


def test_hierarchie_visuelle_des_panneaux_est_presente(application_dashboard):
    header = application_dashboard.html[0].value
    textes_markdown = [element.value for element in application_dashboard.markdown]

    # Les sélecteurs de style vivent dans assets/style.css ; le balisage des
    # panneaux reste bien présent dans le HTML rendu.
    assert ".cs-panel-entete" in CSS_APPLICATION
    assert ".cs-kpi--incidents" in CSS_APPLICATION
    assert "cs-panel-entete" in header
    assert "cs-kpi--incidents" in header
    assert any(
        "Communes les plus représentées" in texte for texte in textes_markdown
    )
    assert any(
        "Créneaux horaires les plus représentés" in texte
        for texte in textes_markdown
    )


def test_selection_graphique_devient_filtre_et_se_bascule():
    import chart_interactions

    etat = {
        "selection": {
            "selected": [
                {"series_index": 0, "data_type": "main", "data_indices": [2, 0]}
            ],
            "areas": [],
        }
    }
    libelles = ["vol", "agression", "cambriolage"]

    assert chart_interactions.valeurs_selectionnees(etat, libelles) == [
        "cambriolage",
        "vol",
    ]

    session = {"filter_types": []}
    chart_interactions.appliquer_selection_filtre(
        etat, libelles, session, "filter_types"
    )
    assert session["filter_types"] == ["cambriolage", "vol"]

    chart_interactions.appliquer_selection_filtre(
        etat, libelles, session, "filter_types"
    )
    assert session["filter_types"] == []

    etat_invalide = {
        "selection": {"selected": [{"data_indices": [9, -1]}], "areas": []}
    }
    assert chart_interactions.valeurs_selectionnees(etat_invalide, libelles) == []


def test_classements_permettent_de_filtrer_par_clic(application_dashboard):
    app = application_dashboard
    attendus = {
        0: "chart_communes",
        2: "chart_types",
        3: "chart_quartiers",
    }

    for index, prefixe in attendus.items():
        graphique = app.echarts_chart[index]
        serie = graphique.spec["series"][0]
        assert serie["selectedMode"] == "single", index
        assert graphique.proto.selection_activated is True, index
        assert graphique.key and graphique.key.startswith(prefixe), index

    graphique_unodc = app.echarts_chart[6]
    assert graphique_unodc.proto.selection_activated is False
    assert "selectedMode" not in graphique_unodc.spec["series"][0]

    assert any(
        "cliquez sur une barre" in element.value.lower()
        for element in app.caption
    )


def test_panneau_methode_et_limites_est_present(application_dashboard):
    app = application_dashboard
    etiquettes = [expander.label for expander in app.expander]
    assert "Méthode et limites" in etiquettes

    contenu = "\n".join(element.value for element in app.markdown).lower()
    for attendu in (
        "données fictives",
        "veille presse",
        "non vérifié",
        "aucun texte",
        "unodc",
        "2015",
        "2016",
        "osm",
        "prévision",
        "se recoupent",
    ):
        assert attendu in contenu


def test_graphiques_horaires_permettent_de_filtrer_par_clic(application_dashboard):
    app = application_dashboard

    for index, prefixe in ((1, "chart_heures_top"), (4, "chart_heures_24h")):
        graphique = app.echarts_chart[index]
        assert graphique.spec["series"][0]["selectedMode"] == "single", index
        assert graphique.proto.selection_activated is True, index
        assert graphique.key and graphique.key.startswith(prefixe), index


def test_filtre_horaire_et_resume_des_filtres_actifs(application_dashboard):
    app = application_dashboard
    heures = app.multiselect(key="filter_heures")
    assert heures.options == [f"{heure:02d} h" for heure in range(24)]

    heures.set_value(["08 h"]).run()
    assert not app.exception
    assert app.multiselect(key="filter_heures").value == ["08 h"]
    assert 0 < int(app.metric[0].value) < 500

    textes_html = "\n".join(element.value for element in app.html)
    assert "Filtres actifs" in textes_html
    assert "08 h" in textes_html

    app.button(key="reset_filters").click().run()
    assert not app.exception
    assert app.multiselect(key="filter_heures").value == []
    assert app.metric[0].value == "500"


def test_page_accueil_type_plateforme_et_tableau_de_bord_conserve(
    application_dashboard,
):
    app = application_dashboard
    contenus = [element.value for element in app.markdown]
    accueil = next(
        (
            contenu
            for contenu in contenus
            if "Catégories de risques" in contenu
            and "Couverture géographique" in contenu
        ),
        None,
    )
    assert accueil is not None
    assert "CrimeScope" in accueil
    assert "D-Risk" not in accueil
    assert "#2563EB" in accueil
    for attendu in (
        "Accueil",
        "Catégories de risques",
        "Couverture géographique",
        "Fonctionnalités",
        "Sources et niveaux de données",
        "Pensé pour le mobile",
        'id="tableau-de-bord"',
        'href="#tableau-de-bord"',
    ):
        assert attendu in accueil

    texte = accueil.lower()
    assert "données fictives" in texte
    assert "non vérifié" in texte
    assert "unodc" in texte
    assert "départements" in texte
    assert "communes" in texte
    assert "quartiers" in texte

    assert len(app.echarts_chart) == 7
    assert len(app.metric) == 1
    assert len(app.download_button) == 1
    assert len(app.warning) == 1


def test_apercu_accueil_utilise_un_svg_geographique_et_signale_les_donnees_fictives(
    application_dashboard,
):
    app = application_dashboard
    accueil = next(
        element.value
        for element in app.markdown
        if "Catégories de risques" in element.value
        and "Couverture géographique" in element.value
    )
    apercu = accueil.split('<div class="cs-map-preview"', 1)[1]

    assert '<svg class="cs-map-svg" viewBox="0 0 440 340"' in apercu
    assert '<path class="cs-map-contour" d="M' in apercu
    for classe in (
        "cs-map-dept--dakar",
        "cs-map-dept--guediawaye",
        "cs-map-dept--pikine",
        "cs-map-dept--keur-massar",
        "cs-map-dept--rufisque",
        "cs-map-marker--dakar",
        "cs-map-marker--guediawaye",
        "cs-map-marker--pikine",
        "cs-map-marker--keur-massar",
        "cs-map-marker--rufisque",
    ):
        assert classe in apercu
    for libelle in ("Dakar", "Guédiawaye", "Pikine", "Keur Massar", "Rufisque"):
        assert f">{libelle}</text>" in apercu
    assert 'style="left:' not in accueil
    assert 'style="top:' not in accueil
    assert "Données fictives" in apercu
    assert "données fictives" in apercu.split(">", 1)[0].lower()
    assert ".cs-map-preview { min-height: 300px; }" in accueil


def test_accueil_aligne_les_cadres_reduit_le_vide_et_remonte_scopia(
    application_dashboard,
):
    app = application_dashboard
    accueil = next(
        element.value
        for element in app.markdown
        if "Catégories de risques" in element.value
        and "Couverture géographique" in element.value
    )
    assert '[data-testid="stMainBlockContainer"]:has(.cs-site)' in accueil
    assert "padding-top: 3.75rem !important;" in accueil
    bloc_cadres = accueil.split(".cs-nav,", 1)[1].split("}", 1)[0]
    assert ".cs-hero {" in bloc_cadres
    for regle in (
        "width: 100%;",
        "border: 1px solid rgba(148, 163, 184, 0.22);",
        "border-radius: 20px;",
        "padding: 1rem 1.35rem;",
    ):
        assert regle in bloc_cadres
    assert "justify-content: space-between;" in accueil.split(
        ".cs-hero-copie {", 1
    )[1].split("}", 1)[0]
    contenus = "\n".join(element.value for element in app.markdown)
    assert (
        ".st-key-scopia_flottant:has(.st-key-scopia_flottant_ouvrir) {" in contenus
    )
    assert (
        "bottom: calc(5rem + env(safe-area-inset-bottom, 0px));" in contenus
    )


def test_layout_global_partage_sidebar_et_contenu_sans_superposition(
    application_dashboard,
):
    app = application_dashboard
    accueil = next(
        element.value
        for element in app.markdown
        if "Catégories de risques" in element.value
        and "Couverture géographique" in element.value
    )

    for variable in (
        "--cs-header-h: 60px;",
        "--cs-sidebar-w: 300px;",
        "--cs-sidebar-pad: 20px;",
        "--cs-page-pad: clamp(12px, 3vw, 48px);",
        "--cs-content-max: 1360px;",
        "--cs-sidebar-bg: #0f172a;",
    ):
        assert variable in accueil

    bloc_desktop = accueil.split("@media (min-width: 769px) {", 1)[1].split(
        "@media (max-width: 1279px)", 1
    )[0]
    assert "grid-template-columns: var(--cs-sidebar-w) minmax(0, 1fr);" in bloc_desktop
    assert '> [data-testid="stSidebar"]' in bloc_desktop
    assert "grid-column: 1;" in bloc_desktop
    assert '> div:has(> [data-testid="stMain"])' in bloc_desktop
    assert "grid-column: 2;" in bloc_desktop
    assert "overflow-y: auto !important;" in bloc_desktop
    assert "overflow-x: clip !important;" in bloc_desktop
    # La Sidebar reste dans la grille desktop et ne recouvre plus le contenu.
    assert "position: fixed !important;" not in bloc_desktop

    bloc_mobile = accueil.split("@media (max-width: 768px) {", 1)[1].split(
        "@media (max-width: 600px)", 1
    )[0]
    assert "position: fixed !important;" in bloc_mobile
    assert "width: min(86vw, 300px) !important;" in bloc_mobile
    assert 'body:has([data-testid="stSidebar"][data-collapsed="false"])' in bloc_mobile
    assert "pointer-events: none;" in bloc_mobile

    assert "margin: 0 0 0 -30px" not in accueil
    bloc_logo_sidebar = accueil.split('[data-testid="stSidebarLogo"] {', 1)[1].split(
        "}", 1
    )[0]
    assert "width: 100% !important;" in bloc_logo_sidebar
    assert "margin: 0 !important;" in bloc_logo_sidebar
    assert "object-view-box: inset(33% 15% 33% 15%);" in accueil

    bloc_bouton_replier = accueil.split(
        '[data-testid="stSidebarCollapseButton"] button {', 1
    )[1].split("}", 1)[0]
    assert "width: 34px !important;" in bloc_bouton_replier
    assert "height: 34px !important;" in bloc_bouton_replier
    assert "margin: 0 !important;" in bloc_bouton_replier

    bloc_contenu_sidebar = accueil.split(
        '[data-testid="stSidebarUserContent"] {', 1
    )[1].split("}", 1)[0]
    assert "overflow-y: auto !important;" in bloc_contenu_sidebar
    assert "overflow-x: hidden !important;" in bloc_contenu_sidebar


def test_filtres_et_textes_unodc_sont_en_francais(application_dashboard):
    app = application_dashboard

    assert len(app.multiselect) == 6
    assert all(
        filtre.proto.placeholder == "Choisir des options"
        for filtre in app.multiselect
    )

    tableau_unodc = app.dataframe[0].value
    assert set(tableau_unodc["Pays"]) == {"Sénégal"}
    assert set(tableau_unodc["Unité"]) == {"Nombre de cas"}
    categories_tableau = " ".join(tableau_unodc["Catégorie UNODC"])
    for texte_anglais in ("Sexual violence", "Rape", "Robbery", "Kidnapping"):
        assert texte_anglais not in categories_tableau

    categories_graphique = " ".join(
        app.echarts_chart[6].spec["yAxis"]["data"]
    )
    for texte_anglais in ("Sexual violence", "Rape", "Robbery", "Kidnapping"):
        assert texte_anglais not in categories_graphique
    assert "Vol avec violence" in categories_graphique
    assert "Violence sexuelle : viol" in categories_graphique

    textes_html = "\n".join(element.value for element in app.html)
    textes_captions = "\n".join(element.value for element in app.caption)
    assert "Crime Trends Survey" not in textes_html
    assert "Crime Trends Survey" not in textes_captions
    assert "enquête sur les tendances de la criminalité" in textes_html
    assert "enquête sur les tendances de la criminalité" in textes_captions


def test_rapport_pdf_traduit_les_libelles_unodc(monkeypatch):
    import pdf_report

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
    prevision = [
        (f"{heure:02d}–{heure + 4:02d} h", 0.1) for heure in range(0, 24, 4)
    ]
    unodc = pd.DataFrame(
        {
            "category": ["Robbery"],
            "year": [2015],
            "unitofmeasurement": ["Counts"],
            "value": [2503],
        }
    )

    pdf_report.generer_rapport_pdf(donnees, prevision, {}, unodc)

    elements_unodc = dict(tableaux)["Catégorie (année)"]
    assert elements_unodc == [("Vol avec violence (2015)", "2503 Nombre de cas")]


def test_classements_horizontaux_inversent_ordre_et_reservent_les_etiquettes(
    application_dashboard,
):
    app = application_dashboard

    for index in (0, 1, 3, 6):
        specification = app.echarts_chart[index].spec
        assert specification["yAxis"]["inverse"] is True, index
        assert specification["grid"]["right"] >= 88, index
        if index in (0, 1, 3):
            valeurs = [
                point["value"]
                for point in specification["series"][0]["data"]
            ]
            assert valeurs == sorted(valeurs, reverse=True), index


def test_clic_premiere_barre_commune_filtre_la_bonne_commune_apres_inversion(
    application_dashboard,
):
    import chart_interactions

    graphique = application_dashboard.echarts_chart[0].spec
    categories_axe = graphique["yAxis"]["data"]
    points = graphique["series"][0]["data"]
    noms_complets = [point["name"] for point in points]

    assert graphique["yAxis"]["inverse"] is True
    assert points[0]["value"] == max(point["value"] for point in points)

    from collections import Counter

    from osm_geography import charger_geographie, commune_contenant

    geographie = charger_geographie()
    incidents = pd.read_csv(INCIDENTS)
    comptes = Counter(
        commune_contenant(float(row.latitude), float(row.longitude), geographie).nom
        for row in incidents.itertuples(index=False)
    )
    commune_attendue = sorted(
        comptes.items(), key=lambda item: (-item[1], item[0])
    )[0][0]
    assert noms_complets[0] == commune_attendue
    libelle_court = commune_attendue
    for prefixe in ("Commune de ", "Commune du ", "Commune d’", "Commune d'"):
        if libelle_court.startswith(prefixe):
            libelle_court = libelle_court[len(prefixe):]
            break
    assert categories_axe[0] == libelle_court
    assert noms_complets[0] != noms_complets[1]

    session = {"filter_communes": []}
    etat = {
        "selection": {
            "selected": [{"series_index": 0, "data_indices": [0]}],
            "areas": [],
        }
    }
    chart_interactions.appliquer_selection_filtre(
        etat, noms_complets, session, "filter_communes"
    )
    assert session["filter_communes"] == [noms_complets[0]]
