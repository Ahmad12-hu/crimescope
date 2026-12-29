"""Données internationales pour ScopIA : UCDP, GDELT et presse mondiale.

Ce module sépare strictement deux niveaux :

1. **UCDP GED** : événements de violence organisée (conflits armés, violences
   non étatiques, violences unilatérales) géolocalisés et sourcés, résumés
   dans des fichiers locaux légers produits par ``src/ingest_ucdp.py`` ;
2. **Presse internationale non vérifiée** : titres et liens collectés via
   l'API publique GDELT DOC 2.0 et des flux RSS internationaux. Aucun texte
   d'article n'est conservé ni affiché.

Aucune question posée à ScopIA n'est enregistrée : seuls des résultats publics
sont mis en cache en mémoire, avec une durée de vie limitée.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from functools import lru_cache
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import time
import unicodedata
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import (
    HTTPRedirectHandler,
    Request,
    build_opener,
    urlopen,
)
import xml.etree.ElementTree as ET

import pandas as pd

from url_security import url_https_publique, url_https_publique_reseau

RACINE = Path(__file__).resolve().parent.parent
DOSSIER_DATA = RACINE / "data"
FICHIER_UCDP_PAYS = DOSSIER_DATA / "ucdp_pays.csv"
FICHIER_UCDP_EVENEMENTS = DOSSIER_DATA / "ucdp_evenements_recents.csv"

SOURCE_UCDP = "UCDP GED 26.1 (Université d'Uppsala)"
LIEN_UCDP = "https://ucdp.uu.se/downloads/"
LIEN_GDELT = "https://www.gdeltproject.org/"
API_GDELT = "https://api.gdeltproject.org/api/v2/doc/doc"

DUREE_CACHE_SECONDES = 900
DUREE_CACHE_ERREUR_SECONDES = 120
TAILLE_MAX_REPONSE = 1_000_000
TIMEOUT_RESEAU = 5

FLUX_INTERNATIONAUX = (
    ("RFI", "https://www.rfi.fr/fr/rss"),
    ("France 24", "https://www.france24.com/fr/rss"),
    ("BBC World", "https://feeds.bbci.co.uk/news/world/rss.xml"),
    ("ONU Info", "https://news.un.org/feed/subscribe/fr/news/all/rss.xml"),
    ("Al Jazeera", "https://www.aljazeera.com/xml/rss/all.xml"),
    ("Le Monde International", "https://www.lemonde.fr/international/rss_full.xml"),
)

TYPES_VIOLENCE_FR = {
    "conflit arme etatique": "conflit armé étatique",
    "violence non etatique": "violence non étatique",
    "violence unilaterale": "violence unilatérale",
}

REGIONS_MONDE = {
    "Afrique": ("afrique", "africa", "africain", "africaine"),
    "Europe": ("europe", "europeen", "europeenne", "union europeenne"),
    "Asie": ("asie", "asia", "asiatique"),
    "Amériques": (
        "ameriques",
        "amerique",
        "amerique du nord",
        "amerique du sud",
        "amerique latine",
        "americas",
    ),
    "Moyen-Orient": ("moyen orient", "proche orient", "middle east"),
    "Océanie": ("oceanie", "oceania", "pacifique"),
}

REGIONS_UCDP_VERS_FR = {
    "Africa": "Afrique",
    "Europe": "Europe",
    "Asia": "Asie",
    "Americas": "Amériques",
    "Middle East": "Moyen-Orient",
}

# nom français -> (nom UCDP éventuel, alias supplémentaires)
PAYS_MONDE: dict[str, tuple[str | None, tuple[str, ...]]] = {
    "Afghanistan": ("Afghanistan", ("afghan",)),
    "Afrique du Sud": ("South Africa", ("south africa",)),
    "Albanie": ("Albania", ("albania",)),
    "Algérie": ("Algeria", ("algerie", "algeria")),
    "Allemagne": ("Germany", ("allemagne", "germany")),
    "Angola": ("Angola", ()),
    "Arabie saoudite": ("Saudi Arabia", ("saudi arabia",)),
    "Argentine": ("Argentina", ("argentina",)),
    "Arménie": ("Armenia", ("armenia",)),
    "Australie": ("Australia", ("australia",)),
    "Autriche": ("Austria", ("austria",)),
    "Azerbaïdjan": ("Azerbaijan", ("azerbaijan",)),
    "Bahreïn": ("Bahrain", ("bahrain",)),
    "Bangladesh": ("Bangladesh", ()),
    "Belgique": ("Belgium", ("belgium",)),
    "Bénin": ("Benin", ("benin",)),
    "Bhoutan": ("Bhutan", ("bhutan",)),
    "Biélorussie": (None, ("belarus", "bielorussie")),
    "Birmanie": ("Myanmar (Burma)", ("myanmar", "burma")),
    "Bolivie": ("Bolivia", ("bolivia",)),
    "Bosnie-Herzégovine": ("Bosnia-Herzegovina", ("bosnie", "bosnia")),
    "Botswana": ("Botswana", ()),
    "Brésil": ("Brazil", ("brazil",)),
    "Bulgarie": (None, ("bulgaria",)),
    "Burkina Faso": ("Burkina Faso", ("burkina",)),
    "Burundi": ("Burundi", ()),
    "Cambodge": ("Cambodia (Kampuchea)", ("cambodia", "kampuchea")),
    "Cameroun": ("Cameroon", ("cameroon",)),
    "Canada": (None, ("canada",)),
    "Centrafrique": (
        "Central African Republic",
        ("republique centrafricaine", "central african republic"),
    ),
    "Chili": (None, ("chile",)),
    "Chine": ("China", ("china",)),
    "Chypre": ("Cyprus", ("cyprus",)),
    "Colombie": ("Colombia", ("colombia",)),
    "Comores": ("Comoros", ("comoros",)),
    "Congo": ("Congo", ("congo brazzaville", "republique du congo")),
    "Corée du Nord": (None, ("coree du nord", "north korea")),
    "Corée du Sud": (None, ("coree du sud", "south korea")),
    "Costa Rica": ("Costa Rica", ("costa rica",)),
    "Côte d'Ivoire": ("Ivory Coast", ("cote d ivoire", "ivory coast")),
    "Croatie": ("Croatia", ("croatia",)),
    "Cuba": (None, ("cuba",)),
    "Danemark": (None, ("denmark", "danemark")),
    "Djibouti": ("Djibouti", ()),
    "Égypte": ("Egypt", ("egypt",)),
    "Émirats arabes unis": ("United Arab Emirates", ("emirats", "uae")),
    "Équateur": ("Ecuador", ("ecuador",)),
    "Érythrée": ("Eritrea", ("eritrea",)),
    "Espagne": ("Spain", ("spain",)),
    "Estonie": (None, ("estonia",)),
    "Eswatini": ("Kingdom of eSwatini (Swaziland)", ("swaziland",)),
    "États-Unis": (
        "United States of America",
        ("etats unis", "usa", "united states", "amerique du nord"),
    ),
    "Éthiopie": ("Ethiopia", ("ethiopia",)),
    "Finlande": (None, ("finland",)),
    "France": ("France", ("french",)),
    "Gabon": (None, ("gabon",)),
    "Gambie": ("Gambia", ("gambia",)),
    "Gaza": (None, ("gaza", "palestine", "cisjordanie")),
    "Géorgie": ("Georgia", ("georgia",)),
    "Ghana": ("Ghana", ()),
    "Grèce": (None, ("greece",)),
    "Guatemala": ("Guatemala", ()),
    "Guinée": ("Guinea", ("guinea",)),
    "Guinée-Bissau": ("Guinea-Bissau", ("guinea bissau",)),
    "Guinée équatoriale": (None, ("guinee equatoriale", "equatorial guinea")),
    "Guyana": ("Guyana", ()),
    "Haïti": ("Haiti", ("haiti",)),
    "Honduras": ("Honduras", ()),
    "Hongrie": (None, ("hungary",)),
    "Inde": ("India", ("india",)),
    "Indonésie": ("Indonesia", ("indonesia",)),
    "Irak": ("Iraq", ("iraq",)),
    "Iran": ("Iran", ("iran",)),
    "Irlande": (None, ("ireland",)),
    "Islande": (None, ("iceland",)),
    "Israël": ("Israel", ("israel",)),
    "Italie": ("Italy", ("italy",)),
    "Jamaïque": ("Jamaica", ("jamaica",)),
    "Japon": (None, ("japan",)),
    "Jordanie": ("Jordan", ("jordan",)),
    "Kazakhstan": (None, ("kazakhstan",)),
    "Kenya": ("Kenya", ("kenia",)),
    "Kirghizistan": ("Kyrgyzstan", ("kyrgyzstan",)),
    "Koweït": ("Kuwait", ("kuwait",)),
    "Laos": ("Laos", ()),
    "Lesotho": ("Lesotho", ()),
    "Liban": ("Lebanon", ("lebanon",)),
    "Libéria": ("Liberia", ("liberia",)),
    "Libye": ("Libya", ("libya",)),
    "Lituanie": (None, ("lithuania",)),
    "Luxembourg": (None, ("luxembourg",)),
    "Macédoine du Nord": ("North Macedonia", ("macedoine", "north macedonia")),
    "Madagascar": ("Madagascar (Malagasy)", ("malagasy",)),
    "Malaisie": ("Malaysia", ("malaysia",)),
    "Malawi": (None, ("malawi",)),
    "Mali": ("Mali", ("malien", "malienne")),
    "Malte": ("Malta", ("malta",)),
    "Maroc": ("Morocco", ("morocco",)),
    "Maurice": (None, ("mauritius",)),
    "Mauritanie": ("Mauritania", ("mauritania",)),
    "Mexique": ("Mexico", ("mexico",)),
    "Moldavie": ("Moldova", ("moldova",)),
    "Mongolie": (None, ("mongolia",)),
    "Mozambique": ("Mozambique", ()),
    "Namibie": ("Namibia", ("namibia",)),
    "Népal": ("Nepal", ("nepal",)),
    "Nicaragua": ("Nicaragua", ()),
    "Niger": ("Niger", ("nigerien", "nigerienne")),
    "Nigéria": ("Nigeria", ("nigeria",)),
    "Norvège": (None, ("norway",)),
    "Nouvelle-Zélande": (None, ("new zealand",)),
    "Ouganda": ("Uganda", ("uganda",)),
    "Ouzbékistan": ("Uzbekistan", ("uzbekistan",)),
    "Pakistan": ("Pakistan", ()),
    "Panama": ("Panama", ()),
    "Papouasie-Nouvelle-Guinée": (
        "Papua New Guinea",
        ("papua new guinea", "papouasie"),
    ),
    "Paraguay": ("Paraguay", ()),
    "Pays-Bas": ("Netherlands", ("netherlands", "hollande")),
    "Pérou": ("Peru", ("peru",)),
    "Philippines": ("Philippines", ()),
    "Pologne": ("Poland", ("poland",)),
    "Portugal": (None, ("portugal",)),
    "Qatar": ("Qatar", ()),
    "République démocratique du Congo": (
        "DR Congo (Zaire)",
        ("rdc", "congo kinshasa", "democratic republic of the congo", "drc"),
    ),
    "Roumanie": ("Romania", ("romania",)),
    "Royaume-Uni": (
        "United Kingdom",
        ("royaume uni", "angleterre", "uk", "united kingdom", "britain"),
    ),
    "Russie": ("Russia (Soviet Union)", ("russie", "russia", "urss")),
    "Rwanda": ("Rwanda", ()),
    "Salvador": ("El Salvador", ("el salvador",)),
    "Sénégal": ("Senegal", ("senegal",)),
    "Serbie": ("Serbia (Yugoslavia)", ("serbie", "serbia", "yougoslavie")),
    "Sierra Leone": ("Sierra Leone", ()),
    "Singapour": (None, ("singapore",)),
    "Slovaquie": (None, ("slovakia",)),
    "Slovénie": (None, ("slovenia",)),
    "Somalie": ("Somalia", ("somalia",)),
    "Soudan": ("Sudan", ("sudan",)),
    "Soudan du Sud": ("South Sudan", ("south sudan",)),
    "Sri Lanka": ("Sri Lanka", ()),
    "Suède": ("Sweden", ("sweden",)),
    "Suisse": (None, ("switzerland", "suisse")),
    "Syrie": ("Syria", ("syria",)),
    "Tadjikistan": ("Tajikistan", ("tajikistan",)),
    "Taïwan": (None, ("taiwan",)),
    "Tanzanie": ("Tanzania", ("tanzania",)),
    "Tchad": ("Chad", ("chad",)),
    "Tchéquie": (None, ("czechia", "republique tcheque")),
    "Thaïlande": ("Thailand", ("thailand",)),
    "Togo": ("Togo", ()),
    "Trinité-et-Tobago": ("Trinidad and Tobago", ("trinidad",)),
    "Tunisie": ("Tunisia", ("tunisia",)),
    "Turquie": ("Turkey", ("turkey", "turquie")),
    "Ukraine": ("Ukraine", ()),
    "Uruguay": (None, ("uruguay",)),
    "Venezuela": ("Venezuela", ()),
    "Viêt Nam": (None, ("vietnam", "viet nam")),
    "Yémen": ("Yemen (North Yemen)", ("yemen",)),
    "Zambie": ("Zambia", ("zambia",)),
    "Zimbabwe": ("Zimbabwe (Rhodesia)", ("rhodesia",)),
}

MOTS_INCIDENTS_FR_EN = (
    "meurtre",
    "assassinat",
    "homicide",
    "tuerie",
    "fusillade",
    "attentat",
    "attaque",
    "bombardement",
    "explosion",
    "cambriolage",
    "braquage",
    "agression",
    "viol",
    "violence",
    "enlevement",
    "kidnapping",
    "terrorisme",
    "crime",
    "delit",
    "drogue",
    "trafic",
    "incendie",
    "accident",
    "naufrage",
    "massacre",
    "guerre",
    "conflit",
    "abattu",
    "blesse",
    "arrestation",
    "perquisition",
    "fraude",
    "escroquerie",
    "corruption",
    "piraterie",
    "murder",
    "killing",
    "killed",
    "shooting",
    "stabbing",
    "attack",
    "bombing",
    "blast",
    "robbery",
    "burglary",
    "rape",
    "assault",
    "violence",
    "kidnap",
    "abduction",
    "terror",
    "massacre",
    "war",
    "conflict",
    "insurgent",
    "militant",
    "extremist",
    "gang",
    "drug",
    "trafficking",
    "arrest",
    "fraud",
)
MOTIFS_INCIDENTS = tuple(
    re.compile(rf"\b{re.escape(mot)}\w*\b") for mot in MOTS_INCIDENTS_FR_EN
) + (re.compile(r"\bvols?\b"),)
MOTIF_VOLS_ANNULES = re.compile(
    r"\bvols?\s+(?:annul|retard|report|supprim|deprogram)\w*\b"
)

_MOTIF_DOCTYPE_XML = re.compile(r"<!\s*(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)

_CACHE_FLUX: dict[str, Any] = {}
_CACHE_GDELT: dict[str, tuple[float, list[dict[str, Any]], str | None]] = {}


def _normaliser(texte: object) -> str:
    """Normalise casse, accents, ligatures et ponctuation en espaces."""
    valeur = str(texte or "")
    valeur = valeur.translate(str.maketrans({"œ": "oe", "Œ": "oe", "æ": "ae", "Æ": "ae"}))
    decompose = unicodedata.normalize("NFKD", valeur.casefold())
    sans_accents = "".join(
        caractere for caractere in decompose if not unicodedata.combining(caractere)
    )
    caracteres = [
        caractere if caractere.isalnum() else " " for caractere in sans_accents
    ]
    return " ".join("".join(caracteres).split())


def _texte_propre(valeur: object, limite: int = 300) -> str:
    texte = " ".join(str(valeur or "").split())
    texte = "".join(
        caractere for caractere in texte if ord(caractere) >= 32 and ord(caractere) != 127
    )
    if len(texte) > limite:
        texte = texte[: limite - 1].rstrip() + "…"
    return texte


def _alias_pays() -> list[tuple[str, str]]:
    """Retourne (alias normalisé, nom français), du plus long au plus court."""
    entrees: list[tuple[str, str]] = []
    for nom, (nom_ucdp, alias) in PAYS_MONDE.items():
        formes = {nom, *alias}
        if nom_ucdp:
            formes.add(nom_ucdp)
            formes.add(nom_ucdp.split(" (")[0])
        for forme in formes:
            normalise = _normaliser(forme)
            if len(normalise) >= 3:
                entrees.append((normalise, nom))
    entrees.sort(key=lambda entree: len(entree[0]), reverse=True)
    return entrees


_ALIAS_PAYS = _alias_pays()
_NOM_UCDP_VERS_FR = {
    nom_ucdp: nom_fr
    for nom_fr, (nom_ucdp, _alias) in PAYS_MONDE.items()
    if nom_ucdp
}


def _nom_pays_affiche(nom: str) -> str:
    return _NOM_UCDP_VERS_FR.get(nom, nom)


def detecter_pays(question: str) -> list[str]:
    """Détecte les pays français cités dans une question (sans doublons)."""
    texte = _normaliser(question)
    trouves: list[str] = []
    for alias, nom in _ALIAS_PAYS:
        if re.search(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", texte):
            if nom not in trouves:
                trouves.append(nom)
            texte = re.sub(
                rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", " ", texte
            )
    return trouves


def detecter_regions(question: str) -> list[str]:
    texte = _normaliser(question)
    trouves: list[str] = []
    for region, alias in REGIONS_MONDE.items():
        if any(
            re.search(rf"(?<![a-z0-9]){re.escape(_normaliser(forme))}(?![a-z0-9])", texte)
            for forme in alias
        ):
            trouves.append(region)
    return trouves


def _est_question_globale(question_normalisee: str) -> bool:
    motifs = (
        r"\bmonde\b",
        r"\bmondial\w*\b",
        r"\binternational\w*\b",
        r"\bplanete\b",
        r"\b(?:tous les pays|pays du monde|hors du senegal|hors senegal)\b",
        r"\b(?:dans le monde|a l etranger|a l international)\b",
    )
    return any(re.search(motif, question_normalisee) for motif in motifs)


def question_concerne_monde(question: str) -> bool:
    """Retourne True si la question porte sur les données internationales."""
    normalisee = _normaliser(question)
    if _est_question_globale(normalisee):
        return True
    pays = detecter_pays(question)
    if any(nom != "Sénégal" for nom in pays):
        return True
    if not pays and detecter_regions(question):
        return True
    return False


def _nom_ucdp_pour(pays_fr: str) -> str | None:
    entree = PAYS_MONDE.get(pays_fr)
    return entree[0] if entree else None


def _alias_recherche_pays(pays_fr: str) -> list[str]:
    entree = PAYS_MONDE.get(pays_fr)
    formes = [pays_fr]
    if entree:
        nom_ucdp, alias = entree
        formes.extend(alias)
        if nom_ucdp:
            formes.append(nom_ucdp)
            formes.append(nom_ucdp.split(" (")[0])
    return [_normaliser(forme) for forme in formes if _normaliser(forme)]


@lru_cache(maxsize=4)
def _charger_ucdp(
    chemin_pays: str, chemin_evenements: str
) -> tuple[pd.DataFrame, pd.DataFrame]:
    colonnes_pays = [
        "pays",
        "region",
        "annee",
        "type_violence",
        "evenements",
        "morts",
        "morts_civiles",
    ]
    colonnes_evenements = [
        "date_debut",
        "date_fin",
        "pays",
        "region",
        "type_violence",
        "morts",
        "morts_civiles",
        "latitude",
        "longitude",
    ]
    try:
        pays = pd.read_csv(chemin_pays)
    except (FileNotFoundError, OSError, ValueError, pd.errors.EmptyDataError):
        pays = pd.DataFrame(columns=colonnes_pays)
    try:
        evenements = pd.read_csv(chemin_evenements)
    except (FileNotFoundError, OSError, ValueError, pd.errors.EmptyDataError):
        evenements = pd.DataFrame(columns=colonnes_evenements)
    if "annee" in pays.columns:
        pays["annee"] = pd.to_numeric(pays["annee"], errors="coerce").fillna(0).astype(int)
    for colonne in ("evenements", "morts", "morts_civiles"):
        if colonne in pays.columns:
            pays[colonne] = (
                pd.to_numeric(pays[colonne], errors="coerce").fillna(0).astype(int)
            )
    for colonne in ("morts", "morts_civiles"):
        if colonne in evenements.columns:
            evenements[colonne] = (
                pd.to_numeric(evenements[colonne], errors="coerce").fillna(0).astype(int)
            )
    return pays, evenements


def _type_violence_libelle(valeur: object) -> str:
    cle = str(valeur or "").strip()
    return TYPES_VIOLENCE_FR.get(cle, cle or "type non renseigné")


def _resumer_par_type(df: pd.DataFrame) -> list[dict[str, Any]]:
    if df.empty:
        return []
    groupe = (
        df.groupby("type_violence", as_index=False)[["evenements", "morts"]]
        .sum()
        .sort_values(["evenements", "morts"], ascending=False)
    )
    return [
        {
            "type": _type_violence_libelle(ligne.type_violence),
            "evenements": int(ligne.evenements),
            "morts": int(ligne.morts),
        }
        for ligne in groupe.itertuples(index=False)
    ]


def _resumer_par_pays(df: pd.DataFrame, limite: int = 8) -> list[dict[str, Any]]:
    if df.empty:
        return []
    region_par_pays = (
        df.dropna(subset=["region"])
        .groupby("pays")["region"]
        .first()
        .to_dict()
        if "region" in df.columns
        else {}
    )
    groupe = (
        df.groupby("pays", as_index=False)[["evenements", "morts"]]
        .sum()
        .sort_values(["evenements", "morts"], ascending=False)
        .head(limite)
    )
    return [
        {
            "pays": _nom_pays_affiche(str(ligne.pays)),
            "region": REGIONS_UCDP_VERS_FR.get(
                str(region_par_pays.get(ligne.pays, "")), ""
            ),
            "evenements": int(ligne.evenements),
            "morts": int(ligne.morts),
        }
        for ligne in groupe.itertuples(index=False)
    ]


def _resumer_ucdp(
    pays_fr: list[str], regions_fr: list[str]
) -> dict[str, Any]:
    df_pays, df_evenements = _charger_ucdp(
        str(FICHIER_UCDP_PAYS), str(FICHIER_UCDP_EVENEMENTS)
    )
    if df_pays.empty:
        return {
            "disponible": False,
            "message": "Extrait UCDP indisponible pour le moment.",
        }

    derniere_annee = int(df_pays["annee"].max())
    base: dict[str, Any] = {
        "disponible": True,
        "source": SOURCE_UCDP,
        "lien": LIEN_UCDP,
        "derniere_annee": derniere_annee,
        "annee_min": int(df_pays["annee"].min()),
    }

    noms_ucdp = [
        nom for nom in (_nom_ucdp_pour(pays) for pays in pays_fr) if nom
    ]
    regions_ucdp = [
        code
        for code, libelle in REGIONS_UCDP_VERS_FR.items()
        if libelle in regions_fr
    ]

    if pays_fr:
        selection = df_pays[df_pays["pays"].isin(noms_ucdp)]
        portee = "pays"
    elif regions_fr:
        if not regions_ucdp:
            selection = df_pays.iloc[0:0]
        else:
            selection = df_pays[df_pays["region"].isin(regions_ucdp)]
        portee = "region"
    else:
        selection = df_pays
        portee = "monde"

    base["portee"] = portee
    base["total_historique"] = {
        "evenements": int(selection["evenements"].sum()),
        "morts": int(selection["morts"].sum()),
        "morts_civiles": int(selection["morts_civiles"].sum()),
    }

    if selection.empty:
        base["selection_vide"] = True
        base["pays"] = []
        base["par_type"] = []
        base["par_annee"] = []
        base["evenements_recents"] = []
        return base

    annee_reference = int(selection["annee"].max())
    recent = selection[selection["annee"] == annee_reference]
    base["annee_reference"] = annee_reference
    base["recent"] = {
        "evenements": int(recent["evenements"].sum()),
        "morts": int(recent["morts"].sum()),
        "morts_civiles": int(recent["morts_civiles"].sum()),
        "nombre_pays": int(recent["pays"].nunique()),
    }
    base["par_type"] = _resumer_par_type(recent)
    base["par_pays"] = _resumer_par_pays(recent)

    par_annee = (
        selection.groupby("annee", as_index=False)[["evenements", "morts"]]
        .sum()
        .sort_values("annee", ascending=False)
        .head(8)
        .sort_values("annee")
    )
    base["par_annee"] = [
        {
            "annee": int(ligne.annee),
            "evenements": int(ligne.evenements),
            "morts": int(ligne.morts),
        }
        for ligne in par_annee.itertuples(index=False)
    ]

    evenements = df_evenements
    if not evenements.empty:
        if pays_fr:
            evenements = evenements[evenements["pays"].isin(noms_ucdp)]
        elif regions_fr:
            if regions_ucdp:
                pays_region = df_pays[df_pays["region"].isin(regions_ucdp)][
                    "pays"
                ].unique()
                evenements = evenements[evenements["pays"].isin(pays_region)]
            else:
                evenements = evenements.iloc[0:0]
        evenements = evenements.sort_values(
            ["date_debut", "morts"], ascending=[False, False]
        ).head(12)
    base["evenements_recents"] = [
        {
            "date": str(ligne.date_debut),
            "pays": _nom_pays_affiche(str(ligne.pays)),
            "region": str(ligne.region or ""),
            "type": _type_violence_libelle(ligne.type_violence),
            "morts": int(ligne.morts),
            "morts_civiles": int(ligne.morts_civiles),
        }
        for ligne in evenements.itertuples(index=False)
    ]
    return base


class _ExtracteurTexte(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._ignored_tags: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style"}:
            self._ignored_tags.append(tag)

    def handle_endtag(self, tag: str) -> None:
        if self._ignored_tags and tag == self._ignored_tags[-1]:
            self._ignored_tags.pop()

    def handle_data(self, data: str) -> None:
        if not self._ignored_tags:
            self.parts.append(data)


def _texte_description(description: str) -> str:
    extracteur = _ExtracteurTexte()
    try:
        extracteur.feed(description)
    except Exception:
        return ""
    return " ".join(" ".join(extracteur.parts).split())


def _date_iso_rss(pub_date: str) -> str:
    if not pub_date:
        return ""
    try:
        date = parsedate_to_datetime(pub_date)
    except (TypeError, ValueError, OverflowError):
        try:
            date = datetime.fromisoformat(pub_date.replace("Z", "+00:00"))
        except (TypeError, ValueError):
            return ""
    if date.tzinfo is None:
        date = date.replace(tzinfo=timezone.utc)
    return date.astimezone(timezone.utc).isoformat()


def _date_iso_gdelt(seendate: str) -> str:
    correspondance = re.match(
        r"^(\d{4})(\d{2})(\d{2})T?(\d{2})(\d{2})(\d{2})Z?$", str(seendate or "")
    )
    if not correspondance:
        return ""
    morceaux = correspondance.groups()
    return (
        f"{morceaux[0]}-{morceaux[1]}-{morceaux[2]}T"
        f"{morceaux[3]}:{morceaux[4]}:{morceaux[5]}+00:00"
    )


def _ressemble_incident(titre: str) -> bool:
    normalise = _normaliser(titre)
    if not normalise:
        return False
    if MOTIF_VOLS_ANNULES.search(normalise):
        return False
    return any(motif.search(normalise) for motif in MOTIFS_INCIDENTS)


def analyser_flux_international(
    xml_bytes: bytes, source: str
) -> list[dict[str, Any]]:
    """Extrait titres, liens et dates d'un flux RSS/Atom sans garder le corps."""
    texte_xml = xml_bytes.decode("utf-8", errors="ignore")
    if _MOTIF_DOCTYPE_XML.search(texte_xml):
        raise ET.ParseError("Déclaration DOCTYPE/ENTITY XML refusée.")
    racine = ET.fromstring(xml_bytes)
    articles: list[dict[str, Any]] = []

    items = list(racine.findall(".//item"))
    if not items:
        items = list(racine.findall(".//{http://www.w3.org/2005/Atom}entry"))
    for element in items[:60]:
        titre = _texte_propre(element.findtext("title") or "")
        lien = (element.findtext("link") or "").strip()
        if not lien:
            lien_element = element.find(
                "{http://www.w3.org/2005/Atom}link"
            )
            if lien_element is not None:
                lien = (lien_element.get("href") or "").strip()
        description = _texte_description(
            element.findtext("description")
            or element.findtext("summary")
            or ""
        )
        date_brute = (
            element.findtext("pubDate")
            or element.findtext("published")
            or element.findtext("updated")
            or ""
        )
        if not titre or not url_https_publique(lien):
            continue
        articles.append(
            {
                "titre": titre,
                "description": description,
                "source": source,
                "date": _date_iso_rss(date_brute.strip()),
                "url": lien,
            }
        )
    return articles


class _RedirectHTTPSPublicHandler(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not url_https_publique_reseau(newurl):
            raise URLError("Redirection refusée vers une URL non sécurisée.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_OPENER_HTTPS = build_opener(_RedirectHTTPSPublicHandler())


def _lire_flux(source: str, url: str) -> tuple[str, list[dict[str, Any]], str | None]:
    if not url_https_publique_reseau(url):
        return source, [], "URL de flux non sécurisée."
    requete = Request(
        url,
        headers={
            "User-Agent": "CrimeScope/1.0 (veille internationale RSS)",
            "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml",
        },
    )
    try:
        with _OPENER_HTTPS.open(requete, timeout=TIMEOUT_RESEAU) as reponse:
            contenu = reponse.read(TAILLE_MAX_REPONSE + 1)
        if len(contenu) > TAILLE_MAX_REPONSE:
            return source, [], "Flux trop volumineux."
        return source, analyser_flux_international(contenu, source), None
    except HTTPError as exc:
        return source, [], f"HTTP {exc.code}"
    except (URLError, TimeoutError, OSError):
        return source, [], "connexion impossible"
    except ET.ParseError:
        return source, [], "flux XML invalide"


def _recuperer_flux_internationaux() -> tuple[
    list[dict[str, Any]], dict[str, str]
]:
    maintenant = time.time()
    if _CACHE_FLUX:
        duree_flux = (
            DUREE_CACHE_SECONDES
            if _CACHE_FLUX.get("articles")
            else DUREE_CACHE_ERREUR_SECONDES
        )
        if maintenant - float(_CACHE_FLUX.get("date", 0)) < duree_flux:
            return _CACHE_FLUX["articles"], _CACHE_FLUX["erreurs"]

    resultats: dict[str, tuple[list[dict[str, Any]], str | None]] = {}
    with ThreadPoolExecutor(max_workers=len(FLUX_INTERNATIONAUX)) as pool:
        travaux = {
            pool.submit(_lire_flux, source, url): source
            for source, url in FLUX_INTERNATIONAUX
        }
        for travail in as_completed(travaux):
            source, articles, erreur = travail.result()
            resultats[source] = (articles, erreur)

    articles: list[dict[str, Any]] = []
    erreurs: dict[str, str] = {}
    for source, _ in FLUX_INTERNATIONAUX:
        articles_source, erreur = resultats.get(source, ([], "flux indisponible"))
        if erreur:
            erreurs[source] = erreur
        articles.extend(articles_source)
    _CACHE_FLUX.update(
        {
            "date": maintenant,
            "articles": articles,
            "erreurs": erreurs,
        }
    )
    return articles, erreurs


def _requete_gdelt(pays_fr: list[str], regions_fr: list[str]) -> str:
    termes = (
        "crime",
        "meurtre",
        "murder",
        "killing",
        "attack",
        "attentat",
        "shooting",
        "fusillade",
        "bombing",
        "kidnapping",
        "enlevement",
    )
    sujet = f"({' OR '.join(termes)})"
    if pays_fr:
        noms: list[str] = []
        for pays in pays_fr:
            for forme in (pays, *PAYS_MONDE.get(pays, (None, ()))[1]):
                if forme and forme not in noms:
                    noms.append(forme)
            nom_ucdp = _nom_ucdp_pour(pays)
            if nom_ucdp:
                noms.append(nom_ucdp.split(" (")[0])
        geographie = "(" + " OR ".join(f'"{nom}"' for nom in noms[:8]) + ")"
        return f"{geographie} {sujet}"
    if regions_fr:
        alias: list[str] = []
        for region in regions_fr:
            alias.extend(REGIONS_MONDE.get(region, (region,)))
        geographie = "(" + " OR ".join(f'"{nom}"' for nom in alias[:8]) + ")"
        return f"{geographie} {sujet}"
    return sujet


def _interroger_gdelt(
    pays_fr: list[str], regions_fr: list[str]
) -> tuple[list[dict[str, Any]], str | None]:
    requete_texte = _requete_gdelt(pays_fr, regions_fr)
    maintenant = time.time()
    en_cache = _CACHE_GDELT.get(requete_texte)
    if en_cache:
        horodatage, articles, erreur = en_cache
        duree = DUREE_CACHE_ERREUR_SECONDES if erreur else DUREE_CACHE_SECONDES
        if maintenant - horodatage < duree:
            return articles, erreur

    parametres = urlencode(
        {
            "query": requete_texte,
            "mode": "artlist",
            "format": "json",
            "maxrecords": "10",
            "sort": "datedesc",
            "timespan": "7d",
        }
    )
    requete = Request(
        f"{API_GDELT}?{parametres}",
        headers={
            "User-Agent": "CrimeScope/1.0 (veille internationale GDELT)",
            "Accept": "application/json",
        },
    )
    try:
        with urlopen(requete, timeout=TIMEOUT_RESEAU) as reponse:
            contenu = reponse.read(TAILLE_MAX_REPONSE + 1)
        if len(contenu) > TAILLE_MAX_REPONSE:
            raise ValueError("réponse trop volumineuse")
        donnees = json.loads(contenu.decode("utf-8", errors="replace"))
        if not isinstance(donnees, dict):
            raise ValueError("format inattendu")
        articles: list[dict[str, Any]] = []
        for element in donnees.get("articles", []) or []:
            if not isinstance(element, dict):
                continue
            titre = _texte_propre(element.get("title") or "")
            lien = str(element.get("url") or "").strip()
            if not titre or not url_https_publique(lien):
                continue
            domaine = _texte_propre(element.get("domain") or "GDELT", 80)
            articles.append(
                {
                    "titre": titre,
                    "description": titre,
                    "source": f"GDELT · {domaine}" if domaine else "GDELT",
                    "date": _date_iso_gdelt(str(element.get("seendate") or "")),
                    "url": lien,
                }
            )
        _CACHE_GDELT[requete_texte] = (maintenant, articles, None)
        return articles, None
    except HTTPError as exc:
        erreur = (
            "GDELT indisponible (limite de débit atteinte)."
            if exc.code == 429
            else f"GDELT indisponible (HTTP {exc.code})."
        )
    except (URLError, TimeoutError, OSError):
        erreur = "GDELT indisponible (connexion impossible)."
    except (ValueError, TypeError, UnicodeError):
        erreur = "GDELT indisponible (réponse invalide)."
    _CACHE_GDELT[requete_texte] = (maintenant, [], erreur)
    return [], erreur


def _mots_geographiques(
    pays_fr: list[str], regions_fr: list[str]
) -> list[str]:
    mots: list[str] = []
    for pays in pays_fr:
        mots.extend(_alias_recherche_pays(pays))
    if regions_fr:
        for region in regions_fr:
            for forme in REGIONS_MONDE.get(region, (region,)):
                mots.append(_normaliser(forme))
        try:
            df_pays, _ = _charger_ucdp(
                str(FICHIER_UCDP_PAYS), str(FICHIER_UCDP_EVENEMENTS)
            )
        except Exception:
            df_pays = pd.DataFrame()
        if not df_pays.empty and "region" in df_pays.columns:
            regions_ucdp = [
                code
                for code, libelle in REGIONS_UCDP_VERS_FR.items()
                if libelle in regions_fr
            ]
            noms_ucdp = {
                valeur.split(" (")[0]
                for valeur in df_pays.loc[
                    df_pays["region"].isin(regions_ucdp), "pays"
                ].astype(str)
            }
            for nom, (nom_ucdp, _alias) in PAYS_MONDE.items():
                if nom_ucdp and nom_ucdp.split(" (")[0] in noms_ucdp:
                    mots.extend(_alias_recherche_pays(nom))
    return list(dict.fromkeys(mot for mot in mots if len(mot) >= 3))


def _correspond_geographie(texte_normalise: str, mots: list[str]) -> bool:
    if not mots:
        return True
    return any(
        re.search(
            rf"(?<![a-z0-9]){re.escape(mot)}(?![a-z0-9])", texte_normalise
        )
        for mot in mots
    )


def _collecter_presse_monde_brute(
    pays_fr: list[str], regions_fr: list[str]
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Collecte des titres internationaux non vérifiés (GDELT + RSS)."""
    with ThreadPoolExecutor(max_workers=2) as pool:
        futur_flux = pool.submit(_recuperer_flux_internationaux)
        futur_gdelt = pool.submit(_interroger_gdelt, pays_fr, regions_fr)
        articles_bruts, erreurs_flux = futur_flux.result()
        articles_gdelt, erreur_gdelt = futur_gdelt.result()
    mots = _mots_geographiques(pays_fr, regions_fr)

    articles: list[dict[str, Any]] = []
    for article in articles_bruts:
        texte = _normaliser(
            f"{article.get('titre', '')} {article.get('description', '')}"
        )
        if not _ressemble_incident(article.get("titre", "")):
            continue
        if not _correspond_geographie(texte, mots):
            continue
        articles.append(
            {
                "titre": article["titre"],
                "source": article["source"],
                "date": article.get("date", ""),
                "url": article["url"],
            }
        )

    for article in articles_gdelt:
        texte = _normaliser(
            f"{article.get('titre', '')} {article.get('description', '')}"
        )
        if not _correspond_geographie(texte, mots):
            continue
        articles.append(
            {
                "titre": article["titre"],
                "source": article["source"],
                "date": article.get("date", ""),
                "url": article["url"],
            }
        )

    uniques: dict[str, dict[str, Any]] = {}
    for article in articles:
        cle = _normaliser(article["titre"])
        if cle and cle not in uniques:
            uniques[cle] = article
    tries = sorted(
        uniques.values(),
        key=lambda article: (article.get("date") or "", article.get("titre") or ""),
        reverse=True,
    )[:10]
    erreurs = {
        f"Flux {source}": f"{detail}"
        for source, detail in erreurs_flux.items()
    }
    if erreur_gdelt:
        erreurs["GDELT"] = erreur_gdelt
    return tries, erreurs


def collecter_presse_monde(
    pays_fr: list[str], regions_fr: list[str]
) -> dict[str, Any]:
    """Version publique de la collecte de presse internationale."""
    articles, erreurs = _collecter_presse_monde_brute(pays_fr, regions_fr)
    return {"articles": articles, "erreurs": erreurs}


def construire_contexte_monde(question: str) -> dict[str, Any]:
    """Prépare le contexte international d'une question pour ScopIA."""
    pays_fr = detecter_pays(question)
    regions_fr = detecter_regions(question)
    if pays_fr == ["Sénégal"] and not regions_fr:
        # Une question sur le Sénégal seul reste traitée par les données locales.
        pays_ucdp = []
    else:
        pays_ucdp = pays_fr
    ucdp = _resumer_ucdp(pays_ucdp, regions_fr)
    presse = collecter_presse_monde(pays_fr, regions_fr)
    return {
        "pays": pays_fr,
        "regions": regions_fr,
        "ucdp": ucdp,
        "presse": presse,
        "sources": {
            "ucdp": LIEN_UCDP,
            "gdelt": LIEN_GDELT,
            "flux": [url for _, url in FLUX_INTERNATIONAUX],
        },
    }


def vider_cache() -> None:
    """Vide les caches mémoire (utile pour les tests)."""
    _CACHE_FLUX.clear()
    _CACHE_GDELT.clear()


def executer_extrait_ucdp() -> None:  # pragma: no cover - utilitaire CLI
    from ingest_ucdp import main as main_ingest  # noqa: PLC0415

    main_ingest([])
