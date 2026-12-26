"""CrimeScope en ligne (app.py). Lancement : streamlit run app.py"""
from __future__ import annotations

import html
import logging
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from analysis import compter_par  # noqa: E402
from cleaning import nettoyer  # noqa: E402
from news_monitor import ArticlePresse, collecter_veille  # noqa: E402
from osm_geography import charger_geographie, commune_contenant  # noqa: E402
from pdf_report import generer_rapport_pdf  # noqa: E402
from prediction import prevoir_par_creneau  # noqa: E402
from visualization import COULEURS_TYPE, carte  # noqa: E402

FICHIER = ROOT / "data" / "incidents.csv"
FICHIER_UNODC = ROOT / "data" / "unodc_senegal_violent_offences.csv"
COULEUR_ACCENT = "#2563EB"
SECONDES_PAR_JOUR = 86_400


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


@st.cache_data(ttl=SECONDES_PAR_JOUR)
def charger_veille_presse() -> tuple[list[ArticlePresse], dict[str, str], str]:
    """Met en cache les titres de presse pendant une journée."""
    articles, erreurs = collecter_veille()
    return articles, erreurs, datetime.now(timezone.utc).isoformat()


def carte_html(
    df: pd.DataFrame,
    fond: str = "Clair",
    afficher_points: bool = True,
    afficher_remplissage: bool = True,
) -> str:
    with tempfile.TemporaryDirectory() as dossier:
        chemin = carte(
            df,
            Path(dossier) / "carte.html",
            fond=fond,
            afficher_points=afficher_points,
            afficher_remplissage=afficher_remplissage,
        )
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


def options_prevision(items: list[tuple[str, float]]) -> dict:
    """Construit le graphique des fréquences moyennes projetées par créneau."""
    return {
        "tooltip": {"trigger": "axis"},
        "grid": {"left": 40, "right": 24, "top": 32, "bottom": 28, "containLabel": True},
        "xAxis": {
            "type": "category",
            "data": [libelle for libelle, _ in items],
            "axisLabel": {"interval": 0},
        },
        "yAxis": {
            "type": "value",
            "min": 0,
            "name": "Moyenne / jour",
            "nameTextStyle": {"color": "#94a3b8"},
        },
        "series": [
            {
                "type": "bar",
                "data": [valeur for _, valeur in items],
                "barMaxWidth": 48,
                "itemStyle": {"color": COULEUR_ACCENT},
                "label": {"show": True, "position": "top", "formatter": "{c}"},
            }
        ],
        "animationDuration": 450,
    }


def bloc_entete_kpis(
    total: int,
    type_principal: str,
    nombre_type: int,
    zone_principale: str,
    nombre_zone: int,
    pic_horaire: str,
    nombre_heure: int,
) -> str:
    """Construit l'en-tête accessible et la grille responsive de KPI."""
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
            "Zone principale",
            zone_principale if nombre_zone else "—",
            f"{nombre_zone:,} incident(s)".replace(",", " ")
            if nombre_zone
            else "Aucun résultat",
        ),
        (
            "Pic horaire",
            pic_horaire if nombre_heure else "—",
            f"{nombre_heure:,} incident(s)".replace(",", " ")
            if nombre_heure
            else "Aucun résultat",
        ),
    ]
    cartes = "".join(
        (
            '<article class="cs-kpi">'
            f'<p class="cs-kpi-label">{html.escape(label)}</p>'
            f'<p class="cs-kpi-value">{html.escape(value)}</p>'
            f'<p class="cs-kpi-subtitle">{html.escape(detail)}</p>'
            "</article>"
        )
        for label, value, detail in valeurs
    )
    return f"""
<style>
  .cs-dashboard-head {{
    display: grid;
    gap: 1rem;
    margin: 0 0 1.5rem;
    color: #e2e8f0;
  }}
  .cs-title-row {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 0.8rem 1.2rem;
  }}
  .cs-eyebrow {{
    margin: 0 0 0.3rem;
    color: #94a3b8;
    font-size: 0.72rem;
    font-weight: 650;
    letter-spacing: 0.12em;
  }}
  .cs-title {{
    margin: 0;
    color: #f8fafc;
    font-size: clamp(1.7rem, 2.4vw, 2.25rem);
    font-weight: 700;
    line-height: 1.15;
  }}
  .cs-badge {{
    display: inline-flex;
    align-items: center;
    gap: 0.45rem;
    border: 1px solid rgba(245, 158, 11, 0.34);
    border-radius: 999px;
    background: rgba(245, 158, 11, 0.09);
    color: #fbbf24;
    padding: 0.4rem 0.72rem;
    font-size: 0.68rem;
    font-weight: 700;
    letter-spacing: 0.08em;
  }}
  .cs-badge-dot {{
    width: 0.42rem;
    height: 0.42rem;
    border-radius: 50%;
    background: #f59e0b;
  }}
  .cs-kpis {{
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 0.85rem;
  }}
  .cs-kpi {{
    min-width: 0;
    border: 1px solid rgba(148, 163, 184, 0.16);
    border-radius: 12px;
    background: linear-gradient(145deg, rgba(30, 41, 59, 0.88), rgba(15, 23, 42, 0.94));
    padding: 0.95rem 1rem;
  }}
  .cs-kpi-label {{
    margin: 0;
    color: #94a3b8;
    font-size: 0.72rem;
    font-weight: 650;
    letter-spacing: 0.09em;
    line-height: 1.35;
    overflow-wrap: anywhere;
  }}
  .cs-kpi-value {{
    margin: 0.55rem 0 0;
    color: #f8fafc;
    font-size: clamp(1.05rem, 1.65vw, 1.5rem);
    font-weight: 700;
    line-height: 1.25;
    overflow-wrap: anywhere;
  }}
  .cs-kpi-subtitle {{
    margin: 0.45rem 0 0;
    color: #aab8ca;
    font-size: 0.78rem;
    line-height: 1.4;
    overflow-wrap: anywhere;
  }}
  @media (max-width: 900px) {{
    .cs-kpis {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
  }}
  @media (max-width: 520px) {{
    .cs-kpis {{ grid-template-columns: minmax(0, 1fr); }}
    .cs-title-row {{ align-items: flex-start; }}
  }}
</style>
<section class="cs-dashboard-head" aria-label="Résumé du tableau de bord">
  <div class="cs-title-row">
    <div>
      <p class="cs-eyebrow">CRIMESCOPE · DAKAR</p>
      <h1 class="cs-title">CrimeScope Dakar</h1>
    </div>
    <span class="cs-badge"><span class="cs-badge-dot"></span>DONNÉES FICTIVES</span>
  </div>
  <div class="cs-kpis">{cartes}</div>
</section>
"""


def reinitialiser_filtres() -> None:
    for cle in (
        "filter_departements",
        "filter_communes",
        "filter_quartiers",
        "filter_types",
        "filter_mois",
    ):
        st.session_state[cle] = []


st.set_page_config(
    page_title="CrimeScope Dakar",
    page_icon=":material/analytics:",
    layout="wide",
)

donnees = charger()
geographie = charger_geographie()
options_departements = sorted(
    (departement.nom for departement in geographie.departements)
)

with st.sidebar:
    st.header("Explorer")
    st.caption("Affinez les incidents fictifs affichés sur la carte et les graphiques.")
    departements = st.multiselect(
        "Département",
        options_departements,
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
        key="filter_communes",
    )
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
    resultats_filtres = st.empty()
    st.button(
        "Réinitialiser les filtres",
        icon=":material/restart_alt:",
        key="reset_filters",
        on_click=reinitialiser_filtres,
        width="stretch",
    )

filtre = donnees
for colonne, choix in (
    ("departement", departements),
    ("commune", communes),
    ("quartier", quartiers),
    ("type", types),
    ("mois", mois),
):
    if choix:
        filtre = filtre[filtre[colonne].isin(choix)]

prevision = prevoir_par_creneau(filtre)
donnees_unodc = charger_statistiques_unodc()
type_frequent, nombre_type = meilleure_valeur(filtre, "type")
commune_frequente, nombre_commune = meilleure_valeur(filtre, "commune")
heure_pointe, nombre_heure = meilleure_valeur(filtre, "heure")

resultats_filtres.metric("Résultats filtrés", len(filtre))

st.html(
    bloc_entete_kpis(
        len(filtre),
        type_frequent,
        nombre_type,
        commune_frequente,
        nombre_commune,
        heure_pointe,
        nombre_heure,
    )
)
st.download_button(
    "Télécharger le rapport PDF",
    data=generer_rapport_pdf(
        filtre,
        prevision,
        {
            "Département": departements,
            "Commune": communes,
            "Quartier": quartiers,
            "Type": types,
            "Mois": mois,
        },
        donnees_unodc,
    ),
    file_name="crimescope_rapport.pdf",
    mime="application/pdf",
    key="download_report_pdf",
    icon=":material/download:",
    on_click="ignore",
)

st.warning(
    "Démonstration : toutes les données sont fictives et ne reflètent "
    "aucun incident réel à Dakar."
)
st.subheader("Carte des incidents fictifs")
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
        ),
        height=760,
        alt=(
            "Carte interactive des cinq départements de Dakar, des communes colorées "
            "selon les incidents fictifs filtrés et des quartiers OSM au zoom rapproché."
        ),
    )
st.caption(
    "Limites administratives et noms de quartiers : "
    f"{geographie.attribution}. Licence {geographie.licence}. "
    f"Le snapshot contient {len(geographie.communes)} limites admin_level=8 nommées, "
    "sans garantie d’exhaustivité administrative officielle; "
    f"{len(geographie.quartiers_sans_nom)} objets de quartier sans nom sont omis."
)
st.info(
    "OSM fournit souvent un point ou un tracé de quartier, pas une surface délimitée. "
    "Les incidents fictifs ne reçoivent un nom de quartier que si une zone OSM "
    "polygonale les couvre; sinon le champ reste « Non renseigné »."
)

if filtre.empty:
    st.info("Aucun incident ne correspond à ces filtres. Modifie ou retire un filtre.")

st.subheader("Aperçu analytique")
if filtre.empty:
    st.caption("Les répartitions apparaîtront dès qu’un incident correspondra aux filtres.")
else:
    principales_communes = compter_par(filtre, "commune")[:5]
    principales_heures = sorted(
        (item for item in tableau_heures(filtre) if item[1]),
        key=lambda item: (-item[1], item[0]),
    )[:5]
    col_quartiers, col_heures = st.columns(2)
    with col_quartiers.container(border=True):
        st.markdown("**Communes les plus représentées**")
        st.echarts_chart(
            options_barres(principales_communes, horizontal=True),
            height=260,
            alt="Les cinq communes comptant le plus d'incidents fictifs selon les filtres.",
        )
    with col_heures.container(border=True):
        st.markdown("**Créneaux horaires les plus représentés**")
        st.echarts_chart(
            options_barres(principales_heures, horizontal=True),
            height=260,
            alt="Les cinq heures comptant le plus d'incidents fictifs selon les filtres.",
        )

(
    onglet_types,
    onglet_quartiers,
    onglet_heures,
    onglet_prevision,
    onglet_unodc,
) = st.tabs(
    ["Types", "Quartiers", "Heures", "Prévision (démo)", "UNODC (Sénégal)"]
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
            height=360,
            alt=(
                "Fréquence moyenne illustrative d’incidents fictifs par créneau "
                "de quatre heures pour les filtres sélectionnés."
            ),
        )

with onglet_unodc:
    st.subheader("Statistiques nationales officielles — Sénégal")
    st.caption(
        "Source : UNODC, Crime Trends Survey (CTS). "
        "[Consulter les données et leur téléchargement](https://data.unodc.org/datareport/violent-offences)."
    )
    st.info(
        "Ces statistiques agrégées sont nationales, pas propres à Dakar. "
        "La source ne fournit ici que des observations pour 2015 et 2016. "
        "Certaines catégories se recoupent : ne les additionne pas."
    )
    lignes_unodc = [
        (f"{ligne.year} — {ligne.category}", int(ligne.value))
        for ligne in donnees_unodc.itertuples(index=False)
    ]
    st.echarts_chart(
        options_barres(lignes_unodc, horizontal=True),
        height=390,
        alt=(
            "Statistiques nationales UNODC déclarées pour le Sénégal, "
            "par catégorie d’infraction et pour les années 2015 et 2016."
        ),
    )
    st.dataframe(
        donnees_unodc.rename(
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


@st.fragment(run_every=SECONDES_PAR_JOUR)
def afficher_veille_presse() -> None:
    st.divider()
    st.subheader("Veille presse — Sénégal")
    st.caption(
        "Titres publiés par des médias publics, filtrés par mots-clés et lieux. "
        "Un article n’est pas une confirmation officielle ; un résultat vide "
        "ne signifie pas qu’aucun incident n’a eu lieu."
    )
    if st.button(
        "Actualiser maintenant",
        key="refresh_press_monitor",
        icon=":material/refresh:",
    ):
        charger_veille_presse.clear()

    articles, erreurs, derniere_verification = charger_veille_presse()

    # Enregistrement de la veille presse (idempotent, n'écrase jamais le statut).
    try:
        from database import enregistrer_veille  # noqa: PLC0415

        enregistrer_veille(articles)
    except Exception:
        # La base est indisponible : la veille presse s'affiche quand même.
        logger.exception("Échec de l'enregistrement de la veille presse en base SQLite")

    date_verification = datetime.fromisoformat(derniere_verification).astimezone(
        ZoneInfo("Africa/Dakar")
    )
    st.caption(
        f"Dernière vérification : {date_verification:%d/%m/%Y à %H:%M} "
        "· vérification quotidienne tant que la page reste ouverte."
    )

    if erreurs:
        detail_erreurs = " ".join(
            f"{source} : {erreur}" for source, erreur in erreurs.items()
        )
        if len(erreurs) == 3:
            st.error(f"Tous les flux de presse sont indisponibles. {detail_erreurs}")
        else:
            st.warning(f"Certains flux n’ont pas répondu. {detail_erreurs}")

    if not articles:
        if not erreurs:
            st.info(
                "Aucun titre correspondant n’a été trouvé dans les flux consultés. "
                "Cela ne prouve pas l’absence d’incidents."
            )
        return

    st.caption(f"{len(articles)} titre(s) repéré(s) dans les flux consultés.")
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
            st.link_button(
                article["title"],
                article["url"],
                width="stretch",
                icon=":material/open_in_new:",
            )


afficher_veille_presse()
