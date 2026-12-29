"""Chargement et validation des incidents réels sourcés.

Le fichier `data/incidents_reels.csv` ne contient que des métadonnées
publiques : aucune personne, aucun texte d’article et aucune donnée interne
de police. Toute ligne invalide ou en doublon est refusée avec un message
indiquant son numéro.
"""
from __future__ import annotations

import csv
import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from osm_geography import charger_geographie
from url_security import (
    contient_caracteres_controle,
    contient_formule_tableur,
    url_https_publique,
)

ROOT = Path(__file__).resolve().parent.parent
FICHIER_REELS = ROOT / "data" / "incidents_reels.csv"
COLONNES = (
    "date_evenement",
    "date_publication",
    "type",
    "commune",
    "statut",
    "source",
    "lien",
)
TYPES_AUTORISES = (
    "vol",
    "agression",
    "cambriolage",
    "accident",
    "vandalisme",
    "trafic",
    "incendie",
)
STATUTS_AUTORISES = (
    "rapporté, non confirmé",
    "annoncé officiellement",
)
NON_RENSEIGNE = "Non renseigné"
_DATE_ISO = re.compile(r"\d{4}-\d{2}-\d{2}")


@dataclass(frozen=True)
class ResultatValidation:
    donnees: pd.DataFrame
    erreurs: tuple[str, ...]
    doublons: tuple[int, ...]


@dataclass(frozen=True)
class CouvertureCommunes:
    couvertes: tuple[str, ...]
    non_couvertes: tuple[str, ...]
    total_communes: int
    incidents_sans_commune: int


def _normaliser(texte: object) -> str:
    """Normalise casse, espaces et accents pour comparer sans ambiguïté."""
    valeur = unicodedata.normalize("NFKD", str(texte or ""))
    sans_accents = "".join(c for c in valeur if not unicodedata.combining(c))
    return " ".join(sans_accents.lower().split())


def _nom_court_commune(nom: str) -> str:
    for prefixe in (
        "Commune de ",
        "Commune du ",
        "Commune d’",
        "Commune d'",
        "Communauté rurale de ",
    ):
        if nom.startswith(prefixe):
            return nom[len(prefixe):]
    return nom


def _index_communes(geographie) -> dict[str, str]:
    candidats: dict[str, set[str]] = {}
    for commune in geographie.communes:
        for libelle in (commune.nom, _nom_court_commune(commune.nom)):
            candidats.setdefault(_normaliser(libelle), set()).add(commune.nom)
    return {
        cle: next(iter(noms))
        for cle, noms in candidats.items()
        if len(noms) == 1
    }


def _date_valide(valeur: str) -> bool:
    if not _DATE_ISO.fullmatch(valeur):
        return False
    try:
        datetime.strptime(valeur, "%Y-%m-%d")
    except ValueError:
        return False
    return True


def _lien_https_valide(valeur: str) -> bool:
    return url_https_publique(valeur)


def _frame_vide() -> pd.DataFrame:
    return pd.DataFrame({colonne: pd.Series(dtype="object") for colonne in COLONNES})


def valider_incidents_reels(
    fichier: str | Path = FICHIER_REELS,
    geographie=None,
) -> ResultatValidation:
    """Lit et valide le CSV des incidents réels sans lever d’exception de ligne."""
    chemin = Path(fichier)
    if not chemin.exists():
        return ResultatValidation(
            _frame_vide(),
            (f"Fichier introuvable : {chemin.name}",),
            (),
        )
    geographie = geographie or charger_geographie()
    index_communes = _index_communes(geographie)

    try:
        with chemin.open(newline="", encoding="utf-8-sig") as flux:
            lecteur = csv.reader(flux)
            try:
                entete = tuple(cellule.strip() for cellule in next(lecteur))
            except StopIteration:
                return ResultatValidation(
                    _frame_vide(),
                    ("Fichier vide : l’en-tête CSV est manquant.",),
                    (),
                )
            if entete != COLONNES:
                return ResultatValidation(
                    _frame_vide(),
                    (
                        "En-tête CSV invalide : attendu "
                        f"{','.join(COLONNES)}.",
                    ),
                    (),
                )
            lignes = list(lecteur)
    except (OSError, UnicodeError, csv.Error):
        return ResultatValidation(
            _frame_vide(),
            ("Impossible de lire le fichier CSV des incidents réels.",),
            (),
        )

    valides: list[dict[str, str]] = []
    erreurs: list[str] = []
    doublons: list[int] = []
    deja_vus: dict[tuple[str, ...], int] = {}
    aujourd_hui = date.today().isoformat()

    for numero, brut in enumerate(lignes, start=2):
        if not brut or all(cellule.strip() == "" for cellule in brut):
            continue
        if len(brut) != len(COLONNES):
            erreurs.append(
                f"Ligne {numero} : nombre de colonnes incorrect "
                f"({len(brut)} au lieu de {len(COLONNES)})."
            )
            continue
        ligne = {
            colonne: cellule.strip()
            for colonne, cellule in zip(COLONNES, brut)
        }
        raisons: list[str] = []
        evenement_valide = _date_valide(ligne["date_evenement"])
        publication_valide = _date_valide(ligne["date_publication"])
        if not evenement_valide:
            raisons.append("date_evenement invalide (attendu AAAA-MM-JJ)")
        if not publication_valide:
            raisons.append("date_publication invalide (attendu AAAA-MM-JJ)")
        if evenement_valide and ligne["date_evenement"] > aujourd_hui:
            raisons.append("date_evenement dans le futur")
        if publication_valide and ligne["date_publication"] > aujourd_hui:
            raisons.append("date_publication dans le futur")
        if (
            evenement_valide
            and publication_valide
            and ligne["date_evenement"] > ligne["date_publication"]
        ):
            raisons.append("date_evenement après date_publication")
        if ligne["type"] not in TYPES_AUTORISES:
            raisons.append("type inconnu")
        if not ligne["source"]:
            raisons.append("source manquante")
        elif contient_formule_tableur(ligne["source"]) or contient_caracteres_controle(
            ligne["source"]
        ):
            raisons.append("source invalide")
        if not _lien_https_valide(ligne["lien"]):
            raisons.append("lien https invalide")
        if ligne["statut"] not in STATUTS_AUTORISES:
            raisons.append("statut invalide")

        if ligne["commune"] == NON_RENSEIGNE:
            commune = NON_RENSEIGNE
        else:
            commune = index_communes.get(_normaliser(ligne["commune"]), "")
            if not commune:
                raisons.append("commune inconnue")

        if raisons:
            erreurs.append(f"Ligne {numero} : " + " ; ".join(raisons) + ".")
            continue

        ligne["commune"] = commune
        cle = (
            ligne["date_evenement"],
            _normaliser(ligne["type"]),
            _normaliser(commune),
            _normaliser(ligne["source"]),
            _normaliser(ligne["lien"].rstrip("/")),
        )
        if cle in deja_vus:
            doublons.append(numero)
            erreurs.append(
                f"Ligne {numero} : doublon de la ligne {deja_vus[cle]}."
            )
            continue
        deja_vus[cle] = numero
        valides.append(ligne)

    if valides:
        donnees = pd.DataFrame(valides, columns=list(COLONNES))
    else:
        donnees = _frame_vide()
    return ResultatValidation(donnees, tuple(erreurs), tuple(doublons))


def calculer_couverture_communes(
    donnees: pd.DataFrame,
    geographie=None,
) -> CouvertureCommunes:
    """Calcule les communes OSM ayant au moins un incident réel documenté."""
    geographie = geographie or charger_geographie()
    noms_communes = {commune.nom for commune in geographie.communes}
    if donnees.empty or "commune" not in donnees.columns:
        valeurs: list[str] = []
    else:
        valeurs = [
            str(valeur)
            for valeur in donnees["commune"].dropna().tolist()
            if str(valeur).strip()
        ]
    couvertes = sorted(set(valeurs) & noms_communes)
    non_couvertes = sorted(noms_communes - set(couvertes))
    incidents_sans_commune = sum(
        1 for valeur in valeurs if valeur == NON_RENSEIGNE
    )
    return CouvertureCommunes(
        couvertes=tuple(couvertes),
        non_couvertes=tuple(non_couvertes),
        total_communes=len(noms_communes),
        incidents_sans_commune=incidents_sans_commune,
    )


def preparer_incidents_reels(
    donnees: pd.DataFrame,
    geographie=None,
) -> pd.DataFrame:
    """Ajoute les colonnes géographiques et de date nécessaires à l’application."""
    geographie = geographie or charger_geographie()
    if donnees.empty:
        resultat = donnees.copy()
        for colonne in (
            "date",
            "mois",
            "departement",
            "quartier",
            "latitude",
            "longitude",
        ):
            resultat[colonne] = pd.Series(dtype="object")
        return resultat

    communes = {commune.nom: commune for commune in geographie.communes}
    departements = {
        departement.osm_id: departement.nom
        for departement in geographie.departements
    }
    resultat = donnees.copy()
    latitudes: list[float] = []
    longitudes: list[float] = []
    departements_lignes: list[str] = []
    quartiers: list[str] = []
    for ligne in resultat.itertuples(index=False):
        commune = communes.get(str(ligne.commune))
        if commune is None:
            latitudes.append(float("nan"))
            longitudes.append(float("nan"))
            departements_lignes.append(NON_RENSEIGNE)
        else:
            point = commune.label_point
            latitudes.append(float(point.y))
            longitudes.append(float(point.x))
            departements_lignes.append(
                departements.get(commune.departement_id, NON_RENSEIGNE)
            )
        quartiers.append(NON_RENSEIGNE)

    resultat["latitude"] = latitudes
    resultat["longitude"] = longitudes
    resultat["departement"] = departements_lignes
    resultat["quartier"] = quartiers
    resultat["date"] = pd.to_datetime(
        resultat["date_evenement"], utc=True, errors="coerce"
    )
    resultat["mois"] = resultat["date_evenement"].astype(str).str.slice(0, 7)
    return resultat
