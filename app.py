"""CrimeScope en ligne (app.py). Lancement : streamlit run app.py"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from analysis import compter_par  # noqa: E402
from cleaning import nettoyer  # noqa: E402
from visualization import COULEURS_TYPE, carte  # noqa: E402

FICHIER = ROOT / "data" / "incidents.csv"
COULEUR_ACCENT = "#2563EB"


@st.cache_data
def charger() -> pd.DataFrame:
    """Charge et nettoie les incidents fictifs, ajoute l'heure et le mois de Dakar."""
    df = nettoyer(FICHIER)
    dates = pd.to_datetime(df["date"], utc=True).dt.tz_convert("Africa/Dakar")
    df["heure"] = dates.dt.strftime("%H h")
    df["mois"] = dates.dt.strftime("%Y-%m")
    return df


def carte_html(df: pd.DataFrame) -> str:
    with tempfile.TemporaryDirectory() as dossier:
        chemin = carte(df, Path(dossier) / "carte.html")
        return chemin.read_text(encoding="utf-8")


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


def options_barres(
    items: list[tuple[str, int]],
    *,
    horizontal: bool = False,
    couleurs_type: bool = False,
    rotation: int = 0,
    afficher_valeurs: bool = True,
) -> dict:
    """Construit une option ECharts cohérente avec le thème et la carte."""
    categories = [libelle for libelle, _ in items]
    donnees = []
    for libelle, compte in items:
        point = {"name": libelle, "value": int(compte)}
        if couleurs_type:
            point["itemStyle"] = {
                "color": COULEURS_TYPE.get(libelle, COULEUR_ACCENT)
            }
        donnees.append(point)

    axe_categories = {
        "type": "category",
        "data": categories,
        "axisLabel": {"interval": 0, "rotate": rotation},
    }
    axe_valeurs = {"type": "value", "min": 0, "minInterval": 1}
    return {
        "tooltip": {"trigger": "axis", "axisPointer": {"type": "shadow"}},
        "grid": {"left": 24, "right": 24, "top": 28, "bottom": 24, "containLabel": True},
        "xAxis": axe_valeurs if horizontal else axe_categories,
        "yAxis": axe_categories if horizontal else axe_valeurs,
        "series": [
            {
                "type": "bar",
                "data": donnees,
                "barMaxWidth": 40 if not horizontal else 28,
                "itemStyle": {"color": COULEUR_ACCENT},
                "label": {
                    "show": afficher_valeurs,
                    "position": "right" if horizontal else "top",
                },
            }
        ],
        "animationDuration": 450,
    }


st.set_page_config(
    page_title="CrimeScope Dakar",
    page_icon=":material/analytics:",
    layout="wide",
)
st.title("CrimeScope Dakar", icon=":material/analytics:")
st.warning(
    "Démonstration : tous les incidents sont fictifs. "
    "Ils ne disent rien de la criminalité réelle à Dakar."
)

donnees = charger()

with st.sidebar:
    st.header("Filtres")
    quartiers = st.multiselect(
        "Quartier",
        sorted(donnees["quartier"].unique()),
        key="filter_quartiers",
    )
    types = st.multiselect(
        "Type d'incident",
        sorted(donnees["type"].unique()),
        key="filter_types",
    )
    mois = st.multiselect(
        "Mois",
        sorted(donnees["mois"].unique()),
        key="filter_mois",
    )
    st.caption("Un filtre vide garde tout.")

filtre = donnees
for colonne, choix in (("quartier", quartiers), ("type", types), ("mois", mois)):
    if choix:
        filtre = filtre[filtre[colonne].isin(choix)]

type_frequent, nombre_type = meilleure_valeur(filtre, "type")
quartier_frequent, nombre_quartier = meilleure_valeur(filtre, "quartier")
heure_pointe, nombre_heure = meilleure_valeur(filtre, "heure")

colonnes_kpi = st.columns(4)
colonnes_kpi[0].metric(
    "Total des incidents",
    len(filtre),
    delta="Après filtres" if not filtre.empty else "Aucun résultat",
    delta_color="off",
    delta_arrow="off",
    border=True,
    icon=":material/analytics:",
)
colonnes_kpi[1].metric(
    "Type le plus fréquent",
    type_frequent.capitalize() if nombre_type else "—",
    delta=f"{nombre_type} incident(s)" if nombre_type else "Aucun résultat",
    delta_color="off",
    delta_arrow="off",
    border=True,
    icon=":material/category:",
)
colonnes_kpi[2].metric(
    "Quartier le plus touché",
    quartier_frequent if nombre_quartier else "—",
    delta=f"{nombre_quartier} incident(s)" if nombre_quartier else "Aucun résultat",
    delta_color="off",
    delta_arrow="off",
    border=True,
    icon=":material/location_on:",
)
colonnes_kpi[3].metric(
    "Heure de pointe",
    heure_pointe if nombre_heure else "—",
    delta=f"{nombre_heure} incident(s)" if nombre_heure else "Aucun résultat",
    delta_color="off",
    delta_arrow="off",
    border=True,
    icon=":material/schedule:",
)

st.subheader("Carte des incidents fictifs")
st.iframe(
    carte_html(filtre),
    height=600,
    alt="Carte interactive des incidents fictifs correspondant aux filtres.",
)

if filtre.empty:
    st.info("Aucun incident ne correspond à ces filtres. Modifie ou retire un filtre.")

onglet_types, onglet_quartiers, onglet_heures = st.tabs(
    ["Types", "Quartiers", "Heures"]
)

if filtre.empty:
    with onglet_types:
        st.caption("Aucun graphique à afficher pour cette sélection.")
    with onglet_quartiers:
        st.caption("Aucun graphique à afficher pour cette sélection.")
    with onglet_heures:
        st.caption("Aucun graphique à afficher pour cette sélection.")
else:
    with onglet_types:
        st.subheader("Incidents par type")
        items_types = compter_par(filtre, "type")
        st.echarts_chart(
            options_barres(items_types, couleurs_type=True, rotation=15),
            height=390,
            alt="Répartition des incidents fictifs par type, chaque type reprend la couleur de la carte.",
        )

    with onglet_quartiers:
        st.subheader("Incidents par quartier")
        items_quartiers = compter_par(filtre, "quartier")
        st.echarts_chart(
            options_barres(items_quartiers, horizontal=True),
            height=420,
            alt="Nombre d'incidents fictifs par quartier, classés du plus touché au moins touché.",
        )

    with onglet_heures:
        st.subheader("Incidents par heure locale (Dakar)")
        st.echarts_chart(
            options_barres(
                tableau_heures(filtre),
                rotation=45,
                afficher_valeurs=False,
            ),
            height=420,
            alt="Répartition des incidents fictifs sur les 24 heures de la journée à Dakar.",
        )
