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
from visualization import carte  # noqa: E402

FICHIER = ROOT / "data" / "incidents.csv"


@st.cache_data
def charger() -> pd.DataFrame:
    """Charge et nettoie les incidents, ajoute l'heure et le mois de Dakar."""
    df = nettoyer(FICHIER)
    dates = pd.to_datetime(df["date"], utc=True).dt.tz_convert("Africa/Dakar")
    df["heure"] = dates.dt.strftime("%H h")
    df["mois"] = dates.dt.strftime("%Y-%m")
    return df


def tableau(df: pd.DataFrame, colonne: str) -> pd.DataFrame:
    return pd.DataFrame(compter_par(df, colonne), columns=[colonne, "incidents"])


def carte_html(df: pd.DataFrame) -> str:
    with tempfile.TemporaryDirectory() as dossier:
        chemin = carte(df, Path(dossier) / "carte.html")
        return chemin.read_text(encoding="utf-8")


st.set_page_config(page_title="CrimeScope Dakar", layout="wide")
st.title("CrimeScope Dakar")
st.warning(
    "Démonstration : tous les incidents sont fictifs. "
    "Ils ne disent rien de la criminalité réelle à Dakar."
)

donnees = charger()

with st.sidebar:
    st.header("Filtres")
    quartiers = st.multiselect("Quartier", sorted(donnees["quartier"].unique()))
    types = st.multiselect("Type d'incident", sorted(donnees["type"].unique()))
    mois = st.multiselect("Mois", sorted(donnees["mois"].unique()))
    st.caption("Un filtre vide garde tout.")

filtre = donnees
for colonne, choix in (("quartier", quartiers), ("type", types), ("mois", mois)):
    if choix:
        filtre = filtre[filtre[colonne].isin(choix)]

st.metric("Incidents affichés", len(filtre))

if filtre.empty:
    st.info("Aucun incident pour ces filtres. Retire un filtre.")
    st.stop()

st.iframe(carte_html(filtre), height=560)

gauche, droite = st.columns(2)
with gauche:
    st.subheader("Par type")
    st.bar_chart(tableau(filtre, "type"), x="type", y="incidents")
with droite:
    st.subheader("Par quartier")
    st.bar_chart(tableau(filtre, "quartier"), x="quartier", y="incidents")

st.subheader("Par heure (Dakar)")
st.bar_chart(tableau(filtre, "heure"), x="heure", y="incidents")
