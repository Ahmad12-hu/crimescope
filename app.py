"""CrimeScope en ligne (app.py). Lancement : streamlit run app.py"""
from __future__ import annotations

import base64
import hashlib
import html
import logging
import math
import os
import re
import sys
import tempfile
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "assets"
LOGO_ICONE = ASSETS / "logo_icone.png"
LOGO_FAVICON = ASSETS / "favicon.png"
LOGO_HORIZONTAL = ASSETS / "logo_crimescope.png"
LOGO_ENTETE_DATA_URI = "data:image/svg+xml;base64," + base64.b64encode(
    (ASSETS / "logo_entete.svg").read_bytes()
).decode("ascii")
LOGO_FAVICON_DATA_URI = "data:image/png;base64," + base64.b64encode(
    LOGO_FAVICON.read_bytes()
).decode("ascii")
LOGO_ICONE_DATA_URI = "data:image/png;base64," + base64.b64encode(
    LOGO_ICONE.read_bytes()
).decode("ascii")
sys.path.insert(0, str(ROOT / "src"))

from analysis import compter_par  # noqa: E402
from chart_interactions import appliquer_selection_filtre  # noqa: E402
from cleaning import nettoyer  # noqa: E402
from coastline import charger_masque_terre  # noqa: E402
from news_monitor import FLUX, ArticlePresse, collecter_veille  # noqa: E402
from osm_geography import charger_geographie, commune_contenant  # noqa: E402
from pdf_report import generer_rapport_pdf  # noqa: E402
from prediction import prevoir_par_creneau  # noqa: E402
from shapely.ops import unary_union  # noqa: E402
import scopia  # noqa: E402
import world_intel  # noqa: E402
from real_incidents import (  # noqa: E402
    calculer_couverture_communes,
    preparer_incidents_reels,
    valider_incidents_reels,
)
from url_security import url_https_publique  # noqa: E402
from visualization import COULEURS_TYPE, carte  # noqa: E402

FICHIER = ROOT / "data" / "incidents.csv"
FICHIER_REELS = Path(
    os.environ.get(
        "CRIMESCOPE_INCIDENTS_REELS",
        str(ROOT / "data" / "incidents_reels.csv"),
    )
)
FICHIER_UNODC = ROOT / "data" / "unodc_senegal_violent_offences.csv"
FICHIER_ANSD = ROOT / "data" / "ansd_dakar_bnsp_2023_2024.csv"
MODE_REEL = "Données réelles"
MODE_DEMO = "Démonstration fictive"
SEUIL_PEU_DONNEES = 10
COULEUR_ACCENT = "#2563EB"
COULEUR_AXE = "#CBD5E1"
COULEUR_TEXTE_GRAPHIQUE = "#F1F5F9"
COULEUR_GRILLE = "rgba(148, 163, 184, 0.24)"
COULEUR_BORDURE_GRAPHIQUE = "#475569"
COULEUR_FOND_INFOBULLE = "#0F172A"
POLICE_GRAPHIQUE = "'Plus Jakarta Sans', 'Inter', system-ui, -apple-system, sans-serif"
TAILLE_AXE_GRAPHIQUE = 12
TAILLE_LABEL_GRAPHIQUE = 12
SECONDES_PAR_JOUR = 86_400
PLACEHOLDER_FILTRES = "Choisir des options"
NOMS_MOIS_FR = (
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
)

PAYS_UNODC_FR = {"Senegal": "Sénégal"}
UNITES_UNODC_FR = {"Counts": "Nombre de cas"}
CATEGORIES_UNODC_FR = {
    "Sexual violence": "Violence sexuelle",
    "Sexual violence: Other acts of sexual violence": (
        "Violence sexuelle : autres actes de violence sexuelle"
    ),
    "Sexual violence: Rape": "Violence sexuelle : viol",
    "Sexual violence: Sexual assault": "Violence sexuelle : agression sexuelle",
    "Kidnapping": "Enlèvement",
    "Robbery": "Vol avec violence",
}


@st.cache_data
def charger() -> pd.DataFrame:
    """Charge et nettoie les incidents fictifs, ajoute l'heure et le mois de Dakar."""
    df = nettoyer(FICHIER)
    geographie = charger_geographie()
    communes = [
        commune_contenant(float(ligne.latitude), float(ligne.longitude), geographie)
        for ligne in df.itertuples(index=False)
    ]
    if any(commune is None for commune in communes):
        raise ValueError(
            "Un incident fictif nettoyé ne se rattache à aucune commune OSM."
        )
    communes_resolues = [commune for commune in communes if commune is not None]
    departements_par_id = {
        departement.osm_id: departement.nom
        for departement in geographie.departements
    }
    df["commune"] = [commune.nom for commune in communes_resolues]
    df["departement"] = [
        departements_par_id[commune.departement_id]
        for commune in communes_resolues
    ]
    dates = pd.to_datetime(df["date"], utc=True).dt.tz_convert("Africa/Dakar")
    df["heure"] = dates.dt.strftime("%H h")
    df["mois"] = dates.dt.strftime("%Y-%m")
    return df


@st.cache_data
def charger_statistiques_unodc() -> pd.DataFrame:
    """Charge l’instantané public agrégé de l’UNODC pour le Sénégal."""
    return pd.read_csv(FICHIER_UNODC)


@st.cache_data
def charger_statistiques_ansd() -> pd.DataFrame:
    """Charge l’extrait public ANSD sur les interventions de la BNSP à Dakar."""
    return pd.read_csv(FICHIER_ANSD)


def charger_reels() -> tuple[pd.DataFrame, list[str], list[int]]:
    """Charge, valide et prépare les incidents réels sourcés."""
    geographie = charger_geographie()
    resultat = valider_incidents_reels(FICHIER_REELS, geographie)
    donnees = preparer_incidents_reels(resultat.donnees, geographie)
    return donnees, list(resultat.erreurs), list(resultat.doublons)


@st.cache_data(ttl=SECONDES_PAR_JOUR, refresh_mode="background")
def charger_veille_presse() -> tuple[list[ArticlePresse], dict[str, str], str]:
    """Met en cache les titres de presse et rafraîchit en arrière-plan."""
    articles, erreurs = collecter_veille()
    return articles, erreurs, datetime.now(timezone.utc).isoformat()


def carte_html(
    df: pd.DataFrame,
    fond: str = "Clair",
    afficher_points: bool = True,
    afficher_remplissage: bool = True,
    fictif: bool = True,
) -> str:
    with tempfile.TemporaryDirectory() as dossier:
        chemin = carte(
            df,
            Path(dossier) / "carte.html",
            fond=fond,
            afficher_points=afficher_points,
            afficher_remplissage=afficher_remplissage,
            fictif=fictif,
        )
        return chemin.read_text(encoding="utf-8")


def cle_graphique_interactif(
    nom: str,
    filtres: tuple[list[str], ...],
) -> str:
    """Construit une clé de graphique qui se réinitialise quand un filtre change."""
    empreinte = hashlib.sha1(repr(filtres).encode("utf-8")).hexdigest()[:8]
    return f"{nom}_{empreinte}"


def callback_filtre_graphique(
    cle_graphique: str,
    libelles: list[str],
    cle_filtre: str,
):
    """Crée le callback qui applique la barre cliquée au filtre correspondant."""
    libelles_figes = tuple(libelles)

    def callback() -> None:
        appliquer_selection_filtre(
            st.session_state.get(cle_graphique),
            libelles_figes,
            st.session_state,
            cle_filtre,
        )

    return callback


def meilleure_valeur(df: pd.DataFrame, colonne: str) -> tuple[str, int]:
    """Renvoie la catégorie la plus fréquente et son compte."""
    valeurs = compter_par(df, colonne)
    return valeurs[0] if valeurs else ("—", 0)


def tableau_heures(df: pd.DataFrame) -> list[tuple[str, int]]:
    """Renvoie les 24 heures locales, y compris celles sans incident."""
    comptes = dict(compter_par(df, "heure")) if not df.empty else {}
    return [
        (f"{heure:02d} h", comptes.get(f"{heure:02d} h", 0))
        for heure in range(24)
    ]


def _style_axe_categories(rotation: int = 0) -> dict:
    return {
        "type": "category",
        "data": [],
        "axisLabel": {
            "interval": 0,
            "rotate": rotation,
            "color": COULEUR_AXE,
            "fontSize": TAILLE_AXE_GRAPHIQUE,
            "fontFamily": POLICE_GRAPHIQUE,
        },
        "axisLine": {"lineStyle": {"color": COULEUR_BORDURE_GRAPHIQUE}},
        "axisTick": {"show": False},
    }


def formater_mois(valeur: str) -> str:
    """Affiche un mois ISO « 2025-04 » en français : « avril 2025 »."""
    morceaux = str(valeur).split("-")
    if len(morceaux) == 2 and all(morceau.isdigit() for morceau in morceaux):
        annee, mois = int(morceaux[0]), int(morceaux[1])
        if 1 <= mois <= 12:
            return f"{NOMS_MOIS_FR[mois - 1]} {annee}"
    return str(valeur)


def _largeur_max_barre(nombre_categories: int, horizontal: bool) -> int:
    """Réduit l'épaisseur des barres quand le graphique contient peu de données."""
    if horizontal:
        return 18 if nombre_categories <= 5 else 22
    return 24 if nombre_categories <= 5 else 28


def _hauteur_barres(nombre_categories: int, horizontal: bool) -> int:
    """Adapte la hauteur au nombre de barres pour éviter les grands vides."""
    if horizontal:
        return max(190, min(420, 88 + 34 * max(nombre_categories, 1)))
    return max(230, min(390, 170 + 26 * max(nombre_categories, 1)))


def _style_axe_valeurs(entiers: bool = True) -> dict:
    axe = {
        "type": "value",
        "min": 0,
        "axisLabel": {
            "color": COULEUR_AXE,
            "fontSize": TAILLE_AXE_GRAPHIQUE,
            "fontFamily": POLICE_GRAPHIQUE,
        },
        "axisLine": {"show": False, "lineStyle": {"color": COULEUR_BORDURE_GRAPHIQUE}},
        "splitLine": {"lineStyle": {"color": COULEUR_GRILLE, "type": "dashed"}},
    }
    if entiers:
        axe["minInterval"] = 1
    return axe


def _style_infobulle(trigger: str = "axis") -> dict:
    return {
        "trigger": trigger,
        "axisPointer": {"type": "shadow"},
        "backgroundColor": COULEUR_FOND_INFOBULLE,
        "borderColor": COULEUR_BORDURE_GRAPHIQUE,
        "borderWidth": 1,
        "textStyle": {
            "color": COULEUR_TEXTE_GRAPHIQUE,
            "fontSize": 13,
            "fontFamily": POLICE_GRAPHIQUE,
        },
        "confine": True,
    }


def _nom_court_commune(libelle: str) -> str:
    for prefixe in ("Commune de ", "Commune du ", "Commune d’", "Commune d'"):
        if libelle.startswith(prefixe):
            return libelle[len(prefixe):]
    return libelle


def options_barres(
    items: list[tuple[str, int]],
    *,
    libelles_axe: list[str] | None = None,
    horizontal: bool = False,
    couleurs_type: bool = False,
    rotation: int = 0,
    afficher_valeurs: bool = True,
    pourcentages: bool = False,
    total: int | None = None,
    selectionnable: bool = False,
) -> dict:
    """Construit une option ECharts cohérente avec le thème et la carte."""
    categories = (
        libelles_axe
        if libelles_axe is not None
        else [libelle for libelle, _ in items]
    )
    arrondi = [0, 4, 4, 0] if horizontal else [4, 4, 0, 0]
    base = int(total) if total is not None else sum(int(compte) for _, compte in items)
    position = "right" if horizontal else "top"
    donnees = []
    maximum = 0
    for libelle, compte in items:
        maximum = max(maximum, int(compte))
        point = {"name": libelle, "value": int(compte)}
        if couleurs_type:
            point["itemStyle"] = {
                "color": COULEURS_TYPE.get(libelle, COULEUR_ACCENT),
                "borderRadius": arrondi,
            }
        if pourcentages:
            part = (int(compte) / base * 100) if base else 0.0
            pourcentage = f"{part:.1f}".replace(".", ",")
            point["label"] = {
                "show": True,
                "position": position,
                "color": COULEUR_TEXTE_GRAPHIQUE,
                "fontSize": TAILLE_LABEL_GRAPHIQUE,
                "fontFamily": POLICE_GRAPHIQUE,
                "formatter": f"{int(compte)} · {pourcentage} %",
            }
        donnees.append(point)

    axe_categories = _style_axe_categories(rotation)
    axe_categories["data"] = categories
    if horizontal:
        axe_categories["inverse"] = True
    axe_valeurs = _style_axe_valeurs()
    if 0 < maximum <= 6:
        axe_valeurs.update({"max": maximum, "interval": 1})
    serie = {
        "name": "Incidents",
        "type": "bar",
        "data": donnees,
        "barMaxWidth": _largeur_max_barre(len(items), horizontal),
        "itemStyle": {"color": COULEUR_ACCENT, "borderRadius": arrondi},
        "emphasis": {"itemStyle": {"opacity": 0.88}},
        "label": {
            "show": afficher_valeurs,
            "position": position,
            "color": COULEUR_TEXTE_GRAPHIQUE,
            "fontSize": TAILLE_LABEL_GRAPHIQUE,
            "fontFamily": POLICE_GRAPHIQUE,
        },
    }
    if selectionnable:
        serie["selectedMode"] = "single"
        serie["select"] = {
            "itemStyle": {
                "borderColor": "#F8FAFC",
                "borderWidth": 2,
                "opacity": 1,
            }
        }
        serie["emphasis"]["itemStyle"]["opacity"] = 1
    grille = {"left": 24, "right": 24, "top": 28, "bottom": 24, "containLabel": True}
    if horizontal:
        grille.update({"right": 88, "top": 16, "bottom": 16})
    return {
        "tooltip": _style_infobulle("axis"),
        "grid": grille,
        "xAxis": axe_valeurs if horizontal else axe_categories,
        "yAxis": axe_categories if horizontal else axe_valeurs,
        "series": [serie],
        "animationDuration": 450,
    }


def options_heures(
    items: list[tuple[str, int]],
    *,
    selectionnable: bool = False,
) -> dict:
    """Construit la courbe horaire avec une aire discrète et 24 points."""
    axe_categories = _style_axe_categories()
    axe_categories["data"] = [libelle for libelle, _ in items]
    axe_categories["axisLabel"]["fontSize"] = 11
    axe_valeurs = _style_axe_valeurs(entiers=True)
    serie = {
        "name": "Incidents",
        "type": "line",
        "data": [int(valeur) for _, valeur in items],
        "smooth": 0.35,
        "symbol": "circle",
        "symbolSize": 5,
        "showSymbol": True,
        "lineStyle": {"width": 2.5, "color": COULEUR_ACCENT},
        "itemStyle": {
            "color": COULEUR_ACCENT,
            "borderColor": "#0B1220",
            "borderWidth": 2,
        },
        "areaStyle": {
            "color": {
                "type": "linear",
                "x": 0,
                "y": 0,
                "x2": 0,
                "y2": 1,
                "colorStops": [
                    {"offset": 0, "color": "rgba(37, 99, 235, 0.32)"},
                    {"offset": 1, "color": "rgba(37, 99, 235, 0.02)"},
                ],
            }
        },
        "emphasis": {"focus": "series"},
    }
    if selectionnable:
        serie["selectedMode"] = "single"
        serie["select"] = {
            "itemStyle": {
                "borderColor": "#F8FAFC",
                "borderWidth": 3,
            }
        }
    return {
        "tooltip": {
            **_style_infobulle("axis"),
            "axisPointer": {"type": "line"},
            "formatter": "{b}<br/>{a} : {c} incident(s)",
        },
        "grid": {"left": 32, "right": 24, "top": 28, "bottom": 24, "containLabel": True},
        "xAxis": axe_categories,
        "yAxis": axe_valeurs,
        "series": [serie],
        "animationDuration": 450,
    }


def options_prevision(items: list[tuple[str, float]]) -> dict:
    """Construit le graphique des fréquences moyennes projetées par créneau."""
    axe_categories = _style_axe_categories()
    axe_categories["data"] = [libelle for libelle, _ in items]
    axe_valeurs = _style_axe_valeurs(entiers=False)
    axe_valeurs["name"] = "Moyenne / jour"
    axe_valeurs["nameTextStyle"] = {
        "color": COULEUR_AXE,
        "fontSize": 12,
        "fontFamily": POLICE_GRAPHIQUE,
    }
    return {
        "tooltip": _style_infobulle("axis"),
        "grid": {"left": 40, "right": 24, "top": 32, "bottom": 28, "containLabel": True},
        "xAxis": axe_categories,
        "yAxis": axe_valeurs,
        "series": [
            {
                "name": "Moyenne / jour",
                "type": "bar",
                "data": [valeur for _, valeur in items],
                "barMaxWidth": _largeur_max_barre(len(items), horizontal=False),
                "itemStyle": {"color": COULEUR_ACCENT, "borderRadius": [4, 4, 0, 0]},
                "emphasis": {"itemStyle": {"opacity": 0.88}},
                "label": {
                    "show": True,
                    "position": "top",
                    "formatter": "{c}",
                    "color": COULEUR_TEXTE_GRAPHIQUE,
                    "fontSize": TAILLE_LABEL_GRAPHIQUE,
                    "fontFamily": POLICE_GRAPHIQUE,
                },
            }
        ],
        "animationDuration": 450,
    }


STYLE_PAGE_ACCUEIL = """
<style>
  :root {
    --cs-header-h: 60px;
    --cs-sidebar-w: 300px;
    --cs-sidebar-pad: 20px;
    --cs-page-pad: clamp(12px, 3vw, 48px);
    --cs-content-max: 1360px;
    --cs-sidebar-bg: #0f172a;
  }
  html, body,
  [data-testid="stAppViewContainer"],
  [data-testid="stMain"],
  [data-testid="stMainBlockContainer"] {
    overflow-x: clip !important;
  }
  [data-testid="stAppViewContainer"] {
    max-width: 100% !important;
  }
  [data-testid="stMain"] {
    width: 100% !important;
    max-width: 100% !important;
  }
  [data-testid="stMainBlockContainer"] {
    width: 100% !important;
    max-width: var(--cs-content-max) !important;
    margin-inline: auto !important;
    padding-left: var(--cs-page-pad) !important;
    padding-right: var(--cs-page-pad) !important;
    padding-bottom: 2.5rem !important;
    box-sizing: border-box !important;
  }
  [data-testid="stMainBlockContainer"]:has(.cs-site) {
    padding-top: 3.75rem !important;
  }
  [data-testid="stHeader"] {
    height: var(--cs-header-h) !important;
    min-height: var(--cs-header-h) !important;
    background: rgba(11, 18, 32, 0.94) !important;
    border-bottom: 1px solid rgba(148, 163, 184, 0.14) !important;
    backdrop-filter: blur(12px);
    z-index: 999990 !important;
  }
  [data-testid="stHeader"] [data-testid="stToolbar"] {
    width: 100% !important;
    height: var(--cs-header-h) !important;
  }
  [data-testid="stHeader"] [data-testid="stToolbar"] > div {
    width: 100% !important;
    max-width: var(--cs-content-max) !important;
    margin-inline: auto !important;
    padding-inline: var(--cs-page-pad) !important;
    box-sizing: border-box !important;
    align-items: center !important;
  }
  [data-testid="stHeader"] [data-testid="stToolbar"] > div > div:first-child {
    margin-left: 0 !important;
  }
  [data-testid="stHeader"] [data-testid="stToolbar"] > div > div:last-child {
    margin-left: auto !important;
    margin-right: 0 !important;
  }
  [data-testid="stHeaderLogoContainer"] {
    margin: 0 !important;
  }
  [data-testid="stHeaderLogoContainer"] + div {
    margin-left: 8px !important;
  }
  [data-testid="stHeaderLogo"] {
    display: block !important;
    width: 132px !important;
    max-width: 132px !important;
    height: 34px !important;
    margin: 0 !important;
    object-fit: contain;
    mix-blend-mode: lighten;
    background: transparent !important;
  }
  [data-testid="stExpandSidebarButton"] {
    display: inline-flex !important;
    align-items: center !important;
    justify-content: center !important;
    width: 34px !important;
    height: 34px !important;
    border: 1px solid rgba(148, 163, 184, 0.22) !important;
    border-radius: 10px !important;
    background: rgba(30, 41, 59, 0.65) !important;
    color: #cbd5e1 !important;
  }
  [data-testid="stExpandSidebarButton"]:hover,
  [data-testid="stExpandSidebarButton"]:focus-visible {
    border-color: rgba(96, 165, 250, 0.55) !important;
    background: rgba(37, 99, 235, 0.2) !important;
    color: #f8fafc !important;
  }
  @supports (object-view-box: inset(0)) {
    [data-testid="stHeaderLogo"] {
      object-view-box: inset(33% 15% 33% 15%);
      object-fit: contain;
      object-position: left center;
    }
  }
  [data-testid="stSidebar"] {
    overflow: hidden !important;
    background: var(--cs-sidebar-bg) !important;
  }
  [data-testid="stSidebar"][data-collapsed="false"] {
    border-right: 1px solid rgba(148, 163, 184, 0.14) !important;
  }
  [data-testid="stSidebarContent"] {
    display: flex !important;
    flex-direction: column !important;
    width: 100% !important;
    height: 100% !important;
    max-height: 100dvh !important;
    margin: 0 !important;
    padding: 0 var(--cs-sidebar-pad) !important;
    gap: 0 !important;
    overflow: hidden !important;
    box-sizing: border-box !important;
    scrollbar-gutter: auto !important;
  }
  [data-testid="stSidebarHeader"] {
    flex: 0 0 var(--cs-header-h) !important;
    display: flex !important;
    align-items: center !important;
    justify-content: space-between !important;
    width: 100% !important;
    height: var(--cs-header-h) !important;
    min-height: var(--cs-header-h) !important;
    margin: 0 !important;
    padding: 0 !important;
    background: var(--cs-sidebar-bg) !important;
    border-bottom: 1px solid rgba(148, 163, 184, 0.14) !important;
    box-sizing: border-box !important;
  }
  [data-testid="stSidebarHeader"] > div:first-child {
    flex: 1 1 auto !important;
    width: auto !important;
    min-width: 0 !important;
    overflow: hidden !important;
  }
  [data-testid="stSidebarUserContent"] {
    flex: 1 1 auto !important;
    width: 100% !important;
    max-width: 100% !important;
    min-height: 0 !important;
    margin: 0 !important;
    padding: 1rem 0 2rem !important;
    overflow-y: auto !important;
    overflow-x: hidden !important;
    overscroll-behavior: contain;
    -webkit-overflow-scrolling: touch;
    box-sizing: border-box !important;
    scrollbar-width: thin;
    scrollbar-color: rgba(148, 163, 184, 0.35) transparent;
  }
  [data-testid="stSidebar"] h2 {
    margin: 0 0 0.65rem !important;
    padding: 0 !important;
    color: #93c5fd;
    font-size: 0.78rem;
    font-weight: 750;
    letter-spacing: 0.1em;
    line-height: 1.3;
    text-transform: uppercase;
  }
  [data-testid="stSidebar"] hr {
    margin: 1.2rem 0 !important;
    border: 0 !important;
    border-top: 1px solid rgba(148, 163, 184, 0.16) !important;
  }
  [data-testid="stSidebar"] [data-testid="stCaptionContainer"],
  [data-testid="stSidebar"] [data-testid="stCaptionContainer"] p {
    color: #cbd5e1 !important;
    opacity: 1 !important;
  }
  [data-testid="stSidebar"] button:focus-visible,
  [data-testid="stSidebar"] input:focus-visible,
  [data-testid="stSidebar"] [role="combobox"]:focus-visible {
    outline: 2px solid #60a5fa !important;
    outline-offset: 2px;
  }
  [data-testid="stSidebarLogo"] {
    display: block !important;
    flex: 1 1 auto !important;
    width: 100% !important;
    min-width: 0 !important;
    max-width: 100% !important;
    height: 52px !important;
    margin: 0 !important;
    align-self: center !important;
    object-fit: cover;
    object-position: center;
    mix-blend-mode: lighten;
    background: transparent !important;
    pointer-events: none !important;
  }
  @supports (object-view-box: inset(0)) {
    [data-testid="stSidebarLogo"] {
      object-view-box: inset(33% 15% 33% 15%);
      object-fit: contain;
      object-position: left center;
    }
  }
  [data-testid="stSidebarCollapseButton"] {
    flex: 0 0 auto !important;
    width: 34px !important;
    min-width: 34px !important;
    margin: 0 0 0 8px !important;
    visibility: visible !important;
    opacity: 1 !important;
  }
  [data-testid="stSidebarCollapseButton"] button {
    display: inline-flex !important;
    align-items: center !important;
    justify-content: center !important;
    width: 34px !important;
    height: 34px !important;
    margin: 0 !important;
    border: 1px solid rgba(148, 163, 184, 0.2) !important;
    border-radius: 10px !important;
    background: rgba(30, 41, 59, 0.55) !important;
    color: #cbd5e1 !important;
    visibility: visible !important;
    opacity: 1 !important;
  }
  [data-testid="stSidebarCollapseButton"] button:hover,
  [data-testid="stSidebarCollapseButton"] button:focus-visible {
    border-color: rgba(96, 165, 250, 0.55) !important;
    background: rgba(37, 99, 235, 0.2) !important;
    color: #f8fafc !important;
  }
  [data-testid="stSidebarResizeHandle"] { display: none !important; }
  @media (min-width: 769px) {
    [data-testid="stAppViewContainer"] {
      display: grid !important;
      grid-template-columns: minmax(0, 1fr);
      grid-template-rows: minmax(0, 1fr);
      width: 100% !important;
      height: 100dvh !important;
      max-height: 100dvh !important;
      overflow: hidden !important;
    }
    [data-testid="stAppViewContainer"]:has(> [data-testid="stSidebar"][data-collapsed="false"]) {
      grid-template-columns: var(--cs-sidebar-w) minmax(0, 1fr);
    }
    [data-testid="stAppViewContainer"] > [data-testid="stSidebar"] {
      grid-column: 1;
      grid-row: 1;
      position: relative !important;
      inset: auto !important;
      width: 100% !important;
      min-width: 0 !important;
      max-width: none !important;
      height: 100% !important;
      max-height: 100dvh !important;
      transform: none !important;
      transition: none !important;
      z-index: 30 !important;
    }
    [data-testid="stAppViewContainer"] > [data-testid="stSidebar"][data-collapsed="true"] {
      display: none !important;
    }
    [data-testid="stAppViewContainer"] > div:has(> [data-testid="stMain"]) {
      grid-column: 1 / -1;
      grid-row: 1;
      position: relative !important;
      inset: auto !important;
      width: 100% !important;
      min-width: 0 !important;
      height: 100% !important;
      max-height: 100dvh !important;
      overflow: hidden !important;
    }
    [data-testid="stAppViewContainer"]:has(> [data-testid="stSidebar"][data-collapsed="false"]) > div:has(> [data-testid="stMain"]) {
      grid-column: 2;
    }
    [data-testid="stAppViewContainer"] > div:has(> [data-testid="stMain"]) > [data-testid="stMain"] {
      height: 100% !important;
      overflow-y: auto !important;
      overflow-x: clip !important;
    }
    [data-testid="stAppViewContainer"] > div:has(> [data-testid="stMain"]) > [data-testid="stHeader"] {
      position: absolute !important;
      top: 0 !important;
      left: 0 !important;
      right: 0 !important;
      width: 100% !important;
    }
  }
  @media (max-width: 1279px) {
    :root { --cs-sidebar-w: 272px; }
  }
  @media (max-width: 1024px) {
    :root { --cs-sidebar-w: 248px; --cs-sidebar-pad: 16px; }
    [data-testid="stSidebarLogo"] { height: 46px !important; }
  }
  @media (max-width: 768px) {
    :root { --cs-sidebar-pad: 16px; }
    [data-testid="stSidebarLogo"] { height: 46px !important; }
    [data-testid="stSidebar"][data-collapsed="false"] {
      position: fixed !important;
      top: 0 !important;
      left: 0 !important;
      bottom: 0 !important;
      width: min(86vw, 300px) !important;
      min-width: 0 !important;
      max-width: min(86vw, 300px) !important;
      height: 100dvh !important;
      max-height: 100dvh !important;
      transform: none !important;
      z-index: 1000000 !important;
      box-shadow: 12px 0 36px rgba(2, 6, 23, 0.72) !important;
    }
    body:has([data-testid="stSidebar"][data-collapsed="false"]) [data-testid="stAppViewContainer"]::after {
      content: "";
      position: fixed;
      inset: 0;
      z-index: 999999;
      background: rgba(2, 6, 23, 0.55);
      backdrop-filter: blur(2px);
      pointer-events: none;
    }
  }
  @media (max-width: 600px) {
    :root { --cs-page-pad: 0.75rem; }
    [data-testid="stHeaderLogo"] {
      width: 118px !important;
      max-width: 118px !important;
      height: 32px !important;
    }
  }
  .cs-site {
    position: relative;
    container-type: inline-size;
    container-name: cs-site;
    width: 100%;
    max-width: 100%;
    overflow-x: clip;
    margin: 0 0 1.8rem;
    padding: 0;
    border-radius: 22px;
    background:
      radial-gradient(ellipse 75% 45% at 15% 0%, rgba(37, 99, 235, 0.14), transparent 65%),
      radial-gradient(ellipse 65% 40% at 92% 18%, rgba(56, 189, 248, 0.09), transparent 60%);
    color: #e2e8f0;
    font-family: "Inter", system-ui, -apple-system, "Segoe UI", sans-serif;
  }
  .cs-site * { box-sizing: border-box; }
  .cs-nav,
  .cs-hero {
    width: 100%;
    border: 1px solid rgba(148, 163, 184, 0.22);
    border-radius: 20px;
    box-shadow:
      inset 0 1px 0 rgba(255, 255, 255, 0.06),
      0 14px 32px rgba(2, 6, 23, 0.32);
    padding: 1rem 1.35rem;
  }
  .cs-nav {
    position: sticky;
    top: 0.4rem;
    z-index: 20;
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 0.75rem 1.2rem;
    margin-bottom: 1rem;
    background: rgba(11, 18, 32, 0.92);
    backdrop-filter: blur(12px);
  }
  .cs-brand {
    display: inline-flex;
    align-items: center;
    flex: 0 0 auto;
    gap: 0.55rem;
    color: #f8fafc;
    font-size: 0.96rem;
    font-weight: 750;
    letter-spacing: 0.01em;
    text-decoration: none;
  }
  .cs-brand-point {
    width: 0.72rem;
    height: 0.72rem;
    border-radius: 50%;
    background: #2563EB;
    box-shadow: 0 0 0 4px rgba(37, 99, 235, 0.18);
  }
  .cs-brand-logo {
    display: block;
    height: 3.35rem !important;
    width: auto !important;
    max-width: 240px !important;
    flex: 0 0 auto;
  }
  .cs-nav-liens {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.1rem 0.7rem;
    min-width: 0;
  }
  .cs-nav-liens a {
    display: inline-flex;
    align-items: center;
    min-height: 44px;
    padding: 0 0.3rem;
    color: #cbd5e1;
    font-size: 0.78rem;
    font-weight: 600;
    text-decoration: none !important;
    white-space: nowrap;
  }
  .cs-nav-liens a:hover,
  .cs-nav-liens a:focus-visible { color: #f8fafc; }
  .cs-nav-cta {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-height: 44px;
    border-radius: 999px;
    background: #2563EB;
    color: #FFFFFF !important;
    padding: 0 0.95rem !important;
    text-decoration: none !important;
    white-space: nowrap;
  }
  .cs-nav-cta:visited,
  .cs-nav-cta:hover,
  .cs-nav-cta:focus-visible {
    color: #FFFFFF !important;
    text-decoration: none !important;
    background: #1D4ED8;
  }
  .cs-hero {
    display: grid;
    grid-template-columns: minmax(0, 1.04fr) minmax(0, 0.96fr);
    gap: 1.2rem;
    align-items: stretch;
    background:
      radial-gradient(circle at 12% 0%, rgba(37, 99, 235, 0.28), transparent 44%),
      radial-gradient(circle at 90% 100%, rgba(56, 189, 248, 0.14), transparent 42%),
      linear-gradient(155deg, rgba(17, 24, 39, 0.94), rgba(11, 18, 32, 0.98));
  }
  .cs-hero-copie {
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    gap: 1rem;
    min-width: 0;
  }
  .cs-hero-principal {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    min-width: 0;
  }
  .cs-eyebrow {
    margin: 0 0 0.7rem;
    color: #7dd3fc;
    font-size: 0.72rem;
    font-weight: 750;
    letter-spacing: 0.13em;
    text-transform: uppercase;
  }
  .cs-hero h1 {
    margin: 0;
    color: #f8fafc;
    font-size: clamp(2rem, 4vw, 3.4rem);
    font-weight: 800;
    line-height: 1.04;
    letter-spacing: -0.03em;
  }
  .cs-hero-texte {
    max-width: 34rem;
    margin: 1rem 0 0;
    color: #d7e1ee;
    font-size: 0.98rem;
    line-height: 1.6;
  }
  .cs-hero-actions {
    display: flex;
    flex-wrap: wrap;
    gap: 0.65rem;
    margin-top: 1.35rem;
  }
  .cs-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-height: 46px;
    border-radius: 10px;
    padding: 0.62rem 1rem;
    font-size: 0.82rem;
    font-weight: 700;
    text-decoration: none !important;
  }
  .cs-btn--primary {
    background: #2563EB;
    color: #FFFFFF !important;
    text-decoration: none !important;
  }
  .cs-btn--primary:visited,
  .cs-btn--primary:hover,
  .cs-btn--primary:focus-visible {
    background: #1D4ED8;
    color: #FFFFFF !important;
    text-decoration: none !important;
  }
  .cs-btn--ghost {
    border: 1px solid rgba(148, 163, 184, 0.32);
    background: rgba(15, 23, 42, 0.65);
    color: #e2e8f0;
  }
  .cs-stats {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 0.65rem;
    margin-top: 1.35rem;
  }
  .cs-stat {
    border: 1px solid rgba(148, 163, 184, 0.14);
    border-radius: 10px;
    background: rgba(15, 23, 42, 0.62);
    padding: 0.65rem 0.7rem;
  }
  .cs-stat strong {
    display: block;
    color: #f8fafc;
    font-size: 1.05rem;
    line-height: 1.2;
  }
  .cs-stat span {
    display: block;
    margin-top: 0.2rem;
    color: #cbd5e1;
    font-size: 0.66rem;
    line-height: 1.35;
  }
  .cs-map-preview {
    position: relative;
    display: flex;
    align-items: center;
    justify-content: center;
    min-width: 0;
    min-height: 360px;
    height: 100%;
    overflow: hidden;
    border: 1px solid rgba(148, 163, 184, 0.22);
    border-radius: 16px;
    padding: 0.75rem;
    background:
      linear-gradient(rgba(148, 163, 184, 0.08) 1px, transparent 1px),
      linear-gradient(90deg, rgba(148, 163, 184, 0.08) 1px, transparent 1px),
      radial-gradient(circle at 55% 45%, rgba(37, 99, 235, 0.3), transparent 55%),
      #0f172a;
    background-size: 38px 38px, 38px 38px, auto, auto;
  }
  .cs-map-svg {
    display: block;
    width: 100%;
    height: 100%;
    max-height: 100%;
  }
  .cs-map-contour {
    fill: rgba(15, 23, 42, 0.5);
    stroke: rgba(148, 163, 184, 0.55);
    stroke-width: 1.2;
    vector-effect: non-scaling-stroke;
  }
  .cs-map-dept {
    stroke: rgba(226, 232, 240, 0.68);
    stroke-width: 1;
    stroke-linejoin: round;
    vector-effect: non-scaling-stroke;
  }
  .cs-map-dept--dakar { fill: rgba(37, 99, 235, 0.42); }
  .cs-map-dept--guediawaye { fill: rgba(245, 158, 11, 0.36); }
  .cs-map-dept--pikine { fill: rgba(56, 189, 248, 0.34); }
  .cs-map-dept--keur-massar { fill: rgba(167, 139, 250, 0.36); }
  .cs-map-dept--rufisque { fill: rgba(52, 211, 153, 0.3); }
  .cs-map-marker {
    color: #e2e8f0;
    font-size: 14px;
    font-weight: 700;
  }
  .cs-map-marker circle {
    fill: #f8fafc;
    stroke: #0f172a;
    stroke-width: 1.5;
  }
  .cs-map-marker text {
    fill: #f8fafc;
    paint-order: stroke;
    stroke: #0b1220;
    stroke-width: 3px;
    stroke-linejoin: round;
  }
  .cs-map-marker--dakar circle { fill: #60a5fa; }
  .cs-map-marker--guediawaye circle { fill: #fbbf24; }
  .cs-map-marker--pikine circle { fill: #38bdf8; }
  .cs-map-marker--keur-massar circle { fill: #c4b5fd; }
  .cs-map-marker--rufisque circle { fill: #6ee7b7; }
  .cs-map-repere-lien {
    stroke: rgba(226, 232, 240, 0.48);
    stroke-width: 1;
    vector-effect: non-scaling-stroke;
  }
  .cs-map-badge {
    position: absolute;
    right: 0.75rem;
    bottom: 0.7rem;
    border: 1px solid rgba(245, 158, 11, 0.34);
    border-radius: 999px;
    background: rgba(11, 18, 32, 0.86);
    color: #fbbf24;
    padding: 0.25rem 0.55rem;
    font-size: 0.62rem;
    font-weight: 650;
  }
  .cs-map-legende {
    position: absolute;
    left: 0.75rem;
    top: 0.75rem;
    display: grid;
    gap: 0.28rem;
    border: 1px solid rgba(148, 163, 184, 0.18);
    border-radius: 10px;
    background: rgba(11, 18, 32, 0.84);
    padding: 0.55rem 0.65rem;
    color: #cbd5e1;
    font-size: 0.64rem;
  }
  .cs-section { margin: 1.7rem 0 0; }
  .cs-section-titre { margin: 0; color: #f8fafc; font-size: clamp(1.35rem, 2.2vw, 1.85rem); font-weight: 750; letter-spacing: -0.02em; }
  .cs-section-texte { max-width: 46rem; margin: 0.5rem 0 1rem; color: #d3deeb; font-size: 0.88rem; line-height: 1.55; }
  .cs-grid-3 { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 0.85rem; }
  .cs-grid-2 { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0.85rem; }
  .cs-card {
    min-width: 0;
    border: 1px solid rgba(148, 163, 184, 0.18);
    border-radius: 14px;
    background:
      radial-gradient(circle at 100% 0%, rgba(37, 99, 235, 0.1), transparent 52%),
      linear-gradient(145deg, rgba(17, 24, 39, 0.9), rgba(11, 18, 32, 0.95));
    box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.04);
    padding: 1rem;
    transition: border-color 0.2s ease, transform 0.2s ease;
  }
  .cs-card:hover {
    border-color: rgba(96, 165, 250, 0.34);
  }
  .cs-card h3 { margin: 0.45rem 0 0; color: #f8fafc; font-size: 0.97rem; }
  .cs-card p { margin: 0.45rem 0 0; color: #d3deeb; font-size: 0.79rem; line-height: 1.5; }
  .cs-risk-top { display: flex; align-items: center; justify-content: space-between; gap: 0.6rem; }
  .cs-risk-dot { width: 0.75rem; height: 0.75rem; border-radius: 50%; }
  .cs-risk-count { color: #cbd5e1; font-size: 0.72rem; font-weight: 650; }
  .cs-dept {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.6rem;
    border: 1px solid rgba(148, 163, 184, 0.14);
    border-radius: 12px;
    background: rgba(15, 23, 42, 0.62);
    padding: 0.75rem 0.85rem;
  }
  .cs-dept strong { color: #f1f5f9; font-size: 0.82rem; }
  .cs-dept span { color: #7dd3fc; font-size: 0.7rem; white-space: nowrap; }
  .cs-feature-num { color: #60a5fa; font-size: 0.68rem; font-weight: 800; letter-spacing: 0.1em; }
  .cs-source-status {
    display: inline-flex;
    border: 1px solid rgba(245, 158, 11, 0.34);
    border-radius: 999px;
    background: rgba(245, 158, 11, 0.09);
    color: #fbbf24;
    padding: 0.18rem 0.5rem;
    font-size: 0.6rem;
    font-weight: 750;
    letter-spacing: 0.05em;
  }
  .cs-source-status--officiel {
    border-color: rgba(56, 189, 248, 0.34);
    background: rgba(56, 189, 248, 0.09);
    color: #7dd3fc;
  }
  .cs-mobile-bloc {
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(220px, 0.55fr);
    gap: 1rem;
    align-items: center;
    border: 1px solid rgba(148, 163, 184, 0.16);
    border-radius: 18px;
    background: linear-gradient(150deg, rgba(15, 23, 42, 0.92), rgba(11, 18, 32, 0.96));
    padding: 1.25rem;
  }
  .cs-phone {
    justify-self: center;
    width: 185px;
    border: 5px solid #1e293b;
    border-radius: 26px;
    background: #0b1220;
    padding: 0.65rem;
    box-shadow: 0 18px 40px rgba(0, 0, 0, 0.35);
  }
  .cs-phone-ecran {
    border: 1px solid rgba(148, 163, 184, 0.18);
    border-radius: 16px;
    background: linear-gradient(160deg, rgba(37, 99, 235, 0.2), rgba(15, 23, 42, 0.9));
    padding: 0.7rem;
  }
  .cs-phone-barres { display: flex; align-items: flex-end; gap: 0.35rem; height: 62px; margin-top: 0.5rem; }
  .cs-phone-barres i { flex: 1; border-radius: 4px 4px 0 0; background: #2563EB; }
  .cs-footer {
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 0.6rem 1.2rem;
    margin-top: 1.7rem;
    padding-top: 1rem;
    border-top: 1px solid rgba(148, 163, 184, 0.16);
    color: #b6c2d4;
    font-size: 0.7rem;
  }
  .cs-anchor { scroll-margin-top: 5rem; }
  .cs-site a:focus-visible { outline: 3px solid #f59e0b; outline-offset: 2px; border-radius: 6px; }
  @container cs-site (max-width: 860px) {
    .cs-hero, .cs-mobile-bloc { grid-template-columns: minmax(0, 1fr); }
    .cs-grid-3 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .cs-stats { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .cs-map-preview { min-height: 300px; }
    .cs-map-preview { height: 300px; }
  }
  @container cs-site (max-width: 560px) {
    .cs-nav { position: static; padding: 0.9rem 1rem; }
    .cs-hero { padding: 0.9rem 1rem; }
    .cs-grid-3, .cs-grid-2 { grid-template-columns: minmax(0, 1fr); }
    .cs-stats { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .cs-nav-liens { gap: 0.35rem 0.65rem; }
    .cs-map-marker { font-size: 14px; }
    .cs-map-legende { padding: 0.45rem 0.55rem; font-size: 0.58rem; }
    .cs-map-badge { right: 0.5rem; bottom: 0.5rem; font-size: 0.56rem; }
  }
  @media (max-width: 900px) {
    .cs-nav { flex-wrap: nowrap; }
    .cs-nav-liens {
      flex: 1 1 auto;
      flex-wrap: nowrap !important;
      justify-content: flex-start;
      overflow-x: auto;
      -webkit-overflow-scrolling: touch;
      scrollbar-width: none;
      padding-bottom: 2px;
    }
    .cs-nav-liens::-webkit-scrollbar { display: none; }
    .cs-nav-liens a { flex: 0 0 auto; }
    .cs-hero, .cs-mobile-bloc { grid-template-columns: minmax(0, 1fr); }
    .cs-grid-3 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .cs-stats { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .cs-map-preview { min-height: 300px; height: 300px; }
  }
  @media (max-width: 600px) {
    .cs-nav { position: static; flex-wrap: wrap; padding: 0.8rem 0.85rem; gap: 0.35rem 0.75rem; }
    .cs-brand-logo { height: 2.9rem !important; max-width: 210px !important; }
    .cs-nav-liens {
      flex: 1 0 100%;
      width: 100%;
      gap: 0.15rem 0.75rem;
      padding-bottom: 0;
    }
    .cs-hero { padding: 0.8rem 0.85rem; }
    .cs-grid-3, .cs-grid-2 { grid-template-columns: minmax(0, 1fr); }
    .cs-nav-liens { gap: 0.15rem 0.75rem; }
    .cs-map-marker { font-size: 14px; }
    .cs-map-legende { padding: 0.45rem 0.55rem; font-size: 0.58rem; }
    .cs-map-badge { right: 0.5rem; bottom: 0.5rem; font-size: 0.56rem; }
    [data-testid="stHeader"] {
      background: rgba(11, 18, 32, 0.94) !important;
    }
    .stAppDeployButton {
      display: none !important;
    }
    [data-testid="stMainBlockContainer"] {
      padding-left: 0.75rem !important;
      padding-right: 0.75rem !important;
    }
    [data-testid="stTabs"] [role="tablist"] {
      flex-wrap: wrap !important;
      overflow-x: visible !important;
      height: auto !important;
      row-gap: 0.1rem !important;
      column-gap: 0.2rem !important;
      padding-bottom: 0.1rem !important;
    }
    [data-testid="stTabs"] [role="tab"] {
      flex: 0 0 auto !important;
      font-size: 0.8rem !important;
    }
    [data-testid="stTabs"] [role="tab"] p {
      font-size: 0.8rem !important;
    }
    [data-testid="stTabsScrollLeft"],
    [data-testid="stTabsScrollRight"] {
      display: none !important;
    }
    [data-testid="stDataFrame"],
    [data-testid="stDataFrame"] > div {
      max-width: 100% !important;
    }
  }
  @media (max-width: 380px) {
    .cs-nav { padding: 0.8rem 0.8rem; gap: 0.3rem 0.6rem; }
    .cs-brand-logo { height: 2.65rem !important; max-width: 190px !important; }
    .cs-nav-liens { gap: 0.1rem 0.65rem; }
    .cs-nav-liens a { font-size: 0.74rem; }
    .cs-hero { padding: 0.8rem 0.8rem; }
    .cs-hero h1 { font-size: 1.85rem; }
    .cs-hero-actions .cs-btn { width: 100%; }
    .cs-stats { gap: 0.5rem; }
    [data-testid="stTabs"] [role="tablist"] {
      column-gap: 0.1rem !important;
    }
    [data-testid="stTabs"] [role="tab"],
    [data-testid="stTabs"] [role="tab"] p {
      font-size: 0.74rem !important;
    }
  }
</style>
"""


# Couche de finition typographique « lisible et humaine ».
# Elle est injectée en dernier (voir fin du script) : elle surcharge en douceur
# les tailles, hauteurs de ligne, graisses et espacements sans modifier les
# blocs d'origine, afin de préserver la mise en page et les tests existants.
STYLE_FINITION_TYPO = """
<style>
  :root {
    --cs-font-sans: "Plus Jakarta Sans", "Inter", system-ui, -apple-system,
      "Segoe UI", Roboto, sans-serif;
    --cs-font-serif: "Fraunces", "Georgia", "Times New Roman", serif;
    --cs-texte: #e9f0fa;
    --cs-texte-doux: #cdd9ea;
    --cs-texte-muet: #a9b9cf;
  }

  /* ---------- Rendu général du texte ---------- */
  html {
    -webkit-font-smoothing: antialiased;
    -moz-osx-font-smoothing: grayscale;
    text-rendering: optimizeLegibility;
  }
  body,
  [data-testid="stAppViewContainer"],
  [data-testid="stSidebar"] {
    font-family: var(--cs-font-sans);
  }
  ::selection {
    background: rgba(56, 189, 248, 0.32);
    color: #ffffff;
  }
  [data-testid="stMain"] [data-testid="stMarkdownContainer"] {
    line-height: 1.68;
  }
  [data-testid="stMain"] [data-testid="stMarkdownContainer"] li {
    line-height: 1.65;
  }
  [data-testid="stMain"] [data-testid="stMarkdownContainer"] p {
    margin-bottom: 0.65rem;
  }

  /* ---------- Titres Streamlit natifs (subheaders…) ---------- */
  [data-testid="stMain"] [data-testid="stHeading"] h1,
  [data-testid="stMain"] [data-testid="stHeading"] h2,
  [data-testid="stMain"] [data-testid="stHeading"] h3,
  [data-testid="stMain"] [data-testid="stHeading"] h4 {
    font-family: var(--cs-font-serif);
    letter-spacing: -0.012em;
    line-height: 1.22;
    text-wrap: balance;
  }
  [data-testid="stMain"] [data-testid="stHeading"] h3 {
    margin-top: 1.7rem;
    margin-bottom: 0.5rem;
  }
  [data-testid="stMain"] [data-testid="stHeading"] h2 {
    margin-top: 2.1rem;
    margin-bottom: 0.65rem;
  }
  [data-testid="stMain"] [data-testid="stHeading"] h1 {
    margin-bottom: 0.8rem;
  }

  /* ---------- Espacement vertical du contenu ---------- */
  [data-testid="stMainBlockContainer"] > div > [data-testid="stVerticalBlock"] {
    gap: 1.05rem;
  }
  [data-testid="stMain"] hr {
    margin: 1.5rem 0;
    border-color: rgba(148, 163, 184, 0.16);
  }

  /* ---------- Textes secondaires / légendes ---------- */
  [data-testid="stCaptionContainer"],
  [data-testid="stCaptionContainer"] p {
    font-size: 0.875rem !important;
    line-height: 1.55 !important;
  }

  /* ---------- Étiquettes de champs ---------- */
  [data-testid="stWidgetLabel"],
  [data-testid="stWidgetLabel"] p,
  [data-testid="stWidgetLabel"] label {
    font-size: 0.9rem !important;
    font-weight: 600 !important;
    letter-spacing: 0.005em;
    color: #dbe6f5 !important;
  }
  [data-testid="stSidebar"] [data-testid="stWidgetLabel"] {
    margin-bottom: 0.3rem;
  }
  [data-testid="stTextInput"] input,
  [data-testid="stNumberInput"] input,
  [data-testid="stTextArea"] textarea {
    font-size: 0.94rem;
  }

  /* ---------- Sidebar ---------- */
  [data-testid="stSidebar"] h2 {
    font-family: var(--cs-font-sans) !important;
    font-size: 0.8rem !important;
    font-weight: 700 !important;
    letter-spacing: 0.12em !important;
    line-height: 1.4 !important;
    margin: 0.4rem 0 0.75rem !important;
  }
  [data-testid="stSidebar"] [role="radiogroup"] label,
  [data-testid="stSidebar"] [data-testid="stRadio"] p {
    font-size: 0.95rem;
    font-weight: 500;
  }
  [data-testid="stSidebar"] [data-testid="stCaptionContainer"] p {
    font-size: 0.85rem !important;
    line-height: 1.55 !important;
  }
  [data-testid="stSidebar"] hr {
    margin: 1.35rem 0 !important;
  }

  /* ---------- Onglets ---------- */
  [data-testid="stTabs"] [data-baseweb="tab-list"] {
    gap: 0.35rem;
    row-gap: 0.35rem;
  }
  [data-testid="stTabs"] [role="tab"] {
    font-size: 0.95rem !important;
    font-weight: 600 !important;
    letter-spacing: 0.005em;
    padding: 0.6rem 1.05rem !important;
  }
  [data-testid="stTabs"] [role="tab"] p {
    font-size: 0.95rem !important;
  }

  /* ---------- Boutons ---------- */
  [data-testid="stMain"] .stButton button,
  [data-testid="stMain"] .stDownloadButton button,
  [data-testid="stMain"] .stLinkButton a {
    font-size: 0.93rem;
    font-weight: 600;
    letter-spacing: 0.005em;
    border-radius: 12px;
    padding-top: 0.55rem;
    padding-bottom: 0.55rem;
    transition: transform 0.15s ease, box-shadow 0.15s ease,
      background-color 0.15s ease;
  }
  [data-testid="stMain"] .stButton button:hover,
  [data-testid="stMain"] .stDownloadButton button:hover {
    transform: translateY(-1px);
  }

  /* ---------- Alertes ---------- */
  [data-testid="stAlert"] {
    border-radius: 14px;
    padding: 0.95rem 1.15rem;
  }
  [data-testid="stAlert"] p,
  [data-testid="stAlert"] li {
    font-size: 0.92rem;
    line-height: 1.6;
  }

  /* ---------- Métrique native ---------- */
  [data-testid="stMetric"] {
    padding: 0.4rem 0.2rem;
  }
  [data-testid="stMetricLabel"] p {
    font-size: 0.85rem !important;
    font-weight: 600 !important;
  }
  [data-testid="stMetricValue"] {
    font-variant-numeric: tabular-nums;
  }

  /* ---------- Tableaux de données ---------- */
  [data-testid="stDataFrame"] {
    border-radius: 14px;
    overflow: hidden;
  }
  [data-testid="stDataFrame"] [data-testid="stDataFrameResizable"] {
    font-size: 0.86rem;
  }

  /* ============================================================
     PAGE D'ACCUEIL — héros, statistiques, sections, cartes
     ============================================================ */
  .cs-site {
    font-family: var(--cs-font-sans);
  }
  .cs-site .cs-nav {
    padding: 0.85rem 1.5rem;
  }
  .cs-site .cs-brand {
    font-size: 1.06rem;
    font-weight: 800;
    letter-spacing: -0.01em;
  }
  .cs-site .cs-nav-liens {
    gap: 0.2rem 0.95rem;
  }
  .cs-site .cs-nav-liens a {
    font-size: 0.9rem;
    font-weight: 600;
  }
  .cs-site .cs-nav-cta {
    font-size: 0.9rem;
    padding: 0 1.25rem !important;
  }

  .cs-site .cs-hero {
    gap: 1.8rem;
    padding: clamp(1.5rem, 2.6vw, 2.3rem);
  }
  .cs-site .cs-eyebrow {
    font-size: 0.78rem;
    font-weight: 700;
    letter-spacing: 0.16em;
    margin-bottom: 0.9rem;
  }
  .cs-site .cs-hero h1 {
    font-family: var(--cs-font-serif);
    font-size: clamp(2.15rem, 3.7vw, 3.35rem);
    font-weight: 600;
    line-height: 1.1;
    letter-spacing: -0.014em;
    text-wrap: balance;
  }
  .cs-site .cs-hero-texte {
    max-width: 35rem;
    margin-top: 1.2rem;
    font-size: 1.06rem;
    line-height: 1.72;
    color: #d8e3f2;
  }
  .cs-site .cs-hero-actions {
    gap: 0.8rem;
    margin-top: 1.7rem;
  }
  .cs-site .cs-btn {
    min-height: 48px;
    padding: 0.72rem 1.4rem;
    font-size: 0.95rem;
    font-weight: 700;
    border-radius: 12px;
  }

  .cs-site .cs-stats {
    gap: 0.85rem;
    margin-top: 1.7rem;
  }
  .cs-site .cs-stat {
    padding: 0.95rem 1.05rem;
    border-radius: 14px;
  }
  .cs-site .cs-stat strong {
    font-size: 1.4rem;
    font-weight: 800;
    line-height: 1.15;
    letter-spacing: -0.02em;
    font-variant-numeric: tabular-nums;
  }
  .cs-site .cs-stat span {
    margin-top: 0.3rem;
    font-size: 0.79rem;
    line-height: 1.45;
    color: #c3d1e4;
  }

  .cs-site .cs-section {
    margin-top: 2.7rem;
  }
  .cs-site .cs-section-titre {
    font-family: var(--cs-font-serif);
    font-size: clamp(1.55rem, 2.3vw, 2.1rem);
    font-weight: 600;
    line-height: 1.18;
    letter-spacing: -0.012em;
    text-wrap: balance;
  }
  .cs-site .cs-section-texte {
    max-width: 48rem;
    margin: 0.7rem 0 1.5rem;
    font-size: 1rem;
    line-height: 1.72;
    color: #cfdbec;
  }
  .cs-site .cs-grid-3,
  .cs-site .cs-grid-2 {
    gap: 1.15rem;
  }
  .cs-site .cs-card {
    padding: 1.35rem 1.4rem;
    border-radius: 18px;
  }
  .cs-site .cs-card h3 {
    margin-top: 0.6rem;
    font-family: var(--cs-font-serif);
    font-size: 1.14rem;
    font-weight: 600;
    line-height: 1.3;
    letter-spacing: -0.008em;
  }
  .cs-site .cs-card p {
    margin-top: 0.55rem;
    font-size: 0.92rem;
    line-height: 1.65;
    color: #cdd9ea;
  }
  .cs-site .cs-feature-num {
    font-size: 0.74rem;
    font-weight: 800;
    letter-spacing: 0.12em;
  }
  .cs-site .cs-risk-count {
    font-size: 0.82rem;
    font-weight: 700;
  }
  .cs-site .cs-dept {
    padding: 0.85rem 1rem;
    border-radius: 14px;
  }
  .cs-site .cs-dept strong {
    font-size: 0.95rem;
  }
  .cs-site .cs-dept span {
    font-size: 0.79rem;
  }
  .cs-site .cs-source-status {
    font-size: 0.67rem;
    letter-spacing: 0.07em;
  }
  .cs-site .cs-footer {
    margin-top: 2.4rem;
    padding-top: 1.4rem;
    font-size: 0.82rem;
    line-height: 1.65;
  }
  .cs-site .cs-map-legende {
    font-size: 0.7rem;
    line-height: 1.45;
  }

  /* ============================================================
     TABLEAU DE BORD — en-tête, KPI, filtres, couverture, sources
     ============================================================ */
  .cs-panel-entete {
    gap: 1.15rem;
    padding: clamp(1.3rem, 2.2vw, 1.75rem);
    border-radius: 20px;
  }
  .cs-dashboard-head .cs-eyebrow,
  .cs-panel-entete .cs-eyebrow {
    font-size: 0.78rem;
    font-weight: 700;
    letter-spacing: 0.15em;
    margin-bottom: 0.45rem;
  }
  .cs-title {
    font-family: var(--cs-font-serif);
    font-size: clamp(1.85rem, 2.5vw, 2.55rem);
    font-weight: 600;
    line-height: 1.12;
    letter-spacing: -0.014em;
    text-wrap: balance;
  }
  .cs-badge {
    padding: 0.48rem 0.9rem;
    font-size: 0.72rem;
    font-weight: 700;
    letter-spacing: 0.09em;
  }

  .cs-kpis {
    gap: 1.05rem;
  }
  .cs-kpi {
    justify-content: flex-start;
    min-height: 150px;
    padding: 1.25rem 1.35rem;
    border-radius: 18px;
  }
  .cs-kpi-label {
    font-size: 0.8rem;
    font-weight: 700;
    letter-spacing: 0.09em;
    line-height: 1.4;
  }
  .cs-kpi-value {
    margin-top: 0.6rem;
    font-size: clamp(1.6rem, 1.9vw, 2.1rem);
    font-weight: 800;
    line-height: 1.12;
    letter-spacing: -0.022em;
    font-variant-numeric: tabular-nums;
    text-wrap: balance;
    overflow-wrap: break-word;
  }
  .cs-kpi-value--long {
    font-size: clamp(1.18rem, 1.35vw, 1.48rem);
    line-height: 1.26;
    letter-spacing: -0.012em;
  }
  .cs-kpi-subtitle {
    margin-top: 0.55rem;
    font-size: 0.86rem;
    line-height: 1.45;
    color: #c2d0e3;
  }

  .cs-filtres-actifs {
    gap: 0.5rem 0.8rem;
    min-height: 2.6rem;
  }
  .cs-filtres-titre {
    font-size: 0.76rem;
    letter-spacing: 0.12em;
  }
  .cs-filtre {
    font-size: 0.84rem;
    border-radius: 999px;
  }
  .cs-filtre-nom {
    padding: 0.3rem 0.6rem;
  }
  .cs-filtre-valeurs {
    padding: 0.3rem 0.65rem 0.3rem 0.5rem;
  }
  .cs-filtre-aucun {
    font-size: 0.88rem;
  }

  .cs-couverture {
    margin-top: 1.5rem;
    padding: 1.35rem 1.5rem;
    border-radius: 16px;
  }
  .cs-couverture-titre {
    font-family: var(--cs-font-serif);
    font-size: 1.18rem;
    font-weight: 600;
    letter-spacing: -0.008em;
  }
  .cs-couverture-valeur {
    font-size: 0.92rem;
    font-weight: 700;
  }
  .cs-couverture-jauge {
    height: 0.55rem;
    margin: 0.85rem 0 0.7rem;
  }
  .cs-couverture-detail,
  .cs-couverture details {
    font-size: 0.9rem;
    line-height: 1.68;
  }
  .cs-couverture summary {
    font-size: 0.92rem;
  }
  .cs-couverture ul {
    line-height: 1.7;
  }

  .cs-sources {
    margin-top: 1.5rem;
  }
  .cs-sources-titre {
    font-size: 0.8rem;
    letter-spacing: 0.13em;
    margin-bottom: 0.85rem;
  }
  .cs-sources-grille {
    gap: 1.05rem;
  }
  .cs-source {
    padding: 1.2rem 1.3rem;
    border-radius: 16px;
  }
  .cs-source-nom {
    font-size: 1.04rem;
    font-weight: 700;
    line-height: 1.3;
  }
  .cs-source-statut {
    font-size: 0.66rem;
    letter-spacing: 0.07em;
  }
  .cs-source-detail {
    margin-top: 0.6rem;
    font-size: 0.9rem;
    line-height: 1.62;
  }

  /* ---------- Assistant ScopIA : cohérence de police ---------- */
  .scopia-titre-onglet h3,
  .scopia-titre-onglet h2 {
    font-family: var(--cs-font-serif) !important;
    letter-spacing: -0.01em;
  }

  /* ============================================================
     RESPONSIVE
     ============================================================ */
  @media (max-width: 900px) {
    .cs-kpi {
      min-height: 140px;
      padding: 1.05rem 1.1rem;
    }
  }
  @media (max-width: 600px) {
    [data-testid="stMainBlockContainer"] > div > [data-testid="stVerticalBlock"] {
      gap: 1.05rem;
    }
    [data-testid="stTabs"] [role="tab"],
    [data-testid="stTabs"] [role="tab"] p {
      font-size: 0.86rem !important;
      padding: 0.5rem 0.75rem !important;
    }
    .cs-site .cs-nav {
      padding: 0.85rem 1rem;
    }
    .cs-site .cs-hero {
      padding: 1.35rem 1.15rem;
      gap: 1.3rem;
    }
    .cs-site .cs-hero h1 {
      font-size: clamp(1.95rem, 8.4vw, 2.5rem);
    }
    .cs-site .cs-hero-texte {
      font-size: 1rem;
      line-height: 1.68;
    }
    .cs-site .cs-section {
      margin-top: 2.1rem;
    }
    .cs-site .cs-section-titre {
      font-size: clamp(1.45rem, 6.4vw, 1.85rem);
    }
    .cs-site .cs-section-texte {
      font-size: 0.95rem;
    }
    .cs-site .cs-card {
      padding: 1.15rem 1.15rem;
    }
    .cs-title {
      font-size: clamp(1.55rem, 6.8vw, 1.95rem);
    }
    .cs-kpis {
      grid-template-columns: minmax(0, 1fr);
      gap: 0.8rem;
    }
    .cs-kpi {
      min-height: 0;
      padding: 1.05rem 1.2rem;
    }
    .cs-kpi-label {
      font-size: 0.74rem;
    }
    .cs-kpi-value {
      font-size: 1.75rem;
    }
    .cs-kpi-value--long {
      font-size: 1.4rem;
      line-height: 1.22;
    }
    .cs-kpi-subtitle {
      font-size: 0.84rem;
    }
    .cs-couverture,
    .cs-source {
      padding: 1.1rem 1.15rem;
    }
  }
  @media (max-width: 380px) {
    .cs-site .cs-hero h1 {
      font-size: 1.8rem;
    }
    .cs-site .cs-nav-liens a {
      font-size: 0.84rem;
    }
  }
</style>
"""


def _classe_repere(nom: str) -> str:
    """Transforme un nom de département en classe CSS sans accents."""
    sans_accents = "".join(
        caractere
        for caractere in unicodedata.normalize("NFKD", nom)
        if not unicodedata.combining(caractere)
    )
    return re.sub(r"[^a-z0-9]+", "-", sans_accents.lower()).strip("-")


APERCU_LARGEUR = 440
APERCU_HAUTEUR = 340
APERCU_MARGE = 22
_OFFSETS_REPERES_APERCU = {
    "dakar": (0, 22, "middle"),
    "guediawaye": (-14, -18, "end"),
    "pikine": (2, 22, "middle"),
    "keur-massar": (12, -14, "start"),
    "rufisque": (0, 22, "middle"),
}


def _chemin_svg_polygones(geometrie, projeter, tolerance: float = 0.0012) -> str:
    if geometrie is None or geometrie.is_empty:
        return ""
    simplifiee = geometrie.simplify(tolerance, preserve_topology=True)
    if simplifiee.geom_type == "Polygon":
        polygones = [simplifiee]
    elif simplifiee.geom_type in {"MultiPolygon", "GeometryCollection"}:
        polygones = [
            polygone
            for polygone in simplifiee.geoms
            if polygone.geom_type == "Polygon"
        ]
    else:
        return ""
    morceaux = []
    for polygone in polygones:
        for anneau in (polygone.exterior, *polygone.interiors):
            points = [projeter(x, y) for x, y in anneau.coords]
            if len(points) > 1:
                points = points[:-1]
            if len(points) < 3:
                continue
            morceaux.append(
                "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in points) + " Z"
            )
    return " ".join(morceaux)


def _svg_apercu_dakar(geographie) -> str:
    """Construit un SVG léger depuis le masque terrestre et les 5 départements."""
    departements = list(getattr(geographie, "departements", ()) or ())
    if not departements:
        return ""
    masque = charger_masque_terre()
    union_departements = unary_union(
        [departement.geometry for departement in departements]
    )
    region = union_departements.intersection(masque)
    if region.is_empty:
        region = masque
    minx, miny, maxx, maxy = region.bounds
    largeur_geo = max(maxx - minx, 1e-9)
    hauteur_geo = max(maxy - miny, 1e-9)
    facteur_latitude = math.cos(math.radians((miny + maxy) / 2))
    echelle = min(
        (APERCU_LARGEUR - 2 * APERCU_MARGE) / (largeur_geo * facteur_latitude),
        (APERCU_HAUTEUR - 2 * APERCU_MARGE) / hauteur_geo,
    )
    decalage_x = (
        APERCU_MARGE
        + (
            APERCU_LARGEUR
            - 2 * APERCU_MARGE
            - largeur_geo * facteur_latitude * echelle
        )
        / 2
    )
    decalage_y = (
        APERCU_HAUTEUR - 2 * APERCU_MARGE - hauteur_geo * echelle
    ) / 2 + APERCU_MARGE

    def projeter(longitude: float, latitude: float) -> tuple[float, float]:
        return (
            decalage_x + (longitude - minx) * facteur_latitude * echelle,
            decalage_y + (maxy - latitude) * echelle,
        )

    contour = _chemin_svg_polygones(region, projeter)
    departements_svg = []
    reperes_svg = []
    for departement in departements:
        nom = departement.nom.removeprefix("Département de ")
        slug = _classe_repere(nom)
        geometrie = departement.geometry.intersection(masque)
        chemin = _chemin_svg_polygones(geometrie, projeter)
        if not chemin:
            continue
        departements_svg.append(
            f'<path class="cs-map-dept cs-map-dept--{slug}" d="{chemin}"></path>'
        )
        point = departement.label_point
        px, py = projeter(point.x, point.y)
        dx, dy, ancrage = _OFFSETS_REPERES_APERCU.get(
            slug, (0, 22, "middle")
        )
        lx, ly = px + dx, py + dy
        if dy > 0:
            debut_y, fin_y = py + 5, ly - 13
        else:
            debut_y, fin_y = py - 5, ly + 3
        reperes_svg.append(
            f'<g class="cs-map-marker cs-map-marker--{slug}">'
            f'<line class="cs-map-repere-lien" x1="{px:.1f}" '
            f'y1="{debut_y:.1f}" x2="{lx:.1f}" y2="{fin_y:.1f}"></line>'
            f'<circle cx="{px:.1f}" cy="{py:.1f}" r="3.2"></circle>'
            f'<text x="{lx:.1f}" y="{ly:.1f}" text-anchor="{ancrage}">'
            f"{html.escape(nom)}</text></g>"
        )
    return (
        f'<svg class="cs-map-svg" viewBox="0 0 {APERCU_LARGEUR} '
        f'{APERCU_HAUTEUR}" preserveAspectRatio="xMidYMid meet" '
        'aria-hidden="true" focusable="false">'
        f'<path class="cs-map-contour" d="{contour}"></path>'
        f'<g class="cs-map-departements">{"".join(departements_svg)}</g>'
        f'<g class="cs-map-reperes">{"".join(reperes_svg)}</g>'
        "</svg>"
    )


def bloc_page_accueil(
    donnees: pd.DataFrame,
    donnees_unodc: pd.DataFrame,
    geographie,
    mode: str = MODE_DEMO,
) -> str:
    """Construit la page d'accueil type plateforme, avec nos propres données."""
    est_demo = mode == MODE_DEMO
    qualificatif = "fictifs" if est_demo else "réels"
    total = len(donnees)
    total_fictif = f"{total:,}".replace(",", " ")
    comptes_types = dict(compter_par(donnees, "type")) if not donnees.empty else {}
    cartes_types = "".join(
        (
            '<article class="cs-card">'
            '<div class="cs-risk-top">'
            f'<span class="cs-risk-dot" style="background:{html.escape(couleur)}"></span>'
            f'<span class="cs-risk-count">{int(comptes_types.get(libelle, 0))} incident(s)</span>'
            "</div>"
            f"<h3>{html.escape(libelle.capitalize())}</h3>"
            + (
                "<p>Catégorie suivie dans les données fictives de démonstration.</p>"
                if est_demo
                else "<p>Catégorie suivie dans les incidents réels sourcés.</p>"
            )
            + "</article>"
        )
        for libelle, couleur in COULEURS_TYPE.items()
    )
    comptes_departements = (
        donnees["departement"].value_counts().to_dict() if not donnees.empty else {}
    )
    cartes_departements = "".join(
        (
            '<div class="cs-dept">'
            f'<strong>{html.escape(departement.nom.removeprefix("Département de "))}</strong>'
            f"<span>{int(comptes_departements.get(departement.nom, 0))} {qualificatif}</span>"
            "</div>"
        )
        for departement in geographie.departements
    )
    apercu_svg = _svg_apercu_dakar(geographie)
    annees_unodc = ", ".join(
        str(int(annee)) for annee in sorted(donnees_unodc["year"].unique())
    )
    nb_departements = len(geographie.departements)
    nb_communes = len(geographie.communes)
    nb_quartiers = len(geographie.quartiers)
    description_hero = (
        "CrimeScope rassemble une carte interactive de démonstration, des "
        "graphiques filtrables, une veille presse clairement non vérifiée et des "
        "statistiques officielles UNODC et ANSD. Chaque niveau de donnée reste séparé."
        if est_demo
        else "CrimeScope rassemble des incidents réels sourcés, une carte "
        "interactive, des graphiques filtrables, une veille presse clairement "
        "non vérifiée et des statistiques officielles UNODC et ANSD. Chaque niveau "
        "de donnée reste séparé."
    )
    stat2_valeur = "24 h" if est_demo else str(nb_communes)
    stat2_libelle = "créneaux horaires" if est_demo else "communes OSM"
    apercu_aria = (
        "Aperçu illustratif de la carte des départements de Dakar — données fictives"
        if est_demo
        else "Aperçu schématique de la carte des départements de Dakar — données réelles"
    )
    apercu_incidents = (
        "● Incidents fictifs" if est_demo else "● Incidents réels sourcés"
    )
    apercu_badge = (
        "Aperçu illustratif · données fictives"
        if est_demo
        else (
            "Aperçu schématique · aucune donnée"
            if total == 0
            else "Aperçu schématique · données réelles"
        )
    )
    categories_texte = ", ".join(COULEURS_TYPE)
    description_categories = (
        f"Catégories suivies dans la démonstration fictive : {categories_texte}. "
        if est_demo
        else f"Catégories suivies dans les incidents réels sourcés : {categories_texte}. "
    )
    feature_carte = (
        "Départements, communes, quartiers et points d’incidents fictifs selon le zoom."
        if est_demo
        else "Départements, communes et points d’incidents réels sourcés selon le zoom."
    )
    feature_filtres = (
        "Cliquez sur un type, une commune, un quartier ou une heure pour filtrer la carte et les graphiques."
        if est_demo
        else "Cliquez sur un type, une commune ou un mois pour filtrer la carte et les graphiques."
    )
    feature_unodc = (
        "Statistiques officielles UNODC (Sénégal) et ANSD (interventions à Dakar), distinguées des données locales fictives."
        if est_demo
        else "Statistiques officielles UNODC (Sénégal) et ANSD (interventions à Dakar), séparées des incidents locaux."
    )
    feature_rapport = (
        "Export des indicateurs, répartitions, projection illustrative et sources affichées."
        if est_demo
        else "Export des indicateurs, répartitions, sources citées et statuts, sans prévision."
    )
    description_sources = (
        "Trois niveaux restent séparés : la démonstration fictive, la veille presse non vérifiée et les statistiques officielles."
        if est_demo
        else "Trois niveaux restent séparés : les incidents réels sourcés, la veille presse non vérifiée et les statistiques officielles."
    )
    source_incidents_statut = "DONNÉES FICTIVES" if est_demo else "DONNÉES RÉELLES SOURCÉES"
    source_incidents_titre = (
        f"{total_fictif} incidents de démonstration"
        if est_demo
        else (
            "Aucun incident réel renseigné"
            if total == 0
            else f"{total_fictif} incidents réels renseignés"
        )
    )
    source_incidents_texte = (
        "Données générées pour illustrer la carte et les graphiques ; elles ne représentent aucun incident réel."
        if est_demo
        else "Incidents issus de sources publiques citées, avec leur statut de confirmation. Aucune prévision n’est calculée sur ces données."
    )
    footer_gauche = (
        "projet de démonstration indépendant"
        if est_demo
        else "projet indépendant sur sources publiques"
    )
    footer_droite = (
        "Données fictives · veille presse non vérifiée · statistiques UNODC"
        if est_demo
        else "Incidents réels sourcés · veille presse non vérifiée · statistiques UNODC"
    )
    return STYLE_PAGE_ACCUEIL + f"""
<div class="cs-site" id="accueil">
  <nav class="cs-nav" aria-label="Navigation principale">
    <a class="cs-brand" href="#accueil" aria-label="CrimeScope Dakar — accueil">
      <img class="cs-brand-logo" src="{LOGO_ENTETE_DATA_URI}" alt="CrimeScope Dakar" />
    </a>
    <div class="cs-nav-liens">
      <a href="#accueil">Accueil</a>
      <a href="#categories">Catégories</a>
      <a href="#couverture">Couverture</a>
      <a href="#fonctionnalites">Fonctionnalités</a>
      <a href="#sources">Sources</a>
      <a class="cs-nav-cta" href="#tableau-de-bord">Tableau de bord</a>
    </div>
  </nav>

  <section class="cs-hero" aria-label="Présentation de CrimeScope">
    <div class="cs-hero-copie">
      <div class="cs-hero-principal">
        <p class="cs-eyebrow">Observatoire citoyen · Dakar</p>
        <h1>La sécurité de Dakar, lisible et honnête.</h1>
        <p class="cs-hero-texte">
          {description_hero}
        </p>
        <div class="cs-hero-actions">
          <a class="cs-btn cs-btn--primary" href="#tableau-de-bord">Ouvrir le tableau de bord</a>
          <a class="cs-btn cs-btn--ghost" href="#carte">Voir la carte interactive</a>
        </div>
      </div>
      <div class="cs-stats">
        <div class="cs-stat"><strong>{total_fictif}</strong><span>incidents {qualificatif}</span></div>
        <div class="cs-stat"><strong>{stat2_valeur}</strong><span>{stat2_libelle}</span></div>
        <div class="cs-stat"><strong>{nb_departements}</strong><span>départements couverts</span></div>
        <div class="cs-stat"><strong>0</strong><span>texte d’article stocké</span></div>
      </div>
    </div>
    <div class="cs-map-preview" role="img" aria-label="{apercu_aria}">
      <div class="cs-map-legende">
        <span>{apercu_incidents}</span>
        <span>● Départements</span>
        <span>{'● Points horaires' if est_demo else '● Sources citées'}</span>
      </div>
      {apercu_svg}
      <span class="cs-map-badge">{apercu_badge}</span>
    </div>
  </section>

  <section class="cs-section" id="categories" aria-labelledby="titre-categories">
    <h2 class="cs-section-titre" id="titre-categories">Catégories de risques</h2>
    <p class="cs-section-texte">
      {description_categories}Les couleurs restent cohérentes entre la carte et les graphiques.
    </p>
    <div class="cs-grid-3">{cartes_types}</div>
  </section>

  <section class="cs-section" id="couverture" aria-labelledby="titre-couverture">
    <h2 class="cs-section-titre" id="titre-couverture">Couverture géographique</h2>
    <p class="cs-section-texte">
      Les limites administratives et les noms de quartiers proviennent
      d’OpenStreetMap (OSM) : {nb_departements} départements, {nb_communes}
      communes et {nb_quartiers} quartiers chargés localement, sans garantie
      d’exhaustivité officielle.
    </p>
    <div class="cs-grid-3">{cartes_departements}</div>
  </section>

  <section class="cs-section" id="fonctionnalites" aria-labelledby="titre-fonctionnalites">
    <h2 class="cs-section-titre" id="titre-fonctionnalites">Fonctionnalités</h2>
    <p class="cs-section-texte">
      Un parcours pensé pour explorer, comparer et comprendre sans confondre
      les niveaux de données.
    </p>
    <div class="cs-grid-3">
      <article class="cs-card"><span class="cs-feature-num">01 · CARTE</span><h3>Carte interactive</h3><p>{feature_carte}</p></article>
      <article class="cs-card"><span class="cs-feature-num">02 · FILTRES</span><h3>Filtres croisés</h3><p>{feature_filtres}</p></article>
      <article class="cs-card"><span class="cs-feature-num">03 · PRESSE</span><h3>Veille presse</h3><p>Titres récents filtrés par mots-clés et lieux détectés, toujours marqués « non vérifié ».</p></article>
      <article class="cs-card"><span class="cs-feature-num">04 · UNODC</span><h3>Contexte national</h3><p>{feature_unodc}</p></article>
      <article class="cs-card"><span class="cs-feature-num">05 · RAPPORT</span><h3>Rapport PDF</h3><p>{feature_rapport}</p></article>
      <article class="cs-card"><span class="cs-feature-num">06 · CONFIANCE</span><h3>Transparence</h3><p>Sources, dates, limites et statuts visibles ; aucun texte d’article n’est stocké.</p></article>
    </div>
  </section>

  <section class="cs-section" id="sources" aria-labelledby="titre-sources">
    <h2 class="cs-section-titre" id="titre-sources">Sources et niveaux de données</h2>
    <p class="cs-section-texte">
      {description_sources}
    </p>
    <div class="cs-grid-3">
      <article class="cs-card">
        <span class="cs-source-status">{source_incidents_statut}</span>
        <h3>{source_incidents_titre}</h3>
        <p>{source_incidents_texte}</p>
      </article>
      <article class="cs-card">
        <span class="cs-source-status">NON VÉRIFIÉ</span>
        <h3>Veille presse — Sénégal</h3>
        <p>Titres et lieux détectés automatiquement, sans confirmation officielle et sans stockage du texte des articles.</p>
      </article>
      <article class="cs-card">
        <span class="cs-source-status cs-source-status--officiel">STATISTIQUES OFFICIELLES</span>
        <h3>UNODC &amp; ANSD</h3>
        <p>UNODC pour le Sénégal ({html.escape(annees_unodc)}) et ANSD pour les interventions des secours à Dakar (2023–2024) ; ces séries ne sont pas des incidents locaux.</p>
      </article>
    </div>
  </section>

  <section class="cs-section" id="mobile" aria-labelledby="titre-mobile">
    <h2 class="cs-section-titre" id="titre-mobile">Pensé pour le mobile</h2>
    <div class="cs-mobile-bloc">
      <div>
        <p class="cs-section-texte" style="margin-top:0">
          Sur téléphone, la carte reste lisible, les filtres s’empilent et les
          graphiques gardent des libellés clairs. L’interface reste légère et
          fonctionne sans nouvelle bibliothèque lourde.
        </p>
        <div class="cs-hero-actions" style="margin-top:0.8rem">
          <a class="cs-btn cs-btn--primary" href="#tableau-de-bord">Tester le tableau de bord</a>
          <a class="cs-btn cs-btn--ghost" href="#categories">Revoir les catégories</a>
        </div>
      </div>
      <div class="cs-phone" aria-hidden="true">
        <div class="cs-phone-ecran">
          <span class="cs-risk-dot" style="display:inline-block;background:#38bdf8"></span>
          <strong style="display:block;margin-top:0.4rem;color:#f8fafc;font-size:0.75rem">CrimeScope · Dakar</strong>
          <div class="cs-phone-barres">
            <i style="height:36%"></i><i style="height:62%"></i><i style="height:48%"></i>
            <i style="height:88%"></i><i style="height:54%"></i><i style="height:72%"></i>
          </div>
        </div>
      </div>
    </div>
  </section>

  <footer class="cs-footer">
    <span><strong style="color:#e2e8f0">CrimeScope Dakar</strong> · {footer_gauche}</span>
    <span>{footer_droite}</span>
  </footer>
  <div id="tableau-de-bord" class="cs-anchor" aria-hidden="true"></div>
</div>
"""


def bloc_entete_kpis(
    total: int,
    type_principal: str,
    nombre_type: int,
    zone_principale: str,
    nombre_zone: int,
    pic_horaire: str = "—",
    nombre_heure: int = 0,
    *,
    mode: str = MODE_DEMO,
    statut_principal: str = "—",
    nombre_statut: int = 0,
) -> str:
    """Construit l'en-tête accessible et la grille responsive de KPI."""
    est_reel = mode == MODE_REEL
    valeurs = [
        ("Incidents", f"{total:,}".replace(",", " "), "après filtres"),
        (
            "Type principal",
            type_principal.capitalize() if nombre_type else "—",
            f"{nombre_type:,} incident(s)".replace(",", " ")
            if nombre_type
            else "Aucun résultat",
        ),
        (
            "Commune principale" if est_reel else "Zone principale",
            zone_principale if nombre_zone else "—",
            f"{nombre_zone:,} incident(s)".replace(",", " ")
            if nombre_zone
            else "Aucun résultat",
        ),
        (
            "Statut principal"
            if est_reel
            else "Pic horaire",
            (statut_principal if nombre_statut else "—")
            if est_reel
            else (pic_horaire if nombre_heure else "—"),
            (
                f"{nombre_statut:,} incident(s)".replace(",", " ")
                if nombre_statut
                else "Aucun résultat"
            )
            if est_reel
            else (
                f"{nombre_heure:,} incident(s)".replace(",", " ")
                if nombre_heure
                else "Aucun résultat"
            ),
        ),
    ]
    badge = "DONNÉES RÉELLES SOURCÉES" if est_reel else "DONNÉES FICTIVES"
    badge_classe = " cs-badge--reel" if est_reel else ""
    cartes = "".join(
        (
            f'<article class="cs-kpi{" cs-kpi--incidents" if index == 0 else ""}">'
            f'<p class="cs-kpi-label">{html.escape(label)}</p>'
            f'<p class="cs-kpi-value{" cs-kpi-value--long" if len(value) > 10 else ""}">'
            f"{html.escape(value)}</p>"
            f'<p class="cs-kpi-subtitle">{html.escape(detail)}</p>'
            "</article>"
        )
        for index, (label, value, detail) in enumerate(valeurs)
    )
    return f"""
<style>
  .cs-dashboard-head,
  .cs-panel-entete {{
    display: grid;
    gap: 0.9rem;
    margin: 0 0 1rem;
    color: #f1f5f9;
  }}
  .cs-panel-entete {{
    container-type: inline-size;
    container-name: cs-kpis;
    width: 100%;
    max-width: 100%;
    border: 1px solid rgba(148, 163, 184, 0.24);
    border-radius: 16px;
    background:
      radial-gradient(circle at 8% 0%, rgba(37, 99, 235, 0.22), transparent 46%),
      radial-gradient(circle at 96% 100%, rgba(56, 189, 248, 0.1), transparent 40%),
      linear-gradient(155deg, rgba(17, 24, 39, 0.92), rgba(11, 18, 32, 0.98));
    box-shadow:
      inset 0 1px 0 rgba(255, 255, 255, 0.05),
      0 14px 36px rgba(2, 6, 23, 0.34);
    padding: 1.05rem 1.15rem 1.15rem;
  }}
  .cs-title-row {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 0.6rem 1.2rem;
  }}
  .cs-eyebrow {{
    margin: 0 0 0.25rem;
    color: #cbd5e1;
    font-size: 0.72rem;
    font-weight: 700;
    letter-spacing: 0.12em;
  }}
  .cs-title {{
    margin: 0;
    color: #ffffff;
    font-size: clamp(1.7rem, 2.4vw, 2.25rem);
    font-weight: 750;
    line-height: 1.12;
  }}
  .cs-badge {{
    display: inline-flex;
    align-items: center;
    gap: 0.45rem;
    border: 1px solid rgba(245, 158, 11, 0.44);
    border-radius: 999px;
    background: rgba(245, 158, 11, 0.12);
    color: #fcd34d;
    padding: 0.4rem 0.72rem;
    font-size: 0.68rem;
    font-weight: 750;
    letter-spacing: 0.08em;
  }}
  .cs-badge-dot {{
    width: 0.42rem;
    height: 0.42rem;
    border-radius: 50%;
    background: #f59e0b;
  }}
  .cs-badge--reel {{
    border-color: rgba(56, 189, 248, 0.44);
    background: rgba(56, 189, 248, 0.12);
    color: #bae6fd;
  }}
  .cs-badge--reel .cs-badge-dot {{
    background: #38bdf8;
  }}
  .cs-kpis {{
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 0.85rem;
  }}
  .cs-kpi {{
    display: flex;
    flex-direction: column;
    justify-content: center;
    min-width: 0;
    min-height: 142px;
    border: 1px solid rgba(148, 163, 184, 0.24);
    border-radius: 14px;
    background: linear-gradient(145deg, rgba(30, 41, 59, 0.94), rgba(15, 23, 42, 0.97));
    padding: 1.05rem 1.15rem;
  }}
  .cs-kpi--incidents {{
    border-color: rgba(96, 165, 250, 0.62);
    background: linear-gradient(145deg, rgba(30, 58, 138, 0.64), rgba(15, 23, 42, 0.97));
    box-shadow: inset 0 1px 0 rgba(147, 197, 253, 0.3);
  }}
  .cs-kpi--incidents .cs-kpi-value {{
    color: #dbeafe;
  }}
  [data-testid="stVerticalBlockBorderWrapper"] {{
    border-color: rgba(148, 163, 184, 0.22) !important;
    background: rgba(15, 23, 42, 0.32);
  }}
  [data-testid="stMain"] h1,
  [data-testid="stMain"] h2,
  [data-testid="stMain"] h3 {{
    color: #f8fafc;
  }}
  [data-testid="stMain"] [data-testid="stCaptionContainer"],
  [data-testid="stMain"] [data-testid="stCaptionContainer"] p,
  [data-testid="stSidebar"] [data-testid="stCaptionContainer"],
  [data-testid="stSidebar"] [data-testid="stCaptionContainer"] p {{
    color: #cbd5e1 !important;
    opacity: 1 !important;
  }}
  .cs-kpi-label {{
    margin: 0;
    color: #cbd5e1;
    font-size: 0.76rem;
    font-weight: 700;
    letter-spacing: 0.09em;
    line-height: 1.35;
    text-transform: uppercase;
    overflow-wrap: anywhere;
  }}
  .cs-kpi-value {{
    margin: 0.55rem 0 0;
    color: #ffffff;
    font-size: clamp(1.75rem, 2.5vw, 2.5rem);
    font-weight: 750;
    line-height: 1.1;
    overflow-wrap: anywhere;
  }}
  .cs-kpi-value--long {{
    font-size: clamp(1.15rem, 1.65vw, 1.55rem);
    line-height: 1.2;
  }}
  .cs-kpi-subtitle {{
    margin: 0.5rem 0 0;
    color: #cbd5e1;
    font-size: 0.8rem;
    line-height: 1.4;
    overflow-wrap: anywhere;
  }}
  @container cs-kpis (max-width: 860px) {{
    .cs-kpis {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
    .cs-kpi {{ min-height: 126px; }}
  }}
  @container cs-kpis (max-width: 480px) {{
    .cs-kpis {{ grid-template-columns: minmax(0, 1fr); }}
  }}
  @media (max-width: 900px) {{
    .cs-kpis {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
    .cs-kpi {{ min-height: 126px; }}
  }}
  @media (max-width: 520px) {{
    .cs-panel-entete {{ padding: 0.9rem; gap: 0.75rem; }}
    .cs-kpis {{ gap: 0.65rem; }}
    .cs-kpi {{ min-height: 112px; padding: 0.8rem 0.85rem; }}
    .cs-kpi-label {{ font-size: 0.65rem; letter-spacing: 0.06em; }}
    .cs-kpi-value {{ font-size: clamp(1.35rem, 6vw, 1.75rem); margin-top: 0.4rem; }}
    .cs-kpi-value--long {{ font-size: 0.95rem; }}
    .cs-kpi-subtitle {{ font-size: 0.7rem; margin-top: 0.35rem; }}
    .cs-title-row {{ align-items: flex-start; gap: 0.45rem; }}
    .cs-title {{ font-size: clamp(1.45rem, 6.5vw, 1.85rem); }}
    .cs-badge {{ padding: 0.3rem 0.55rem; font-size: 0.6rem; }}
  }}
</style>
<section class="cs-dashboard-head cs-panel-entete" aria-label="Résumé du tableau de bord">
  <div class="cs-title-row">
    <div>
      <p class="cs-eyebrow">CRIMESCOPE · DAKAR</p>
      <h1 class="cs-title">CrimeScope Dakar</h1>
    </div>
    <span class="cs-badge{badge_classe}"><span class="cs-badge-dot"></span>{badge}</span>
  </div>
  <div class="cs-kpis">{cartes}</div>
</section>
"""


def bloc_couverture_communes(couverture, geographie) -> str:
    """Construit l'indicateur de couverture des communes par les incidents réels."""
    total = couverture.total_communes
    nb_couvertes = len(couverture.couvertes)
    nb_non_couvertes = len(couverture.non_couvertes)
    pourcentage = round(100 * nb_couvertes / total) if total else 0
    sans_commune = couverture.incidents_sans_commune
    if sans_commune > 0:
        texte_sans_commune = (
            f"{sans_commune} incident{'s' if sans_commune > 1 else ''} "
            "sans commune renseignée."
        )
    else:
        texte_sans_commune = "Aucun incident sans commune renseignée."

    departements_par_id = {
        departement.osm_id: departement.nom.removeprefix("Département de ")
        for departement in geographie.departements
    }
    communes_par_nom = {
        commune.nom: commune for commune in geographie.communes
    }
    groupes: dict[str, list[str]] = {}
    for nom in couverture.non_couvertes:
        commune = communes_par_nom.get(nom)
        departement = (
            departements_par_id.get(commune.departement_id, "Autre")
            if commune is not None
            else "Autre"
        )
        groupes.setdefault(departement, []).append(nom)
    if groupes:
        liste_non_couvertes = "".join(
            (
                "<li>"
                f"<strong>{html.escape(departement)}</strong> : "
                f"{html.escape(', '.join(sorted(noms)))}"
                "</li>"
            )
            for departement, noms in sorted(groupes.items())
        )
        contenu_liste = f"<ul>{liste_non_couvertes}</ul>"
    else:
        contenu_liste = (
            "<p>Toutes les communes OSM disposent au moins "
            "d’un incident documenté.</p>"
        )

    return f"""
<style>
  .cs-couverture {{
    margin: 1.25rem 0 0;
    border: 1px solid rgba(148, 163, 184, 0.18);
    border-radius: 12px;
    background: rgba(15, 23, 42, 0.6);
    padding: 1rem 1.1rem;
    color: #e2e8f0;
  }}
  .cs-couverture-entete {{
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 0.4rem 0.8rem;
  }}
  .cs-couverture-titre {{
    margin: 0;
    color: #f8fafc;
    font-size: 0.95rem;
    font-weight: 700;
  }}
  .cs-couverture-valeur {{
    color: #7dd3fc;
    font-size: 0.82rem;
    font-weight: 750;
  }}
  .cs-couverture-jauge {{
    height: 0.5rem;
    margin: 0.7rem 0 0.55rem;
    overflow: hidden;
    border-radius: 999px;
    background: rgba(148, 163, 184, 0.22);
  }}
  .cs-couverture-jauge span {{
    display: block;
    height: 100%;
    border-radius: 999px;
    background: linear-gradient(90deg, #2563eb, #38bdf8);
  }}
  .cs-couverture-detail {{
    margin: 0;
    color: #cbd5e1;
    font-size: 0.78rem;
    line-height: 1.5;
  }}
  .cs-couverture details {{
    margin-top: 0.65rem;
    color: #cbd5e1;
    font-size: 0.78rem;
  }}
  .cs-couverture summary {{
    cursor: pointer;
    color: #e2e8f0;
    font-weight: 650;
  }}
  .cs-couverture ul {{
    margin: 0.5rem 0 0;
    padding-left: 1.1rem;
    line-height: 1.55;
    overflow-wrap: anywhere;
  }}
  .cs-couverture li strong {{
    color: #f8fafc;
  }}
</style>
<section class="cs-couverture" aria-label="Couverture des communes">
  <div class="cs-couverture-entete">
    <h2 class="cs-couverture-titre">Couverture des communes</h2>
    <span class="cs-couverture-valeur">
      {nb_couvertes} / {total} communes couvertes
    </span>
  </div>
  <div class="cs-couverture-jauge" role="progressbar"
       aria-valuemin="0" aria-valuemax="{total}"
       aria-valuenow="{nb_couvertes}"
       aria-label="{nb_couvertes} communes couvertes sur {total}">
    <span style="width:{pourcentage}%"></span>
  </div>
  <p class="cs-couverture-detail">
    {nb_couvertes} communes couvertes sur {total} par au moins un incident réel
    documenté. {html.escape(texte_sans_commune)} Couverture calculée sur
    l’ensemble des incidents validés, indépendamment des filtres.
  </p>
  <details>
    <summary>
      Communes sans incident documenté ({nb_non_couvertes})
    </summary>
    {contenu_liste}
  </details>
</section>
"""


def bloc_sources_fraicheur(
    donnees: pd.DataFrame,
    donnees_unodc: pd.DataFrame,
    mode: str = MODE_DEMO,
    donnees_ansd: pd.DataFrame | None = None,
) -> str:
    """Construit le panneau de provenance et de fraîcheur des données."""
    est_reel = mode == MODE_REEL
    colonne_date = "date_evenement" if est_reel else "date"
    dates = (
        pd.to_datetime(donnees[colonne_date], utc=True, errors="coerce")
        if not donnees.empty
        else pd.Series(dtype="datetime64[ns, UTC]")
    )
    if est_reel:
        dates = dates.dt.tz_localize(None)
    else:
        dates = dates.dt.tz_convert("Africa/Dakar")
    debut = f"{dates.min():%d/%m/%Y}" if not dates.empty else "—"
    fin = f"{dates.max():%d/%m/%Y}" if not dates.empty else "—"
    annees_unodc = ", ".join(
        str(int(annee)) for annee in sorted(donnees_unodc["year"].unique())
    )
    annees_ansd = (
        ", ".join(
            str(int(annee)) for annee in sorted(donnees_ansd["annee"].unique())
        )
        if isinstance(donnees_ansd, pd.DataFrame) and not donnees_ansd.empty
        else "2023, 2024"
    )
    total = f"{len(donnees):,}".replace(",", " ")
    if est_reel:
        statut_incidents = "DONNÉES RÉELLES SOURCÉES"
        classe_statut = " cs-source-statut--reel"
        if len(donnees):
            detail_incidents = (
                f"{html.escape(total)} incidents réels sourcés · du {debut} au {fin} "
                "(date de l’événement). Chaque ligne conserve sa source, son lien "
                "et son statut de confirmation."
            )
        else:
            detail_incidents = (
                "Aucun incident réel renseigné pour l’instant. Le fichier "
                "data/incidents_reels.csv ne contient que son en-tête : aucune "
                "donnée de démonstration n’est utilisée à la place."
            )
    else:
        statut_incidents = "DONNÉES FICTIVES"
        classe_statut = ""
        detail_incidents = (
            f"{html.escape(total)} incidents fictifs · du {debut} au {fin} "
            "(heure de Dakar). Données de démonstration, non réelles."
        )
    return f"""
<style>
  .cs-sources {{
    container-type: inline-size;
    container-name: cs-sources;
    width: 100%;
    max-width: 100%;
    margin: 1.25rem 0 0;
    color: #e2e8f0;
  }}
  .cs-sources-titre {{
    margin: 0 0 0.7rem;
    color: #e2e8f0;
    font-size: 0.78rem;
    font-weight: 750;
    letter-spacing: 0.1em;
    text-transform: uppercase;
  }}
  .cs-sources-grille {{
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 0.85rem;
  }}
  .cs-source {{
    min-width: 0;
    border: 1px solid rgba(148, 163, 184, 0.16);
    border-radius: 12px;
    background: rgba(15, 23, 42, 0.72);
    padding: 0.9rem 1rem;
  }}
  .cs-source-entete {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 0.4rem 0.7rem;
  }}
  .cs-source-nom {{
    margin: 0;
    color: #f8fafc;
    font-size: 0.92rem;
    font-weight: 700;
  }}
  .cs-source-statut {{
    display: inline-flex;
    align-items: center;
    border: 1px solid rgba(245, 158, 11, 0.34);
    border-radius: 999px;
    background: rgba(245, 158, 11, 0.09);
    color: #fbbf24;
    padding: 0.15rem 0.5rem;
    font-size: 0.62rem;
    font-weight: 700;
    letter-spacing: 0.06em;
  }}
  .cs-source-statut--officiel {{
    border-color: rgba(56, 189, 248, 0.34);
    background: rgba(56, 189, 248, 0.09);
    color: #7dd3fc;
  }}
  .cs-source-statut--reel {{
    border-color: rgba(34, 197, 94, 0.34);
    background: rgba(34, 197, 94, 0.09);
    color: #86efac;
  }}
  .cs-source-detail {{
    margin: 0.5rem 0 0;
    color: #cbd5e1;
    font-size: 0.78rem;
    line-height: 1.45;
    overflow-wrap: anywhere;
  }}
  @container cs-sources (max-width: 860px) {{
    .cs-sources-grille {{ grid-template-columns: minmax(0, 1fr); }}
  }}
  @media (max-width: 900px) {{
    .cs-sources-grille {{ grid-template-columns: minmax(0, 1fr); }}
  }}
</style>
<section class="cs-sources" aria-label="Source et fraîcheur des données">
  <h2 class="cs-sources-titre">Source et fraîcheur des données</h2>
  <div class="cs-sources-grille">
    <article class="cs-source">
      <div class="cs-source-entete">
        <p class="cs-source-nom">
          {'Incidents réels sourcés' if est_reel else 'Incidents à Dakar'}
        </p>
        <span class="cs-source-statut{classe_statut}">{statut_incidents}</span>
      </div>
      <p class="cs-source-detail">
        {detail_incidents}
      </p>
    </article>
    <article class="cs-source">
      <div class="cs-source-entete">
        <p class="cs-source-nom">Veille presse — Sénégal</p>
        <span class="cs-source-statut">NON VÉRIFIÉ</span>
      </div>
      <p class="cs-source-detail">
        Titres et lieux détectés automatiquement, sans vérification.
        Aucun texte d’article n’est stocké et aucun lieu de presse n’est placé sur la carte.
      </p>
    </article>
    <article class="cs-source">
      <div class="cs-source-entete">
        <p class="cs-source-nom">UNODC &amp; ANSD</p>
        <span class="cs-source-statut cs-source-statut--officiel">STATISTIQUES OFFICIELLES</span>
      </div>
      <p class="cs-source-detail">
        UNODC pour le Sénégal (enquête sur les tendances de la criminalité,
        années {html.escape(annees_unodc)}) et ANSD pour la région de Dakar
        (interventions des sapeurs-pompiers, années {html.escape(annees_ansd)}).
        Ces séries ne décrivent pas les incidents réels de CrimeScope.
      </p>
    </article>
  </div>
</section>
"""


def bloc_filtres_actifs(
    filtres: list[tuple[str, list[str]]],
) -> str:
    """Construit le résumé accessible des filtres actifs."""
    actifs = [(nom, valeurs) for nom, valeurs in filtres if valeurs]
    if actifs:
        contenu = "".join(
            (
                '<span class="cs-filtre">'
                f'<span class="cs-filtre-nom">{html.escape(nom)}</span>'
                f'<span class="cs-filtre-valeurs">'
                f'{html.escape(", ".join(str(valeur) for valeur in valeurs))}'
                "</span></span>"
            )
            for nom, valeurs in actifs
        )
    else:
        contenu = '<span class="cs-filtre-aucun">Aucun filtre actif</span>'
    return f"""
<style>
  .cs-filtres-actifs {{
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.35rem 0.7rem;
    margin: 0;
    min-height: 2.4rem;
  }}
  .cs-filtres-titre {{
    color: #cbd5e1;
    font-size: 0.72rem;
    font-weight: 750;
    letter-spacing: 0.09em;
    text-transform: uppercase;
  }}
  .cs-filtres-liste {{
    display: flex;
    flex-wrap: wrap;
    gap: 0.4rem;
  }}
  .cs-filtre {{
    display: inline-flex;
    align-items: center;
    overflow: hidden;
    border: 1px solid rgba(37, 99, 235, 0.38);
    border-radius: 999px;
    background: rgba(37, 99, 235, 0.12);
    color: #e2e8f0;
    font-size: 0.76rem;
  }}
  .cs-filtre-nom {{
    background: rgba(37, 99, 235, 0.28);
    color: #bfdbfe;
    padding: 0.24rem 0.5rem;
    font-weight: 650;
  }}
  .cs-filtre-valeurs {{
    padding: 0.24rem 0.55rem 0.24rem 0.45rem;
    overflow-wrap: anywhere;
  }}
  .cs-filtre-aucun {{
    color: #cbd5e1;
    font-size: 0.78rem;
  }}
</style>
<section class="cs-filtres-actifs" aria-label="Filtres actifs">
  <span class="cs-filtres-titre">Filtres actifs</span>
  <div class="cs-filtres-liste">{contenu}</div>
</section>
"""


MESSAGE_ERREUR_SCOPIA = (
    "ScopIA n'a pas pu obtenir de réponse pour le moment. Vérifie ta "
    "connexion puis appuie sur « Réessayer »."
)

SCRIPT_SCOPIA_MOBILE = """
<script>
(function () {
  const doc = document;
  const win = window;
  if (win.__crimescopeScopiaInitialise) return;
  win.__crimescopeScopiaInitialise = true;

  function appliquerViewport() {
    const vv = win.visualViewport;
    const hauteur = vv ? vv.height : win.innerHeight;
    const haut = vv ? vv.offsetTop : 0;
    doc.documentElement.style.setProperty(
      "--scopia-vv-height",
      Math.max(240, Math.round(hauteur)) + "px"
    );
    doc.documentElement.style.setProperty(
      "--scopia-vv-top",
      Math.max(0, Math.round(haut)) + "px"
    );
  }

  function zonesMessages() {
    return doc.querySelectorAll(
      ".st-key-scopia_flottant_messages, .st-key-scopia_onglet_messages"
    );
  }

  const etatsZones = new WeakMap();
  let minuteur = null;

  function signatureZone(zone) {
    const messages = zone.querySelectorAll('[data-testid="stChatMessage"]');
    const dernier = messages[messages.length - 1];
    return {
      count: messages.length,
      taille: zone.scrollHeight,
      dernier: dernier ? (dernier.innerText || "").length : 0,
    };
  }

  function suivreBas(zone) {
    [0, 120, 300, 600, 1000].forEach(function (delai) {
      win.setTimeout(function () {
        if (zone.getAttribute("data-scopia-interagi") !== "1") {
          zone.scrollTop = zone.scrollHeight;
        }
      }, delai);
    });
  }

  function defilerZone(zone, forcer) {
    const messages = zone.querySelectorAll('[data-testid="stChatMessage"]');
    if (messages.length === 0) return;
    const precedent = etatsZones.get(zone);
    const courant = signatureZone(zone);
    const nouveauContenu =
      !precedent || precedent.count !== courant.count ||
      precedent.taille !== courant.taille ||
      precedent.dernier !== courant.dernier;
    etatsZones.set(zone, courant);
    if (messages.length <= 1) {
      if (
        forcer ||
        nouveauContenu ||
        zone.getAttribute("data-scopia-interagi") !== "1"
      ) {
        zone.scrollTop = 0;
      }
    } else if (forcer || nouveauContenu) {
      if (nouveauContenu) zone.removeAttribute("data-scopia-interagi");
      zone.scrollTop = zone.scrollHeight;
      suivreBas(zone);
    }
  }

  function appliquerEtat(forcer) {
    appliquerViewport();
    zonesMessages().forEach(function (zone) {
      defilerZone(zone, forcer);
    });
  }

  function planifier(delai, forcer) {
    if (minuteur) win.clearTimeout(minuteur);
    minuteur = win.setTimeout(function () {
      win.requestAnimationFrame(function () {
        appliquerEtat(forcer === true);
      });
    }, delai || 0);
  }

  win.addEventListener("resize", function () { planifier(120, true); }, {
    passive: true,
  });
  if (win.visualViewport) {
    win.visualViewport.addEventListener("resize", function () {
      planifier(120, true);
    }, { passive: true });
    win.visualViewport.addEventListener("scroll", function () {
      appliquerViewport();
    }, { passive: true });
  }

  doc.addEventListener("focusin", function (evenement) {
    const cible = evenement.target;
    if (!cible || cible.getAttribute("data-testid") !== "stChatInputTextArea") {
      return;
    }
    win.setTimeout(function () {
      appliquerViewport();
      if (cible.scrollIntoView) cible.scrollIntoView({ block: "nearest" });
      appliquerEtat(true);
    }, 180);
  }, true);

  const zonesConnues = new WeakSet();
  const observateurTaille =
    typeof ResizeObserver !== "undefined"
      ? new ResizeObserver(function () {
          planifier(120, true);
        })
      : null;
  const observateurVisibilite =
    typeof IntersectionObserver !== "undefined"
      ? new IntersectionObserver(
          function (entrees) {
            entrees.forEach(function (entree) {
              if (!entree.isIntersecting) return;
              const zone = entree.target;
              [400, 850].forEach(function (delai) {
                win.setTimeout(function () {
                  if (zone.getAttribute("data-scopia-interagi") !== "1") {
                    defilerZone(zone, true);
                  }
                }, delai);
              });
            });
          },
          { threshold: 0.05 }
        )
      : null;

  function suivreZones() {
    zonesMessages().forEach(function (zone) {
      if (zonesConnues.has(zone)) return;
      zonesConnues.add(zone);
      if (observateurTaille) observateurTaille.observe(zone);
      if (observateurVisibilite) observateurVisibilite.observe(zone);
      [450, 1000].forEach(function (delai) {
        win.setTimeout(function () {
          if (zone.getAttribute("data-scopia-interagi") !== "1") {
            defilerZone(zone, true);
          }
        }, delai);
      });
    });
  }

  function marquerInteraction(evenement) {
    const cible = evenement.target;
    if (!cible || !cible.closest) return;
    const zone = cible.closest(
      ".st-key-scopia_flottant_messages, .st-key-scopia_onglet_messages"
    );
    if (zone) zone.setAttribute("data-scopia-interagi", "1");
  }
  doc.addEventListener("wheel", marquerInteraction, {
    capture: true,
    passive: true,
  });
  doc.addEventListener("touchstart", marquerInteraction, {
    capture: true,
    passive: true,
  });
  doc.addEventListener("pointerdown", marquerInteraction, {
    capture: true,
    passive: true,
  });

  const observateur = new MutationObserver(function () {
    suivreZones();
    planifier(180, false);
  });
  suivreZones();
  observateur.observe(doc.body, { childList: true, subtree: true });
  planifier(0, true);
  win.setTimeout(function () {
    suivreZones();
    appliquerEtat(true);
  }, 600);
})();
</script>
"""


def configuration_scopia() -> scopia.ConfigurationScopia:
    """Lit les Secrets Streamlit sans jamais afficher ni journaliser de clé."""
    try:
        return scopia.charger_configuration(st.secrets)
    except Exception:
        return scopia.charger_configuration({})


def _initialiser_scopia() -> scopia.ConfigurationScopia:
    configuration = configuration_scopia()
    if "scopia_historique" not in st.session_state:
        st.session_state["scopia_historique"] = [
            {"role": "assistant", "content": scopia.message_accueil()}
        ]
    return configuration


def _reessayer_scopia() -> None:
    historique = st.session_state.get("scopia_historique", [])
    if (
        len(historique) < 2
        or historique[-1].get("role") != "assistant"
        or historique[-1].get("content") != MESSAGE_ERREUR_SCOPIA
        or historique[-2].get("role") != "user"
    ):
        return
    question = historique[-2].get("content", "")
    historique.pop()
    st.session_state["scopia_historique"] = historique
    st.session_state["scopia_question_en_attente"] = question


def _afficher_historique_scopia(prefix: str = "onglet") -> None:
    historique = st.session_state.get("scopia_historique", [])
    for index, message in enumerate(historique):
        avatar = str(LOGO_FAVICON) if message["role"] == "assistant" else None
        with st.chat_message(message["role"], avatar=avatar):
            st.markdown(message["content"])
            if (
                message["role"] == "assistant"
                and message["content"] == MESSAGE_ERREUR_SCOPIA
                and index == len(historique) - 1
            ):
                st.button(
                    "Réessayer",
                    key=f"scopia_reessayer_{prefix}",
                    icon=":material/refresh:",
                    on_click=_reessayer_scopia,
                )


def _afficher_suggestions_scopia(
    *,
    filtre: pd.DataFrame,
    mode: str,
    donnees_unodc: pd.DataFrame,
    configuration: scopia.ConfigurationScopia,
) -> None:
    suggestions = (
        ("Combien d'incidents ?", "scopia_q1"),
        ("Quelles communes ?", "scopia_q2"),
        ("D'où viennent les données ?", "scopia_q3"),
    )
    with st.container(key="scopia_suggestions"):
        colonnes = st.columns(3, gap="small")
        for colonne, (libelle, cle) in zip(colonnes, suggestions):
            with colonne:
                if st.button(libelle, key=cle):
                    _traiter_question_scopia(
                        libelle,
                        filtre=filtre,
                        mode=mode,
                        donnees_unodc=donnees_unodc,
                        configuration=configuration,
                    )


def _traiter_question_scopia(
    question: str,
    *,
    filtre: pd.DataFrame,
    mode: str,
    donnees_unodc: pd.DataFrame,
    configuration: scopia.ConfigurationScopia,
) -> None:
    question = str(question or "").strip()
    if not question:
        return
    if st.session_state.get("scopia_question_en_attente"):
        return
    st.session_state.setdefault("scopia_historique", [])
    st.session_state["scopia_historique"].append(
        {"role": "user", "content": question}
    )
    st.session_state["scopia_question_en_attente"] = question
    st.rerun(scope="fragment")


def _calculer_reponse_scopia(
    question: str,
    *,
    filtre: pd.DataFrame,
    mode: str,
    donnees_unodc: pd.DataFrame,
    configuration: scopia.ConfigurationScopia,
) -> str:
    horodatages = st.session_state.get("scopia_horodatages", [])
    autorise, horodatages = scopia.autoriser_question(
        horodatages,
        configuration.limite_questions,
        configuration.fenetre_secondes,
    )
    st.session_state["scopia_horodatages"] = horodatages
    if not autorise:
        return scopia.MESSAGE_LIMITE
    try:
        articles = None
        monde = None
        if scopia.question_concerne_monde(question):
            try:
                monde = world_intel.construire_contexte_monde(question)
            except Exception:
                monde = None
        elif scopia.question_concerne_presse(question):
            try:
                articles, _, _ = charger_veille_presse()
            except Exception:
                articles = []
        contexte = scopia.construire_contexte(
            filtre,
            mode="demo" if mode == MODE_DEMO else "reel",
            donnees_unodc=donnees_unodc,
        )
        return scopia.repondre(
            question,
            contexte=contexte,
            configuration=configuration,
            articles=articles,
            monde=monde,
        )
    except Exception:
        return MESSAGE_ERREUR_SCOPIA


def _afficher_reponse_en_attente(
    *,
    filtre: pd.DataFrame,
    mode: str,
    donnees_unodc: pd.DataFrame,
    configuration: scopia.ConfigurationScopia,
) -> None:
    question = st.session_state.pop("scopia_question_en_attente", None)
    if not question:
        return
    with st.chat_message("assistant", avatar=str(LOGO_FAVICON)):
        st.markdown(
            '<div class="scopia-statut-ecriture" role="status" '
            'aria-live="polite">ScopIA écrit…</div>',
            unsafe_allow_html=True,
        )
        reponse = _calculer_reponse_scopia(
            question,
            filtre=filtre,
            mode=mode,
            donnees_unodc=donnees_unodc,
            configuration=configuration,
        )
    st.session_state["scopia_historique"].append(
        {"role": "assistant", "content": reponse}
    )
    st.rerun()


def _injecter_script_scopia() -> None:
    st.html(SCRIPT_SCOPIA_MOBILE, unsafe_allow_javascript=True)


@st.fragment
def afficher_scopia(
    filtre: pd.DataFrame,
    *,
    mode: str,
    donnees_unodc: pd.DataFrame,
) -> None:
    """Affiche l'onglet de discussion ScopIA sans enregistrer les questions."""
    st.markdown(
        '<div class="scopia-titre-onglet">'
        '<span class="scopia-logo-cadre">'
        f'<img class="scopia-titre-logo" src="{LOGO_ICONE_DATA_URI}" '
        'alt="Logo CrimeScope">'
        "</span>"
        "<h3>ScopIA — assistant de CrimeScope</h3>"
        "</div>",
        unsafe_allow_html=True,
    )
    configuration = _initialiser_scopia()
    with st.container(height=460, key="scopia_onglet_messages"):
        _afficher_historique_scopia("onglet")
        _afficher_reponse_en_attente(
            filtre=filtre,
            mode=mode,
            donnees_unodc=donnees_unodc,
            configuration=configuration,
        )

    with st.expander(
        "Fournisseurs d'IA, limites et confidentialité",
        icon=":material/privacy_tip:",
    ):
        st.markdown("**Fournisseurs d'IA proposés et usage des messages**")
        for fournisseur in scopia.decrire_fournisseurs():
            st.markdown(
                f"**{fournisseur['nom']}** — offre gratuite : "
                f"{fournisseur['limite_gratuite']}. Usage des messages : "
                f"{fournisseur['usage_donnees']}."
            )
        st.markdown(
            "Le fournisseur et la clé se configurent dans les Secrets Streamlit "
            "(`[scopia]`), jamais dans le code ni sur GitHub. Sans clé ou si le "
            "quota est épuisé, ScopIA reste disponible pour les réponses "
            "calculées sur les données. Aucune question n'est enregistrée en "
            "base ni sur disque : l'historique reste dans la session."
        )

    question = st.chat_input(
        "Pose ta question à ScopIA…",
        key="scopia_chat_input",
    )
    st.caption(scopia.RAPPEL_URGENCE)
    if question:
        _traiter_question_scopia(
            question,
            filtre=filtre,
            mode=mode,
            donnees_unodc=donnees_unodc,
            configuration=configuration,
        )


STYLE_SCOPIA_FLOTTANT = """<style>
  .st-key-scopia_flottant {
    position: fixed !important;
    right: 1rem;
    bottom: calc(1.25rem + env(safe-area-inset-bottom, 0px));
    z-index: 2147483647;
    width: auto !important;
    max-width: min(400px, calc(100vw - 1.5rem));
    margin: 0 !important;
  }
  .st-key-scopia_flottant:has(.st-key-scopia_flottant_ouvrir) {
    bottom: calc(5rem + env(safe-area-inset-bottom, 0px));
  }
  .st-key-scopia_flottant_ouvrir {
    width: 60px !important;
    margin: 0 !important;
    padding: 0 !important;
  }
  .st-key-scopia_flottant_ouvrir button {
    position: relative !important;
    display: inline-flex !important;
    align-items: center !important;
    justify-content: center !important;
    width: 60px !important;
    min-width: 60px !important;
    height: 60px !important;
    min-height: 60px !important;
    padding: 0 !important;
    margin: 0 !important;
    gap: 0 !important;
    border: 0 !important;
    border-radius: 50% !important;
    background: linear-gradient(135deg, #1D4ED8, #0369A1) !important;
    color: #FFFFFF !important;
    line-height: 0 !important;
    overflow: hidden !important;
    box-shadow:
      0 12px 28px rgba(2, 6, 23, 0.55),
      0 0 0 1px rgba(191, 219, 254, 0.28) !important;
  }
  .st-key-scopia_flottant_ouvrir button:hover {
    filter: brightness(1.08);
  }
  .st-key-scopia_flottant_ouvrir button > div,
  .st-key-scopia_flottant_ouvrir button [data-testid="stIconMaterial"],
  .st-key-scopia_flottant_ouvrir button [data-testid="stMarkdownContainer"] {
    position: absolute !important;
    width: 1px !important;
    height: 1px !important;
    overflow: hidden !important;
    clip-path: inset(50%) !important;
    white-space: nowrap !important;
    margin: 0 !important;
    padding: 0 !important;
  }
  .st-key-scopia_flottant_ouvrir button::before {
    content: "";
    display: block;
    flex: 0 0 32px;
    width: 32px;
    height: 32px;
    margin: 0;
    padding: 0;
    background: url("__SCOPIA_FAVICON__") center / contain no-repeat;
  }
  .st-key-scopia_flottant_panneau {
    flex: 0 0 auto !important;
    width: min(400px, calc(100vw - 1.5rem)) !important;
    margin: 0 !important;
    height: min(680px, calc(100vh - 2rem));
    height: min(680px, calc(100dvh - 2rem));
    height: min(680px, calc(var(--scopia-vv-height, 100dvh) - 2rem)) !important;
    max-height: calc(100vh - 2rem);
    max-height: calc(100dvh - 2rem);
    max-height: calc(var(--scopia-vv-height, 100dvh) - 2rem) !important;
    display: flex !important;
    flex-direction: column !important;
    gap: 0.5rem !important;
    overflow: hidden !important;
    border: 1px solid rgba(148, 163, 184, 0.28) !important;
    border-radius: 18px !important;
    background: #0B1220 !important;
    box-shadow: 0 24px 60px rgba(2, 6, 23, 0.68) !important;
    padding: 0.75rem !important;
    box-sizing: border-box !important;
  }
  .st-key-scopia_flottant_panneau > [data-testid="stLayoutWrapper"],
  .st-key-scopia_flottant_panneau > [data-testid="stElementContainer"] {
    flex-shrink: 0 !important;
  }
  .st-key-scopia_flottant_panneau > [data-testid="stLayoutWrapper"]:has(
    .st-key-scopia_flottant_zone_messages
  ) {
    flex: 1 1 0% !important;
    min-height: 0 !important;
    height: auto !important;
    width: 100% !important;
    display: flex !important;
    overflow: hidden !important;
  }
  .st-key-scopia_flottant_zone_messages,
  .st-key-scopia_flottant_zone_messages > [data-testid="stVerticalBlock"] {
    flex: 1 1 auto !important;
    min-height: 0 !important;
    height: 100% !important;
    width: 100% !important;
    display: flex !important;
    flex-direction: column !important;
    overflow: hidden !important;
  }
  .st-key-scopia_flottant_zone_messages > [data-testid="stLayoutWrapper"] {
    flex: 1 1 auto !important;
    min-height: 0 !important;
    height: 100% !important;
    width: 100% !important;
    display: flex !important;
    overflow: hidden !important;
  }
  .st-key-scopia_flottant_messages {
    flex: 1 1 auto !important;
    min-height: 0 !important;
    height: 100% !important;
    max-height: 100% !important;
    width: 100% !important;
    overflow-y: auto !important;
    overflow-x: hidden !important;
    -webkit-overflow-scrolling: touch;
    padding: 0 0.2rem 0.15rem 0 !important;
    border: 0 !important;
    background: transparent !important;
    scrollbar-width: thin;
    scrollbar-color: rgba(148, 163, 184, 0.45) transparent;
  }
  .st-key-scopia_flottant_messages,
  .st-key-scopia_onglet_messages {
    border: 0 !important;
    background: transparent !important;
    padding: 0 0.2rem 0.15rem 0 !important;
    overflow-y: auto !important;
    overscroll-behavior: contain;
    max-width: 100% !important;
    scrollbar-width: thin;
    scrollbar-color: rgba(148, 163, 184, 0.45) transparent;
  }
  .st-key-scopia_flottant_messages [data-testid="stChatMessage"],
  .st-key-scopia_onglet_messages [data-testid="stChatMessage"] {
    display: flex !important;
    align-items: flex-start !important;
    gap: 0.5rem !important;
    width: fit-content !important;
    max-width: 92% !important;
    margin: 0 0 0.55rem 0 !important;
    padding: 0.62rem 0.72rem !important;
    border: 1px solid rgba(148, 163, 184, 0.22) !important;
    border-radius: 14px 14px 14px 4px !important;
    background: rgba(30, 41, 59, 0.78) !important;
    color: #F1F5F9 !important;
    box-sizing: border-box !important;
    overflow-wrap: anywhere;
  }
  .st-key-scopia_flottant_messages [data-testid="stChatMessage"],
  .st-key-scopia_onglet_messages [data-testid="stChatMessage"] {
    height: auto !important;
    max-height: none !important;
    overflow: visible !important;
  }
  .st-key-scopia_flottant_messages [data-testid="stChatMessageContent"],
  .st-key-scopia_onglet_messages [data-testid="stChatMessageContent"],
  .st-key-scopia_flottant_messages [data-testid="stChatMessageContent"] .stMarkdown,
  .st-key-scopia_onglet_messages [data-testid="stChatMessageContent"] .stMarkdown,
  .st-key-scopia_flottant_messages
    [data-testid="stChatMessageContent"] [data-testid="stMarkdownContainer"],
  .st-key-scopia_onglet_messages
    [data-testid="stChatMessageContent"] [data-testid="stMarkdownContainer"] {
    height: auto !important;
    max-height: none !important;
    overflow: visible !important;
  }
  .st-key-scopia_flottant_messages
    [data-testid="stChatMessageContent"] [data-testid="stMarkdownContainer"],
  .st-key-scopia_onglet_messages
    [data-testid="stChatMessageContent"] [data-testid="stMarkdownContainer"] {
    margin: 0 !important;
  }
  .st-key-scopia_flottant_messages [data-testid="stChatMessage"]:has(
    [data-testid="stChatMessageAvatarUser"]
  ),
  .st-key-scopia_onglet_messages [data-testid="stChatMessage"]:has(
    [data-testid="stChatMessageAvatarUser"]
  ) {
    flex-direction: row-reverse !important;
    margin-left: auto !important;
    margin-right: 0 !important;
    border-color: rgba(191, 219, 254, 0.4) !important;
    border-radius: 14px 14px 4px 14px !important;
    background: #1D4ED8 !important;
    color: #FFFFFF !important;
  }
  .st-key-scopia_flottant_messages [data-testid="stChatMessage"]:has(
    [class*="st-key-scopia_reessayer"]
  ),
  .st-key-scopia_onglet_messages [data-testid="stChatMessage"]:has(
    [class*="st-key-scopia_reessayer"]
  ) {
    border-color: rgba(252, 165, 165, 0.55) !important;
    background: rgba(127, 29, 29, 0.28) !important;
  }
  .st-key-scopia_flottant_messages [data-testid="stChatMessageAvatarImage"],
  .st-key-scopia_onglet_messages [data-testid="stChatMessageAvatarImage"] {
    flex: 0 0 30px !important;
    width: 30px !important;
    height: 30px !important;
    margin: 0 !important;
    border-radius: 8px !important;
    object-fit: contain !important;
    background: #0B1220 !important;
  }
  .st-key-scopia_flottant_messages [data-testid="stChatMessageAvatarUser"],
  .st-key-scopia_onglet_messages [data-testid="stChatMessageAvatarUser"] {
    flex: 0 0 28px !important;
    width: 28px !important;
    height: 28px !important;
    min-width: 28px !important;
    margin: 0 !important;
    border-radius: 50% !important;
    background: #1E3A8A !important;
    color: #DBEAFE !important;
  }
  .st-key-scopia_flottant_messages [data-testid="stChatMessageContent"],
  .st-key-scopia_onglet_messages [data-testid="stChatMessageContent"] {
    min-width: 0 !important;
    flex: 1 1 auto !important;
    color: inherit !important;
  }
  .st-key-scopia_flottant_messages [data-testid="stChatMessageContent"] p,
  .st-key-scopia_onglet_messages [data-testid="stChatMessageContent"] p {
    margin: 0 0 0.45rem !important;
    color: inherit !important;
    font-size: 0.88rem !important;
    line-height: 1.45 !important;
  }
  .st-key-scopia_flottant_messages
    [data-testid="stChatMessageContent"] p:last-child,
  .st-key-scopia_onglet_messages
    [data-testid="stChatMessageContent"] p:last-child {
    margin-bottom: 0 !important;
  }
  .st-key-scopia_flottant_messages [data-testid="stChatMessageContent"] ul,
  .st-key-scopia_flottant_messages [data-testid="stChatMessageContent"] ol,
  .st-key-scopia_onglet_messages [data-testid="stChatMessageContent"] ul,
  .st-key-scopia_onglet_messages [data-testid="stChatMessageContent"] ol {
    margin: 0.25rem 0 0.45rem !important;
    padding-left: 1.1rem !important;
  }
  .st-key-scopia_flottant_messages [data-testid="stChatMessageContent"] li,
  .st-key-scopia_onglet_messages [data-testid="stChatMessageContent"] li {
    margin: 0.16rem 0 !important;
    font-size: 0.86rem !important;
    line-height: 1.42 !important;
  }
  .st-key-scopia_flottant_messages [data-testid="stChatMessageContent"] a,
  .st-key-scopia_onglet_messages [data-testid="stChatMessageContent"] a {
    color: #93C5FD !important;
    text-decoration: underline;
    overflow-wrap: anywhere;
    word-break: break-word;
  }
  .st-key-scopia_flottant_messages
    [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) a,
  .st-key-scopia_onglet_messages
    [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) a {
    color: #FFFFFF !important;
  }
  .scopia-statut-ecriture {
    display: inline-flex;
    align-items: center;
    gap: 0.45rem;
    color: #E2E8F0;
    font-size: 0.86rem;
    line-height: 1.35;
  }
  .scopia-statut-ecriture::before {
    content: "";
    width: 0.5rem;
    height: 0.5rem;
    border-radius: 50%;
    background: #60A5FA;
    animation: scopia-pulse 1s ease-in-out infinite;
  }
  @keyframes scopia-pulse {
    0%, 100% { opacity: 0.35; transform: scale(0.85); }
    50% { opacity: 1; transform: scale(1); }
  }
  .st-key-scopia_suggestions {
    width: 100% !important;
    margin: 0.15rem 0 0.35rem !important;
  }
  .st-key-scopia_suggestions [data-testid="stHorizontalBlock"] {
    display: flex !important;
    flex-wrap: nowrap !important;
    align-items: stretch !important;
    gap: 8px !important;
    width: 100% !important;
  }
  .st-key-scopia_suggestions [data-testid="stHorizontalBlock"] > div {
    flex: 1 1 0% !important;
    min-width: 0 !important;
    width: auto !important;
    max-width: none !important;
  }
  .st-key-scopia_q1,
  .st-key-scopia_q2,
  .st-key-scopia_q3 {
    width: 100% !important;
    min-width: 0 !important;
  }
  .st-key-scopia_q1 button,
  .st-key-scopia_q2 button,
  .st-key-scopia_q3 button {
    width: 100% !important;
    height: auto !important;
    min-height: 44px !important;
    display: flex !important;
    align-items: center !important;
    justify-content: center !important;
    padding: 0.4rem 0.3rem !important;
    border: 1px solid rgba(148, 163, 184, 0.34) !important;
    border-radius: 10px !important;
    background: rgba(30, 41, 59, 0.82) !important;
    color: #F1F5F9 !important;
    font-size: 0.72rem !important;
    font-weight: 650 !important;
    line-height: 1.25 !important;
    white-space: normal !important;
    text-align: center !important;
  }
  .st-key-scopia_q1 button:hover,
  .st-key-scopia_q2 button:hover,
  .st-key-scopia_q3 button:hover {
    border-color: #60A5FA !important;
    background: rgba(37, 99, 235, 0.38) !important;
  }
  .st-key-scopia_q1 button [data-testid="stMarkdownContainer"],
  .st-key-scopia_q2 button [data-testid="stMarkdownContainer"],
  .st-key-scopia_q3 button [data-testid="stMarkdownContainer"] {
    overflow: visible !important;
    text-overflow: clip !important;
    white-space: normal !important;
    max-width: 100% !important;
  }
  .st-key-scopia_q1 button p,
  .st-key-scopia_q2 button p,
  .st-key-scopia_q3 button p {
    margin: 0 !important;
    color: inherit !important;
    font-size: inherit !important;
    line-height: inherit !important;
    white-space: normal !important;
    overflow: visible !important;
    text-overflow: clip !important;
    text-align: center !important;
  }
  [class*="st-key-scopia_reessayer"] button {
    width: auto !important;
    min-height: 44px !important;
    display: inline-flex !important;
    align-items: center !important;
    justify-content: center !important;
    gap: 0.4rem !important;
    margin-top: 0.25rem !important;
    padding: 0.5rem 0.9rem !important;
    border: 0 !important;
    border-radius: 10px !important;
    background: #2563EB !important;
    color: #FFFFFF !important;
    font-size: 0.84rem !important;
    font-weight: 700 !important;
  }
  [class*="st-key-scopia_reessayer"] button:hover {
    background: #1D4ED8 !important;
  }
  .st-key-scopia_flottant_panneau [data-testid="stChatInput"] > div,
  .st-key-scopia_chat_input [data-testid="stChatInput"] > div {
    border: 1px solid rgba(148, 163, 184, 0.32) !important;
    border-radius: 12px !important;
    background: #0F172A !important;
    box-shadow: none !important;
  }
  .st-key-scopia_flottant_panneau [data-testid="stChatInput"] > div:focus-within,
  .st-key-scopia_chat_input [data-testid="stChatInput"] > div:focus-within {
    border-color: #60A5FA !important;
    box-shadow: 0 0 0 2px rgba(96, 165, 250, 0.25) !important;
  }
  .st-key-scopia_flottant_panneau [data-testid="stChatInputTextArea"],
  .st-key-scopia_chat_input [data-testid="stChatInputTextArea"] {
    color: #F8FAFC !important;
    caret-color: #60A5FA !important;
  }
  .st-key-scopia_flottant_panneau [data-testid="stChatInputTextArea"]::placeholder,
  .st-key-scopia_chat_input [data-testid="stChatInputTextArea"]::placeholder {
    color: #94A3B8 !important;
    opacity: 1 !important;
  }
  .st-key-scopia_flottant_panneau [data-testid="stChatInputSubmitButton"],
  .st-key-scopia_chat_input [data-testid="stChatInputSubmitButton"] {
    width: 44px !important;
    min-width: 44px !important;
    height: 44px !important;
    min-height: 44px !important;
    display: inline-flex !important;
    align-items: center !important;
    justify-content: center !important;
    padding: 0 !important;
    border-radius: 10px !important;
    background: #2563EB !important;
    color: #FFFFFF !important;
  }
  .st-key-scopia_flottant_panneau [data-testid="stChatInputSubmitButton"]:hover,
  .st-key-scopia_chat_input [data-testid="stChatInputSubmitButton"]:hover {
    background: #1D4ED8 !important;
  }
  .st-key-scopia_flottant_fermer button {
    width: 44px !important;
    min-width: 44px !important;
    height: 44px !important;
    min-height: 44px !important;
    display: inline-flex !important;
    align-items: center !important;
    justify-content: center !important;
    padding: 0 !important;
    font-weight: 750 !important;
    background: rgba(11, 18, 32, 0.28) !important;
    color: #FFFFFF !important;
    border: 1px solid rgba(255, 255, 255, 0.5) !important;
    border-radius: 12px !important;
  }
  .st-key-scopia_flottant_fermer button:hover {
    background: rgba(11, 18, 32, 0.48) !important;
  }
  .st-key-scopia_flottant_fermer button [data-testid="stIconMaterial"] {
    font-size: 1.35rem !important;
  }
  .st-key-scopia_flottant_entete {
    width: 100% !important;
    min-height: 60px !important;
    display: flex !important;
    align-items: center !important;
    justify-content: space-between !important;
    gap: 0.5rem !important;
    box-sizing: border-box;
    background: linear-gradient(135deg, #1D4ED8, #0369A1);
    padding: 0.5rem 0.65rem;
    border-radius: 14px;
    margin-bottom: 0 !important;
    flex-shrink: 0 !important;
  }
  .st-key-scopia_flottant_entete > div:first-child {
    flex: 1 1 auto !important;
    min-width: 0 !important;
  }
  .st-key-scopia_flottant_entete > div:last-child {
    flex: 0 0 auto !important;
  }
  .st-key-scopia_flottant_entete [data-testid="stMarkdown"] {
    height: 44px !important;
    min-height: 44px !important;
    display: flex !important;
    align-items: center !important;
  }
  .scopia-header {
    display: flex;
    align-items: center;
    gap: 0.6rem;
    min-width: 0;
    width: 100%;
    height: 100%;
  }
  .scopia-titres {
    min-width: 0;
    flex: 1 1 auto;
  }
  .scopia-titre-onglet {
    display: flex;
    align-items: center;
    gap: 0.65rem;
    margin: 0.2rem 0 0.6rem;
    min-width: 0;
  }
  .scopia-titre-onglet h3 {
    margin: 0;
    padding: 0;
    font-size: 1.3rem;
    font-weight: 700;
    min-width: 0;
    overflow-wrap: anywhere;
  }
  .scopia-logo-cadre,
  .scopia-avatar-cadre {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    flex: 0 0 44px;
    width: 44px;
    height: 44px;
    padding: 2px;
    box-sizing: border-box;
    border-radius: 12px;
    background: #0B1220;
    overflow: hidden;
    box-shadow: 0 4px 14px rgba(2, 6, 23, 0.35);
  }
  .scopia-logo-cadre {
    flex-basis: 48px;
    width: 48px;
    height: 48px;
    border-radius: 13px;
  }
  .scopia-avatar,
  .scopia-titre-logo {
    display: block !important;
    width: 100% !important;
    height: 100% !important;
    max-width: 100% !important;
    max-height: 100% !important;
    object-fit: contain !important;
    object-position: center center !important;
    border-radius: 10px;
    background: #0B1220;
    margin: 0 auto !important;
    flex-shrink: 0;
    box-shadow: none !important;
  }
  .scopia-nom {
    color: #FFFFFF;
    font-size: 1rem;
    font-weight: 700;
    line-height: 1.15;
  }
  .scopia-sous {
    color: #FFFFFF;
    font-size: 0.78rem;
    line-height: 1.2;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .st-key-scopia_flottant_panneau [data-testid="stCaptionContainer"],
  .st-key-scopia_flottant_panneau [data-testid="stCaptionContainer"] p {
    margin: 0 !important;
    padding: 0 0.15rem 0.1rem !important;
    color: #CBD5E1 !important;
    font-size: 0.72rem !important;
    line-height: 1.35 !important;
    text-align: center !important;
    white-space: normal !important;
    overflow: visible !important;
    overflow-wrap: anywhere !important;
  }
  .st-key-scopia_flottant_panneau [data-testid="stCaptionContainer"] {
    flex-shrink: 0 !important;
  }
  .st-key-scopia_flottant_panneau,
  .st-key-scopia_onglet_messages,
  .st-key-scopia_suggestions {
    accent-color: #2563EB;
  }
  .st-key-scopia_flottant_panneau button:focus-visible,
  .st-key-scopia_flottant_panneau a:focus-visible,
  .st-key-scopia_onglet_messages button:focus-visible,
  .st-key-scopia_onglet_messages a:focus-visible,
  .st-key-scopia_chat_input button:focus-visible,
  .st-key-scopia_flottant_ouvrir button:focus-visible {
    outline: 3px solid #FBBF24 !important;
    outline-offset: 2px !important;
  }
  @media (prefers-reduced-motion: reduce) {
    .scopia-statut-ecriture::before { animation: none; }
  }
  @media (max-width: 640px) {
    .st-key-scopia_flottant {
      right: 0.75rem;
      bottom: calc(5rem + env(safe-area-inset-bottom, 0px));
      max-width: calc(100vw - 1.5rem);
    }
    .st-key-scopia_flottant_ouvrir button {
      width: 60px !important;
      min-width: 60px !important;
      height: 60px !important;
      min-height: 60px !important;
    }
    .st-key-scopia_flottant:has(.st-key-scopia_flottant_panneau) {
      top: var(--scopia-vv-top, 0px) !important;
      right: 0 !important;
      bottom: auto !important;
      left: 0 !important;
      width: 100vw !important;
      max-width: 100vw !important;
      height: var(--scopia-vv-height, 100dvh) !important;
      max-height: var(--scopia-vv-height, 100dvh) !important;
      min-height: 0 !important;
      z-index: 999995 !important;
      overflow: hidden !important;
      background: #0B1220;
    }
    .st-key-scopia_flottant:has(.st-key-scopia_flottant_panneau) > div {
      width: 100% !important;
      max-width: 100% !important;
    }
    .st-key-scopia_flottant:has(.st-key-scopia_flottant_panneau)
      > [data-testid="stLayoutWrapper"] {
      flex: 1 1 auto !important;
      min-height: 0 !important;
      height: 100% !important;
      max-width: 100% !important;
      display: flex !important;
      flex-direction: column !important;
      overflow: hidden !important;
    }
    .st-key-scopia_flottant:has(.st-key-scopia_flottant_panneau)
      > [data-testid="stLayoutWrapper"] > .st-key-scopia_flottant_panneau {
      flex: 1 1 auto !important;
      height: 100% !important;
      max-height: 100% !important;
      min-height: 0 !important;
    }
    .st-key-scopia_flottant_panneau {
      width: 100% !important;
      max-width: 100% !important;
      height: 100% !important;
      max-height: 100% !important;
      min-height: 0 !important;
      margin: 0 !important;
      padding: 0.5rem 0.7rem 0.45rem !important;
      padding-top: calc(0.5rem + env(safe-area-inset-top, 0px)) !important;
      padding-bottom: calc(0.45rem + env(safe-area-inset-bottom, 0px)) !important;
      border: 0 !important;
      border-radius: 0 !important;
      box-shadow: none !important;
      display: flex !important;
      flex-direction: column !important;
      gap: 0.45rem !important;
      overflow: hidden !important;
      box-sizing: border-box !important;
    }
    .st-key-scopia_flottant_panneau > [data-testid="stLayoutWrapper"],
    .st-key-scopia_flottant_panneau > [data-testid="stElementContainer"] {
      flex-shrink: 0 !important;
    }
    .st-key-scopia_flottant_panneau > [data-testid="stLayoutWrapper"]:has(
      .st-key-scopia_flottant_zone_messages
    ) {
      flex: 1 1 0% !important;
      min-height: 0 !important;
      height: auto !important;
      width: 100% !important;
      display: flex !important;
      overflow: hidden !important;
    }
    .st-key-scopia_flottant_zone_messages,
    .st-key-scopia_flottant_zone_messages > [data-testid="stVerticalBlock"] {
      flex: 1 1 auto !important;
      min-height: 0 !important;
      height: 100% !important;
      width: 100% !important;
      display: flex !important;
      flex-direction: column !important;
      overflow: hidden !important;
    }
    .st-key-scopia_flottant_zone_messages > [data-testid="stLayoutWrapper"] {
      flex: 1 1 auto !important;
      min-height: 0 !important;
      height: 100% !important;
      width: 100% !important;
      display: flex !important;
      overflow: hidden !important;
    }
    .st-key-scopia_flottant_messages {
      flex: 1 1 auto !important;
      min-height: 0 !important;
      height: 100% !important;
      max-height: 100% !important;
      width: 100% !important;
      overflow-y: auto !important;
      -webkit-overflow-scrolling: touch;
    }
    .st-key-scopia_flottant_entete {
      min-height: 58px !important;
      padding: 0.45rem 0.55rem !important;
      margin-bottom: 0 !important;
    }
    .st-key-scopia_flottant_messages [data-testid="stChatMessage"],
    .st-key-scopia_onglet_messages [data-testid="stChatMessage"] {
      max-width: 94% !important;
      padding: 0.58rem 0.68rem !important;
    }
    .st-key-scopia_flottant_panneau [data-testid="stCaptionContainer"],
    .st-key-scopia_flottant_panneau [data-testid="stCaptionContainer"] p {
      font-size: 0.7rem !important;
      line-height: 1.3 !important;
    }
    .st-key-scopia_q1 button,
    .st-key-scopia_q2 button,
    .st-key-scopia_q3 button {
      width: 100%;
      min-height: 44px !important;
      padding: 0.38rem 0.25rem !important;
      font-size: 0.7rem !important;
    }
    .st-key-scopia_flottant_panneau [data-testid="stChatInput"] {
      width: 100% !important;
      max-width: 100% !important;
    }
    .st-key-scopia_flottant_panneau [data-testid="stChatInputTextArea"],
    .st-key-scopia_chat_input [data-testid="stChatInputTextArea"] {
      font-size: 16px !important;
      line-height: 1.35 !important;
      min-height: 24px !important;
    }
    .st-key-scopia_flottant_panneau [data-testid="stChatInputSubmitButton"],
    .st-key-scopia_chat_input [data-testid="stChatInputSubmitButton"] {
      min-width: 44px !important;
      min-height: 44px !important;
    }
    .st-key-scopia_onglet_messages {
      height: min(52dvh, 460px) !important;
      -webkit-overflow-scrolling: touch;
    }
    .scopia-titre-onglet {
      gap: 0.5rem;
      align-items: center;
    }
    .scopia-titre-onglet h3 {
      font-size: 1.12rem;
      line-height: 1.25;
    }
    .scopia-logo-cadre {
      flex-basis: 44px;
      width: 44px;
      height: 44px;
    }
  }
  @media (max-width: 640px) {
    body:has([data-testid="stSidebar"][data-collapsed="false"])
      .st-key-scopia_flottant {
      display: none !important;
    }
  }
</style>
""".replace("__SCOPIA_FAVICON__", LOGO_FAVICON_DATA_URI)


def _ouvrir_scopia() -> None:
    st.session_state["scopia_ouvert"] = True


def _fermer_scopia() -> None:
    st.session_state["scopia_ouvert"] = False


@st.fragment
def afficher_scopia_flottant(
    filtre: pd.DataFrame,
    *,
    mode: str,
    donnees_unodc: pd.DataFrame,
) -> None:
    """Assistant flottant isolé dans un fragment pour un affichage instantané."""
    st.markdown(STYLE_SCOPIA_FLOTTANT, unsafe_allow_html=True)
    configuration = _initialiser_scopia()
    with st.container(key="scopia_flottant"):
        if st.session_state.get("scopia_ouvert", False):
            with st.container(key="scopia_flottant_panneau", border=True):
                with st.container(
                    key="scopia_flottant_entete",
                    horizontal=True,
                    horizontal_alignment="distribute",
                    vertical_alignment="center",
                ):
                    st.markdown(
                        '<div class="scopia-header">'
                        '<span class="scopia-avatar-cadre">'
                        f'<img class="scopia-avatar" src="{LOGO_ICONE_DATA_URI}" '
                        'alt="Logo CrimeScope">'
                        "</span>"
                        '<div class="scopia-titres">'
                        '<div class="scopia-nom">ScopIA</div>'
                        '<div class="scopia-sous">Assistant de CrimeScope</div>'
                        '</div>'
                        '</div>',
                        unsafe_allow_html=True,
                    )
                    st.button(
                        "",
                        key="scopia_flottant_fermer",
                        icon=":material/close:",
                        help="Fermer ScopIA",
                        on_click=_fermer_scopia,
                    )
                with st.container(key="scopia_flottant_zone_messages"):
                    with st.container(
                        height=300, key="scopia_flottant_messages"
                    ):
                        _afficher_historique_scopia("flottant")
                        if not any(
                            message.get("role") == "user"
                            for message in st.session_state.get(
                                "scopia_historique", []
                            )
                        ):
                            _afficher_suggestions_scopia(
                                filtre=filtre,
                                mode=mode,
                                donnees_unodc=donnees_unodc,
                                configuration=configuration,
                            )
                        _afficher_reponse_en_attente(
                            filtre=filtre,
                            mode=mode,
                            donnees_unodc=donnees_unodc,
                            configuration=configuration,
                        )
                question = st.chat_input(
                    "Pose ta question à ScopIA…",
                    key="scopia_chat_input_flottant",
                )
                if question:
                    _traiter_question_scopia(
                        question,
                        filtre=filtre,
                        mode=mode,
                        donnees_unodc=donnees_unodc,
                        configuration=configuration,
                    )
                st.caption(scopia.RAPPEL_URGENCE)
        else:
            st.button(
                "ScopIA",
                key="scopia_flottant_ouvrir",
                icon=":material/chat_bubble:",
                help="Ouvrir ScopIA, l'assistant de CrimeScope",
                on_click=_ouvrir_scopia,
            )


def reinitialiser_filtres() -> None:
    for cle in (
        "filter_departements",
        "filter_communes",
        "filter_quartiers",
        "filter_types",
        "filter_mois",
        "filter_heures",
        "filter_statuts",
        "filter_sources",
    ):
        st.session_state[cle] = []


st.set_page_config(
    page_title="CrimeScope Dakar",
    page_icon=str(LOGO_ICONE),
    layout="wide",
)
st.logo(str(LOGO_HORIZONTAL), size="large")

geographie = charger_geographie()
options_departements = sorted(
    (departement.nom for departement in geographie.departements)
)

with st.sidebar:
    st.header("Mode de données")
    mode = st.radio(
        "Jeu de données affiché",
        [MODE_REEL, MODE_DEMO],
        index=0,
        key="mode_donnees",
        on_change=reinitialiser_filtres,
        help=(
            "Les incidents réels sourcés sont affichés par défaut. La démonstration "
            "fictive reste un mode séparé et n’est jamais mélangée aux données réelles."
        ),
    )
    st.divider()
    st.header("Explorer")
    est_demo = mode == MODE_DEMO
    if est_demo:
        donnees = charger()
        erreurs_reels: list[str] = []
        doublons_reels: list[int] = []
        st.caption(
            "Filtrez les incidents fictifs affichés sur la carte et les graphiques."
        )
    else:
        donnees, erreurs_reels, doublons_reels = charger_reels()
        st.caption(
            "Filtrez les incidents affichés sur la carte et les graphiques."
        )

    departements = st.multiselect(
        "Département",
        options_departements,
        placeholder=PLACEHOLDER_FILTRES,
        key="filter_departements",
    )
    communes_disponibles = sorted(
        commune.nom
        for commune in geographie.communes
        if not departements
        or commune.departement_id
        in {
            departement.osm_id
            for departement in geographie.departements
            if departement.nom in departements
        }
    )
    if any(
        commune not in communes_disponibles
        for commune in st.session_state.get("filter_communes", [])
    ):
        st.session_state["filter_communes"] = [
            commune
            for commune in st.session_state["filter_communes"]
            if commune in communes_disponibles
        ]
    communes = st.multiselect(
        "Commune",
        communes_disponibles,
        placeholder=PLACEHOLDER_FILTRES,
        key="filter_communes",
    )
    if est_demo:
        quartiers = st.multiselect(
            "Quartier",
            sorted(donnees["quartier"].unique()),
            placeholder=PLACEHOLDER_FILTRES,
            key="filter_quartiers",
        )
        heures = st.multiselect(
            "Heure",
            sorted(donnees["heure"].unique()),
            placeholder=PLACEHOLDER_FILTRES,
            key="filter_heures",
        )
        statuts: list[str] = []
        sources_filtrees: list[str] = []
    else:
        quartiers = []
        heures = []
        statuts = st.multiselect(
            "Statut",
            sorted(donnees["statut"].unique()),
            placeholder=PLACEHOLDER_FILTRES,
            key="filter_statuts",
        )
        sources_filtrees = st.multiselect(
            "Source",
            sorted(donnees["source"].unique()),
            placeholder=PLACEHOLDER_FILTRES,
            key="filter_sources",
        )
    types = st.multiselect(
        "Type d'incident",
        sorted(donnees["type"].unique()),
        placeholder=PLACEHOLDER_FILTRES,
        key="filter_types",
    )
    mois = st.multiselect(
        "Mois",
        sorted(donnees["mois"].unique()),
        placeholder=PLACEHOLDER_FILTRES,
        format_func=formater_mois,
        key="filter_mois",
    )
    st.caption("Laisser un filtre vide conserve toutes les valeurs.")
    resultats_filtres = st.empty()
    st.button(
        "Réinitialiser les filtres",
        icon=":material/restart_alt:",
        key="reset_filters",
        on_click=reinitialiser_filtres,
        width="stretch",
    )

filtre = donnees
colonnes_filtrees = [
    ("departement", departements),
    ("commune", communes),
    ("type", types),
    ("mois", mois),
]
if est_demo:
    colonnes_filtrees.extend(
        [("quartier", quartiers), ("heure", heures)]
    )
else:
    colonnes_filtrees.extend(
        [("statut", statuts), ("source", sources_filtrees)]
    )
for colonne, choix in colonnes_filtrees:
    if choix:
        filtre = filtre[filtre[colonne].isin(choix)]

donnees_unodc = charger_statistiques_unodc()
donnees_ansd = charger_statistiques_ansd()
type_frequent, nombre_type = meilleure_valeur(filtre, "type")
commune_frequente, nombre_commune = meilleure_valeur(filtre, "commune")
if est_demo:
    prevision = prevoir_par_creneau(filtre)
    heure_pointe, nombre_heure = meilleure_valeur(filtre, "heure")
    statut_frequent, nombre_statut = "—", 0
else:
    prevision = []
    heure_pointe, nombre_heure = "—", 0
    statut_frequent, nombre_statut = meilleure_valeur(filtre, "statut")

resultats_filtres.metric("Résultats filtrés", len(filtre))

st.markdown(
    bloc_page_accueil(donnees, donnees_unodc, geographie, mode=mode),
    unsafe_allow_html=True,
)
st.html(
    bloc_entete_kpis(
        len(filtre),
        type_frequent,
        nombre_type,
        commune_frequente,
        nombre_commune,
        heure_pointe,
        nombre_heure,
        mode=mode,
        statut_principal=statut_frequent,
        nombre_statut=nombre_statut,
    )
)
filtres_actifs_affiches = [
    ("Département", departements),
    ("Commune", communes),
    ("Type", types),
    ("Mois", [formater_mois(valeur) for valeur in mois]),
]
if est_demo:
    filtres_actifs_affiches.extend(
        [("Quartier", quartiers), ("Heure", heures)]
    )
else:
    filtres_actifs_affiches.extend(
        [("Statut", statuts), ("Source", sources_filtrees)]
    )

filtres_pdf = {
    "Département": departements,
    "Commune": communes,
    "Type": types,
    "Mois": [formater_mois(valeur) for valeur in mois],
}
if est_demo:
    filtres_pdf.update({"Quartier": quartiers, "Heure": heures})
else:
    filtres_pdf.update({"Statut": statuts, "Source": sources_filtrees})

col_filtres_actifs, col_rapport = st.columns(
    [3, 1.2], vertical_alignment="center"
)
with col_filtres_actifs:
    st.html(bloc_filtres_actifs(filtres_actifs_affiches))
with col_rapport:
    st.download_button(
        "Télécharger le rapport PDF",
        data=generer_rapport_pdf(
            filtre,
            prevision,
            filtres_pdf,
            donnees_unodc,
            mode="reel" if not est_demo else "demo",
            donnees_ansd=donnees_ansd,
        ),
        file_name="crimescope_rapport.pdf",
        mime="application/pdf",
        key="download_report_pdf",
        icon=":material/download:",
        width="stretch",
        on_click="ignore",
    )

if not est_demo and erreurs_reels:
    st.error(
        "Validation des incidents réels — lignes rejetées :\n\n"
        + "\n".join(f"- {erreur}" for erreur in erreurs_reels)
    )

if est_demo:
    st.warning(
        "Démonstration : toutes les données sont fictives et ne reflètent "
        "aucun incident réel à Dakar."
    )
elif len(donnees) == 0:
    st.warning(
        "Aucun incident réel n’est encore renseigné dans "
        "data/incidents_reels.csv : le fichier ne contient que son en-tête. "
        "Aucune donnée fictive n’est utilisée à la place et aucune prévision "
        "n’est calculée."
    )
elif len(filtre) == 0:
    st.warning(
        "Aucun incident réel ne correspond à ces filtres. Modifie ou retire un filtre."
    )
elif len(filtre) < SEUIL_PEU_DONNEES:
    st.warning(
        f"Peu de données : seuls {len(filtre)} incident(s) réel(s) "
        f"correspondent à la sélection (seuil d’interprétation : "
        f"{SEUIL_PEU_DONNEES}). Aucune tendance fiable ne peut être déduite et "
        "aucune prévision n’est calculée."
    )

if not est_demo:
    st.html(
        bloc_couverture_communes(
            calculer_couverture_communes(donnees, geographie),
            geographie,
        )
    )

st.markdown(
    '<div id="carte" class="cs-anchor" aria-hidden="true"></div>',
    unsafe_allow_html=True,
)
st.subheader(
    "Carte des incidents réels" if not est_demo else "Carte des incidents fictifs"
)
col_fond, col_points, col_remplissage = st.columns(3)
with col_fond:
    fond_carte = st.segmented_control(
        "Fond de carte",
        ["Sombre", "Clair"],
        default="Clair",
        required=True,
        key="map_basemap",
        label_visibility="collapsed",
    )
with col_points:
    afficher_points = st.toggle(
        "Afficher les points d'incidents",
        value=True,
        key="map_show_points",
    )
with col_remplissage:
    afficher_remplissage = st.toggle(
        "Remplissage des communes",
        value=True,
        key="map_show_fill",
    )
st.html(
    """
    <style>
      @media (max-width: 600px) {
        .st-key-carte_dakar iframe {
          height: clamp(380px, 60dvh, 480px) !important;
        }
      }
    </style>
    """
)
with st.container(key="carte_dakar"):
    st.iframe(
        carte_html(
            filtre,
            fond=fond_carte,
            afficher_points=afficher_points,
            afficher_remplissage=afficher_remplissage,
            fictif=est_demo,
        ),
        height=760,
        alt=(
            "Carte interactive des cinq départements de Dakar, des communes colorées "
            "selon les incidents fictifs filtrés et des quartiers OSM au zoom rapproché."
            if est_demo
            else "Carte interactive des cinq départements de Dakar, des communes "
            "colorées selon les incidents réels sourcés et des quartiers OSM au zoom rapproché."
        ),
    )
st.caption(
    "Limites administratives et noms de quartiers : "
    f"{geographie.attribution}. Licence {geographie.licence}. "
    f"Le snapshot contient {len(geographie.communes)} limites admin_level=8 nommées, "
    "sans garantie d’exhaustivité administrative officielle; "
    f"{len(geographie.quartiers_sans_nom)} objets de quartier sans nom sont omis."
)
if est_demo:
    st.info(
        "OSM fournit souvent un point ou un tracé de quartier, pas une surface délimitée. "
        "Un incident fictif reçoit d'abord le quartier OSM dont le polygone le couvre, "
        "sinon le quartier nommé le plus proche de la même commune, à titre indicatif. "
        "Il reste « Non renseigné » si sa commune n'a aucun quartier OSM nommé."
    )
else:
    st.info(
        "Chaque incident réel est placé au point de référence de sa commune, pas à "
        "une adresse exacte. Les incidents dont la commune est « Non renseigné » "
        "restent comptés dans les indicateurs mais ne sont pas affichés sur la carte."
    )

if filtre.empty and (est_demo or len(donnees) > 0):
    if est_demo:
        st.info(
            "Aucun incident ne correspond à ces filtres. Modifie ou retire un filtre."
        )
    else:
        st.info(
            "Aucun incident réel ne correspond à ces filtres. Modifie ou retire un filtre."
        )

st.subheader("Aperçu analytique")
if est_demo:
    st.caption(
        "Cliquez sur une barre ou un point horaire pour filtrer la carte et les "
        "autres graphiques ; recliquez sur le même élément pour retirer ce filtre."
    )
else:
    st.caption(
        "Cliquez sur une barre pour filtrer la carte et les autres graphiques ; "
        "recliquez sur le même élément pour retirer ce filtre. Aucune prévision "
        "n’est produite en mode réel."
    )
if est_demo:
    if filtre.empty:
        st.caption(
            "Les répartitions apparaîtront dès qu’un incident correspondra aux filtres."
        )
    else:
        filtres_actifs = (
            departements,
            communes,
            quartiers,
            types,
            mois,
            heures,
        )
        principales_communes = compter_par(filtre, "commune")[:5]
        principales_heures = sorted(
            (item for item in tableau_heures(filtre) if item[1]),
            key=lambda item: (-item[1], item[0]),
        )[:5]
        col_quartiers, col_heures = st.columns(2)
        with col_quartiers.container(border=True):
            st.markdown("**Communes les plus représentées**")
            libelles_communes = [libelle for libelle, _ in principales_communes]
            cle_communes = cle_graphique_interactif("chart_communes", filtres_actifs)
            st.echarts_chart(
                options_barres(
                    principales_communes,
                    libelles_axe=[
                        _nom_court_commune(libelle)
                        for libelle, _ in principales_communes
                    ],
                    horizontal=True,
                    pourcentages=True,
                    total=len(filtre),
                    selectionnable=True,
                ),
                height=_hauteur_barres(len(principales_communes), horizontal=True),
                key=cle_communes,
                on_select=callback_filtre_graphique(
                    cle_communes, libelles_communes, "filter_communes"
                ),
                alt="Les cinq communes comptant le plus d'incidents fictifs selon les filtres.",
            )
        with col_heures.container(border=True):
            st.markdown("**Créneaux horaires les plus représentés**")
            libelles_heures_top = [libelle for libelle, _ in principales_heures]
            cle_heures_top = cle_graphique_interactif(
                "chart_heures_top", filtres_actifs
            )
            st.echarts_chart(
                options_barres(
                    principales_heures,
                    horizontal=True,
                    pourcentages=True,
                    total=len(filtre),
                    selectionnable=True,
                ),
                height=_hauteur_barres(len(principales_heures), horizontal=True),
                key=cle_heures_top,
                on_select=callback_filtre_graphique(
                    cle_heures_top, libelles_heures_top, "filter_heures"
                ),
                alt="Les cinq heures comptant le plus d'incidents fictifs selon les filtres.",
            )

    (
        onglet_types,
        onglet_quartiers,
        onglet_heures,
        onglet_prevision,
        onglet_unodc,
        onglet_scopia,
    ) = st.tabs(
        [
            "Types",
            "Quartiers",
            "Heures",
            "Prévision (démo)",
            "Stats officielles",
            "ScopIA",
        ]
    )

    if filtre.empty:
        with onglet_types:
            st.caption("Aucun graphique à afficher pour cette sélection.")
        with onglet_quartiers:
            st.caption("Aucun graphique à afficher pour cette sélection.")
        with onglet_heures:
            st.caption("Aucun graphique à afficher pour cette sélection.")
        with onglet_prevision:
            st.subheader("Projection statistique de démonstration")
            st.info("Aucune donnée filtrée ne permet de calculer une projection.")
    else:
        with onglet_types:
            st.subheader("Incidents par type")
            items_types = compter_par(filtre, "type")
            libelles_types = [libelle for libelle, _ in items_types]
            cle_types = cle_graphique_interactif("chart_types", filtres_actifs)
            st.echarts_chart(
                options_barres(
                    items_types,
                    couleurs_type=True,
                    rotation=15,
                    pourcentages=True,
                    total=len(filtre),
                    selectionnable=True,
                ),
                height=_hauteur_barres(len(items_types), horizontal=False),
                key=cle_types,
                on_select=callback_filtre_graphique(
                    cle_types, libelles_types, "filter_types"
                ),
                alt="Répartition des incidents fictifs par type, chaque type reprend la couleur de la carte.",
            )

        with onglet_quartiers:
            st.subheader("Incidents par quartier")
            items_quartiers = compter_par(filtre, "quartier")
            libelles_quartiers = [libelle for libelle, _ in items_quartiers]
            cle_quartiers = cle_graphique_interactif(
                "chart_quartiers", filtres_actifs
            )
            st.echarts_chart(
                options_barres(
                    items_quartiers,
                    horizontal=True,
                    pourcentages=True,
                    total=len(filtre),
                    selectionnable=True,
                ),
                height=_hauteur_barres(len(items_quartiers), horizontal=True),
                key=cle_quartiers,
                on_select=callback_filtre_graphique(
                    cle_quartiers, libelles_quartiers, "filter_quartiers"
                ),
                alt="Nombre d'incidents fictifs par quartier, classés du plus touché au moins touché.",
            )

        with onglet_heures:
            st.subheader("Incidents par heure locale (Dakar)")
            heures_journee = tableau_heures(filtre)
            libelles_journee = [libelle for libelle, _ in heures_journee]
            cle_heures_24h = cle_graphique_interactif(
                "chart_heures_24h", filtres_actifs
            )
            st.echarts_chart(
                options_heures(heures_journee, selectionnable=True),
                height=340,
                key=cle_heures_24h,
                on_select=callback_filtre_graphique(
                    cle_heures_24h, libelles_journee, "filter_heures"
                ),
                alt="Répartition des incidents fictifs sur les 24 heures de la journée à Dakar.",
            )

        with onglet_prevision:
            st.subheader("Projection statistique de démonstration")
            total_journalier = sum(valeur for _, valeur in prevision)
            creneau_max, valeur_max = max(prevision, key=lambda item: item[1])
            st.markdown(
                f"Fréquence extrapolée : **{total_journalier:.2f} incidents par jour** "
                f"dans les filtres actuels. Le créneau le plus élevé est "
                f"**{creneau_max}** ({valeur_max:.2f} par jour)."
            )
            st.caption(
                "Démo statistique : les fréquences observées sont extrapolées sur 24 h. "
                "Les données sont fictives et générées aléatoirement ; ce résultat "
                "n’est ni une IA entraînée ni une prévision fiable d’incidents réels."
            )
            st.echarts_chart(
                options_prevision(prevision),
                height=300,
                alt=(
                    "Fréquence moyenne illustrative d’incidents fictifs par créneau "
                    "de quatre heures pour les filtres sélectionnés."
                ),
            )
else:
    if filtre.empty:
        st.caption(
            "Les répartitions apparaîtront dès qu’un incident réel correspondra aux filtres."
        )
    else:
        filtres_actifs = (
            departements,
            communes,
            types,
            mois,
            statuts,
            sources_filtrees,
        )
        principales_communes = compter_par(filtre, "commune")[:5]
        principaux_mois = compter_par(filtre, "mois")[:5]
        col_communes, col_mois = st.columns(2)
        with col_communes.container(border=True):
            st.markdown("**Communes les plus représentées**")
            libelles_communes = [libelle for libelle, _ in principales_communes]
            cle_communes = cle_graphique_interactif("chart_communes", filtres_actifs)
            st.echarts_chart(
                options_barres(
                    principales_communes,
                    libelles_axe=[
                        _nom_court_commune(libelle)
                        for libelle, _ in principales_communes
                    ],
                    horizontal=True,
                    pourcentages=True,
                    total=len(filtre),
                    selectionnable=True,
                ),
                height=_hauteur_barres(len(principales_communes), horizontal=True),
                key=cle_communes,
                on_select=callback_filtre_graphique(
                    cle_communes, libelles_communes, "filter_communes"
                ),
                alt="Les cinq communes comptant le plus d'incidents réels selon les filtres.",
            )
        with col_mois.container(border=True):
            st.markdown("**Mois les plus représentés**")
            libelles_mois_top = [libelle for libelle, _ in principaux_mois]
            cle_mois_top = cle_graphique_interactif("chart_mois_top", filtres_actifs)
            st.echarts_chart(
                options_barres(
                    principaux_mois,
                    libelles_axe=[
                        formater_mois(libelle) for libelle, _ in principaux_mois
                    ],
                    horizontal=True,
                    pourcentages=True,
                    total=len(filtre),
                    selectionnable=True,
                ),
                height=_hauteur_barres(len(principaux_mois), horizontal=True),
                key=cle_mois_top,
                on_select=callback_filtre_graphique(
                    cle_mois_top, libelles_mois_top, "filter_mois"
                ),
                alt="Les cinq mois comptant le plus d'incidents réels selon les filtres.",
            )

    (
        onglet_types,
        onglet_communes,
        onglet_statuts,
        onglet_sources,
        onglet_unodc,
        onglet_scopia,
    ) = st.tabs(
        ["Types", "Communes", "Statuts", "Sources", "Stats officielles", "ScopIA"]
    )

    if filtre.empty:
        with onglet_types:
            st.caption("Aucun graphique à afficher pour cette sélection.")
        with onglet_communes:
            st.caption("Aucun graphique à afficher pour cette sélection.")
        with onglet_statuts:
            st.caption("Aucun graphique à afficher pour cette sélection.")
        with onglet_sources:
            st.caption("Aucun graphique à afficher pour cette sélection.")
    else:
        with onglet_types:
            st.subheader("Incidents réels par type")
            items_types = compter_par(filtre, "type")
            libelles_types = [libelle for libelle, _ in items_types]
            cle_types = cle_graphique_interactif("chart_types", filtres_actifs)
            st.echarts_chart(
                options_barres(
                    items_types,
                    couleurs_type=True,
                    rotation=15,
                    pourcentages=True,
                    total=len(filtre),
                    selectionnable=True,
                ),
                height=_hauteur_barres(len(items_types), horizontal=False),
                key=cle_types,
                on_select=callback_filtre_graphique(
                    cle_types, libelles_types, "filter_types"
                ),
                alt="Répartition des incidents réels par type, chaque type reprend la couleur de la carte.",
            )

        with onglet_communes:
            st.subheader("Incidents réels par commune")
            items_communes = compter_par(filtre, "commune")
            libelles_communes_detail = [libelle for libelle, _ in items_communes]
            cle_communes_detail = cle_graphique_interactif(
                "chart_communes_detail", filtres_actifs
            )
            st.echarts_chart(
                options_barres(
                    items_communes,
                    horizontal=True,
                    pourcentages=True,
                    total=len(filtre),
                    selectionnable=True,
                ),
                height=_hauteur_barres(len(items_communes), horizontal=True),
                key=cle_communes_detail,
                on_select=callback_filtre_graphique(
                    cle_communes_detail,
                    libelles_communes_detail,
                    "filter_communes",
                ),
                alt="Nombre d'incidents réels par commune selon les filtres.",
            )

        with onglet_statuts:
            st.subheader("Incidents réels par statut de confirmation")
            items_statuts = compter_par(filtre, "statut")
            libelles_statuts = [libelle for libelle, _ in items_statuts]
            cle_statuts = cle_graphique_interactif("chart_statuts", filtres_actifs)
            st.echarts_chart(
                options_barres(
                    items_statuts,
                    horizontal=True,
                    pourcentages=True,
                    total=len(filtre),
                    selectionnable=True,
                ),
                height=_hauteur_barres(len(items_statuts), horizontal=True),
                key=cle_statuts,
                on_select=callback_filtre_graphique(
                    cle_statuts, libelles_statuts, "filter_statuts"
                ),
                alt="Répartition des incidents réels selon leur statut de confirmation.",
            )

        with onglet_sources:
            st.subheader("Incidents réels par source")
            items_sources = compter_par(filtre, "source")
            libelles_sources = [libelle for libelle, _ in items_sources]
            cle_sources = cle_graphique_interactif("chart_sources", filtres_actifs)
            st.echarts_chart(
                options_barres(
                    items_sources,
                    horizontal=True,
                    pourcentages=True,
                    total=len(filtre),
                    selectionnable=True,
                ),
                height=_hauteur_barres(len(items_sources), horizontal=True),
                key=cle_sources,
                on_select=callback_filtre_graphique(
                    cle_sources, libelles_sources, "filter_sources"
                ),
                alt="Répartition des incidents réels selon la source publique citée.",
            )

        with st.expander("Liste des incidents réels filtrés", icon=":material/list:"):
            st.caption(
                "Métadonnées publiques uniquement : aucun nom de personne et aucun "
                "texte d’article ne sont stockés."
            )
            st.dataframe(
                filtre[
                    [
                        "date_evenement",
                        "date_publication",
                        "type",
                        "commune",
                        "statut",
                        "source",
                        "lien",
                    ]
                ].rename(
                    columns={
                        "date_evenement": "Date de l’événement",
                        "date_publication": "Date de publication",
                        "type": "Type",
                        "commune": "Commune",
                        "statut": "Statut",
                        "source": "Source",
                        "lien": "Lien source",
                    }
                ),
                hide_index=True,
                column_config={
                    "Lien source": st.column_config.LinkColumn("Lien source")
                },
                alt="Liste des incidents réels filtrés avec leurs sources et statuts.",
            )

with onglet_unodc:
    st.subheader("Statistiques nationales officielles — Sénégal")
    st.caption(
        "Source : UNODC, enquête sur les tendances de la criminalité (CTS). "
        "[Consulter les données et leur téléchargement](https://data.unodc.org/datareport/violent-offences)."
    )
    st.info(
        "Ces statistiques agrégées sont nationales, pas propres à Dakar. "
        "La source ne fournit ici que des observations pour 2015 et 2016. "
        "Certaines catégories se recoupent : ne les additionne pas."
    )
    lignes_unodc = [
        (
            f"{ligne.year} — "
            f"{CATEGORIES_UNODC_FR.get(ligne.category, ligne.category)}",
            int(ligne.value),
        )
        for ligne in donnees_unodc.itertuples(index=False)
    ]
    st.echarts_chart(
        options_barres(lignes_unodc, horizontal=True),
        height=_hauteur_barres(len(lignes_unodc), horizontal=True),
        alt=(
            "Statistiques nationales UNODC déclarées pour le Sénégal, "
            "par catégorie d’infraction et pour les années 2015 et 2016."
        ),
    )
    donnees_unodc_affichees = donnees_unodc.assign(
        country=donnees_unodc["country"].replace(PAYS_UNODC_FR),
        category=donnees_unodc["category"].replace(CATEGORIES_UNODC_FR),
        unitofmeasurement=donnees_unodc["unitofmeasurement"].replace(
            UNITES_UNODC_FR
        ),
    )
    st.dataframe(
        donnees_unodc_affichees.rename(
            columns={
                "country": "Pays",
                "category": "Catégorie UNODC",
                "year": "Année",
                "unitofmeasurement": "Unité",
                "value": "Valeur",
                "source": "Source",
            }
        ),
        hide_index=True,
        alt="Valeurs nationales agrégées publiées par l’UNODC pour le Sénégal.",
    )

    st.divider()
    st.subheader("Statistiques régionales officielles — Dakar (ANSD)")
    st.caption(
        "Source : ANSD, Situation Économique et Sociale de la région de Dakar, "
        "édition 2024, publiée en décembre 2025 (tableau IX-1, PDF mis en ligne "
        "en janvier 2026). "
        "[Consulter le rapport](https://www.ansd.sn/sites/default/files/2026-01/SES%20DAKAR%202024_VERSION%20FINALE.pdf)."
    )
    st.info(
        "Ces chiffres comptent les sorties des sapeurs-pompiers (BNSP) dans la "
        "région de Dakar en 2023 et 2024, pas les incidents de CrimeScope. "
        "Niveau 0 = total officiel, niveau 1 = grand poste, niveau 2 = "
        "sous-catégorie d’un grand poste : ces niveaux se recoupent et ne "
        "doivent pas être additionnés entre eux."
    )
    donnees_ansd_affichees = donnees_ansd.rename(
        columns={
            "region": "Région",
            "categorie": "Catégorie",
            "niveau": "Niveau",
            "annee": "Année",
            "unite": "Unité",
            "valeur": "Valeur",
            "source": "Source",
            "date_publication": "Publication",
            "tableau": "Tableau",
        }
    )
    st.dataframe(
        donnees_ansd_affichees[
            [
                "Catégorie",
                "Niveau",
                "Année",
                "Unité",
                "Valeur",
                "Source",
                "Publication",
                "Tableau",
            ]
        ],
        hide_index=True,
        alt=(
            "Interventions des sapeurs-pompiers dans la région de Dakar en 2023 "
            "et 2024 publiées par l’ANSD, avec leur niveau de catégorie."
        ),
    )

with onglet_scopia:
    afficher_scopia(
        filtre,
        mode=mode,
        donnees_unodc=donnees_unodc,
    )

st.html(
    bloc_sources_fraicheur(
        donnees, donnees_unodc, mode=mode, donnees_ansd=donnees_ansd
    )
)
with st.expander("Méthode et limites", icon=":material/fact_check:"):
    total_affiche = f"{len(donnees):,}".replace(",", " ")
    if est_demo:
        st.markdown(
            f"""
**Incidents fictifs.** Les {total_affiche} incidents affichés à Dakar sont
générés pour la démonstration : ce ne sont pas des faits réels.

**Veille presse.** Seuls les titres sont conservés ; aucun texte d’article n’est
stocké. Les lieux détectés sont non vérifiés et ne sont pas placés sur la carte.
Un résultat vide ne prouve pas l’absence d’incident.

**UNODC.** Les statistiques sont nationales et agrégées pour le Sénégal
(2015 et 2016) ; elles ne décrivent pas Dakar uniquement. Certaines catégories
se recoupent : ne les additionne pas.

**ANSD.** Les chiffres sur les interventions des sapeurs-pompiers à Dakar
(2023 et 2024) proviennent du SES Dakar édition 2024 de l’ANSD, publié en
décembre 2025. Ce sont des sorties de secours, pas des incidents CrimeScope.
Les niveaux (total, grands postes, sous-catégories) se recoupent : ne pas les
additionner entre eux.

**Projection.** La prévision par créneau est une extrapolation statistique de
démonstration sur des données fictives. Ce n’est ni une IA entraînée ni une
prévision fiable d’incidents réels.

**Géographie OpenStreetMap (OSM).** Les limites de communes et de quartiers
proviennent d’OSM, sans garantie d’exhaustivité. Certains quartiers sans nom
sont omis et un lieu peut rester « Non renseigné ».
"""
        )
    else:
        st.markdown(
            f"""
**Incidents réels sourcés.** Le mode réel contient {total_affiche} incident(s)
validé(s) dans `data/incidents_reels.csv`. Chaque ligne provient d’une source
publique citée et conserve son statut : « rapporté, non confirmé » ne vaut pas
confirmation officielle. Aucun nom de personne et aucun texte d’article ne sont
stockés. Aucune ligne n’est créée automatiquement depuis la presse.

**Validation stricte.** Les lignes sans source, avec un lien non HTTPS, une
commune inconnue (seule la valeur exacte « Non renseigné » est acceptée), un
statut ou un type hors liste, une date invalide, un schéma incorrect ou un
doublon sont rejetées avec leur numéro de ligne.

**Données faibles.** Avec moins de {SEUIL_PEU_DONNEES} incidents filtrés, les
graphiques restent visibles mais aucune tendance fiable n’est interprétée.
Aucune prévision n’est calculée en mode réel.

**Veille presse.** Seuls les titres sont conservés ; aucun texte d’article n’est
stocké. Les lieux détectés sont non vérifiés et ne sont pas placés sur la carte.
Un résultat vide ne prouve pas l’absence d’incident.

**UNODC.** Les statistiques sont nationales et agrégées pour le Sénégal
(2015 et 2016) ; elles ne décrivent pas Dakar uniquement. Certaines catégories
se recoupent : ne les additionne pas.

**ANSD.** Les chiffres sur les interventions des sapeurs-pompiers à Dakar
(2023 et 2024) proviennent du SES Dakar édition 2024 de l’ANSD, publié en
décembre 2025. Ce sont des sorties de secours, pas des incidents CrimeScope.
Les niveaux (total, grands postes, sous-catégories) se recoupent : ne pas les
additionner entre eux.

**Géographie OpenStreetMap (OSM).** Les limites de communes et de quartiers
proviennent d’OSM, sans garantie d’exhaustivité. Un incident réel est positionné
au point de référence de sa commune ; une commune « Non renseigné » n’est pas
placée sur la carte.
"""
        )


@st.fragment(run_every=SECONDES_PAR_JOUR)
def afficher_veille_presse() -> None:
    st.divider()
    st.subheader("Veille presse — Sénégal")
    st.caption(
        "Titres publiés par des médias publics, filtrés par mots-clés et lieux. "
        "Actualisation automatique en arrière-plan. Un article n’est pas une "
        "confirmation officielle ; un résultat vide ne signifie pas qu’aucun "
        "incident n’a eu lieu."
    )
    if st.button(
        "Actualiser maintenant",
        key="refresh_press_monitor",
        icon=":material/refresh:",
    ):
        charger_veille_presse.clear()

    slot_veille = st.container()
    with slot_veille.skeleton(height=220):
        articles, erreurs, derniere_verification = charger_veille_presse()

        # Enregistrement de la veille presse (idempotent, n'écrase jamais le statut).
        try:
            from database import (  # noqa: PLC0415
                charger_veille_archivee,
                charger_veille_json,
                enregistrer_veille,
            )

            enregistrer_veille(articles)
        except Exception:
            # La base est indisponible : la veille presse s'affiche quand même.
            logger.exception(
                "Échec de l'enregistrement de la veille presse en base SQLite"
            )
            charger_veille_archivee = None
            charger_veille_json = None

        depuis_archive: str | None = None
        if not articles and len(erreurs) == len(FLUX) and charger_veille_archivee is not None:
            try:
                archives, date_archive = charger_veille_archivee(limit=30)
                if archives:
                    articles = archives
                    depuis_archive = "sqlite"
                    if date_archive:
                        derniere_verification = date_archive
            except Exception:
                logger.exception(
                    "Échec de la lecture de l'archive SQLite de veille presse"
                )

        if not articles and len(erreurs) == len(FLUX) and charger_veille_json is not None:
            try:
                archives, date_archive = charger_veille_json(limit=30)
                if archives:
                    articles = archives
                    depuis_archive = "json"
                    if date_archive:
                        derniere_verification = date_archive
            except Exception:
                logger.exception(
                    "Échec de la lecture de l'instantané JSON de veille presse"
                )

        date_verification = datetime.fromisoformat(derniere_verification).astimezone(
            ZoneInfo("Africa/Dakar")
        )
        st.caption(
            f"Dernière vérification : {date_verification:%d/%m/%Y à %H:%M} "
            "· rafraîchissement en arrière-plan quotidien."
        )

        if erreurs:
            detail_erreurs = " ".join(
                f"{source} : {erreur}" for source, erreur in erreurs.items()
            )
            if len(erreurs) == len(FLUX):
                st.error(
                    f"Tous les flux de presse sont indisponibles. {detail_erreurs}"
                )
            else:
                st.warning(f"Certains flux n’ont pas répondu. {detail_erreurs}")

        if not articles:
            if not erreurs:
                st.info(
                    "Aucun titre correspondant n’a été trouvé dans les flux consultés. "
                    "Cela ne prouve pas l’absence d’incidents."
                )
            return

        if depuis_archive == "sqlite":
            st.caption(
                f"{len(articles)} titre(s) affichés depuis l’archive locale SQLite "
                "(flux en direct indisponibles)."
            )
        elif depuis_archive == "json":
            st.caption(
                f"{len(articles)} titre(s) affichés depuis l’instantané versionné "
                "de la veille presse (flux en direct indisponibles)."
            )
        else:
            st.caption(
                f"{len(articles)} titre(s) repéré(s) dans les flux consultés."
            )
        for article in articles[:30]:
            sources = article["sources"]
            source_noms = ", ".join(source["name"] for source in sources)
            date_publication = "Date non fournie"
            if article["published_at"]:
                date_publication = datetime.fromisoformat(
                    article["published_at"]
                ).astimezone(ZoneInfo("Africa/Dakar")).strftime("%d/%m/%Y à %H:%M")
            with st.container(border=True):
                st.caption(f"{source_noms} · {date_publication}")
                commune_detectee = article.get("commune_detectee") or "Non renseigné"
                quartier_detectee = article.get("quartier_detectee") or "Non renseigné"
                st.caption(
                    "Lieu détecté, non vérifié — "
                    f"Commune : {commune_detectee} · Quartier : {quartier_detectee}"
                )
                lien_article = str(article.get("url") or "")
                if url_https_publique(lien_article):
                    st.link_button(
                        article["title"],
                        lien_article,
                        width="stretch",
                        icon=":material/open_in_new:",
                    )


afficher_veille_presse()
afficher_scopia_flottant(
    filtre,
    mode=mode,
    donnees_unodc=donnees_unodc,
)

# Couche de finition typographique : chargée en dernier, elle harmonise
# polices, tailles, interlignes et espacements sur toute la page.
st.html(STYLE_FINITION_TYPO)

_injecter_script_scopia()
