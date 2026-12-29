"""Prépare un extrait local compact des données mondiales UCDP (GED).

Le fichier source complet (plusieurs centaines de milliers d'événements) est
téléchargé depuis le site public d'Uppsala University, puis résumé en deux
fichiers légers utilisés par ScopIA :

- ``data/ucdp_pays.csv`` : agrégats par pays, année et type de violence ;
- ``data/ucdp_evenements_recents.csv`` : événements géolocalisés de l'année
  la plus récente, avec date, pays, région, type de violence et décès.

Aucune donnée personnelle n'est extraite : seules des métadonnées agrégées ou
des événements publics géolocalisés sont conservés.

Utilisation :
    python src/ingest_ucdp.py
    python src/ingest_ucdp.py --zip /chemin/ged261-csv.zip
    python src/ingest_ucdp.py --csv /chemin/GEDEvent_v26_1.csv --annee-recente 2025
"""
from __future__ import annotations

import argparse
import csv
import io
import re
import sys
import zipfile
from collections import defaultdict
from pathlib import Path
from urllib.request import Request, urlopen

RACINE = Path(__file__).resolve().parent.parent
DOSSIER_DATA = RACINE / "data"
URL_UCDP_ZIP = "https://ucdp.uu.se/downloads/ged/ged261-csv.zip"
NOM_FICHIER_PAYS = "ucdp_pays.csv"
NOM_FICHIER_EVENEMENTS = "ucdp_evenements_recents.csv"
ANNEE_RECENTE_DEFAUT = 2025
TYPES_VIOLENCE = {
    "1": "conflit arme etatique",
    "2": "violence non etatique",
    "3": "violence unilaterale",
}
COLONNES_PAYS = (
    "pays",
    "region",
    "annee",
    "type_violence",
    "evenements",
    "morts",
    "morts_civiles",
)
COLONNES_EVENEMENTS = (
    "date_debut",
    "date_fin",
    "pays",
    "region",
    "type_violence",
    "morts",
    "morts_civiles",
    "latitude",
    "longitude",
)


def _entier(valeur: object) -> int:
    try:
        return int(float(str(valeur or "0").strip() or "0"))
    except (TypeError, ValueError):
        return 0


def _coordonnee(valeur: object) -> str:
    try:
        nombre = float(str(valeur or "").strip())
    except (TypeError, ValueError):
        return ""
    if nombre != nombre or abs(nombre) > 180:
        return ""
    return f"{nombre:.4f}"


def _type_violence(valeur: object) -> str:
    code = str(valeur or "").strip()
    return TYPES_VIOLENCE.get(code, code or "non renseigne")


def _date_courte(valeur: object) -> str:
    texte = str(valeur or "").strip()
    return texte[:10] if re.match(r"^\d{4}-\d{2}-\d{2}", texte) else ""


def _ouvrir_texte(chemin_zip: Path | None, chemin_csv: Path | None):
    if chemin_csv is not None:
        return open(chemin_csv, newline="", encoding="utf-8")  # noqa: SIM115
    if chemin_zip is None:
        requete = Request(
            URL_UCDP_ZIP,
            headers={"User-Agent": "CrimeScope/1.0 (import public UCDP)"},
        )
        with urlopen(requete, timeout=120) as reponse:
            contenu = reponse.read()
        chemin_zip = io.BytesIO(contenu)
    archive = zipfile.ZipFile(chemin_zip)
    noms_csv = [nom for nom in archive.namelist() if nom.lower().endswith(".csv")]
    if not noms_csv:
        raise ValueError("Aucun fichier CSV trouvé dans l'archive UCDP.")
    flux = archive.open(noms_csv[0])
    return io.TextIOWrapper(flux, encoding="utf-8-sig", newline="")


def generer_extrait(
    *,
    chemin_csv: Path | None = None,
    chemin_zip: Path | None = None,
    dossier_sortie: Path = DOSSIER_DATA,
    annee_recente: int = ANNEE_RECENTE_DEFAUT,
) -> tuple[Path, Path]:
    """Lit le CSV UCDP source et écrit les deux extraits locaux."""
    dossier_sortie.mkdir(parents=True, exist_ok=True)
    agregats: dict[tuple[str, int, str], list[int]] = defaultdict(
        lambda: [0, 0, 0]
    )
    regions: dict[str, str] = {}
    evenements_recents: list[dict[str, object]] = []

    with _ouvrir_texte(chemin_zip, chemin_csv) as flux:
        lecteur = csv.DictReader(flux)
        for ligne in lecteur:
            pays = (ligne.get("country") or "").strip()
            if not pays:
                continue
            regions.setdefault(pays, (ligne.get("region") or "").strip())
            annee = _entier(ligne.get("year"))
            type_violence = _type_violence(ligne.get("type_of_violence"))
            morts = _entier(ligne.get("best"))
            morts_civiles = _entier(ligne.get("deaths_civilians"))
            cle = (pays, annee, type_violence)
            agregats[cle][0] += 1
            agregats[cle][1] += morts
            agregats[cle][2] += morts_civiles

            if annee < annee_recente:
                continue
            date_debut = _date_courte(ligne.get("date_start"))
            if not date_debut:
                continue
            evenements_recents.append(
                {
                    "date_debut": date_debut,
                    "date_fin": _date_courte(ligne.get("date_end"))
                    or date_debut,
                    "pays": pays,
                    "region": (ligne.get("adm_1") or "").strip(),
                    "type_violence": type_violence,
                    "morts": morts,
                    "morts_civiles": morts_civiles,
                    "latitude": _coordonnee(ligne.get("latitude")),
                    "longitude": _coordonnee(ligne.get("longitude")),
                }
            )

    chemin_pays = dossier_sortie / NOM_FICHIER_PAYS
    with chemin_pays.open("w", newline="", encoding="utf-8") as sortie:
        ecrivain = csv.DictWriter(sortie, fieldnames=COLONNES_PAYS)
        ecrivain.writeheader()
        for (pays, annee, type_violence), (evenements, morts, civiles) in sorted(
            agregats.items()
        ):
            ecrivain.writerow(
                {
                    "pays": pays,
                    "region": regions.get(pays, ""),
                    "annee": annee,
                    "type_violence": type_violence,
                    "evenements": evenements,
                    "morts": morts,
                    "morts_civiles": civiles,
                }
            )

    chemin_evenements = dossier_sortie / NOM_FICHIER_EVENEMENTS
    evenements_recents.sort(
        key=lambda evenement: (
            str(evenement["date_debut"]),
            str(evenement["pays"]),
            str(evenement["region"]),
        ),
        reverse=True,
    )
    with chemin_evenements.open("w", newline="", encoding="utf-8") as sortie:
        ecrivain = csv.DictWriter(sortie, fieldnames=COLONNES_EVENEMENTS)
        ecrivain.writeheader()
        ecrivain.writerows(evenements_recents)

    return chemin_pays, chemin_evenements


def main(argv: list[str] | None = None) -> int:
    analyseur = argparse.ArgumentParser(
        description="Prépare l'extrait local des données UCDP GED pour ScopIA."
    )
    analyseur.add_argument("--zip", type=Path, default=None, help="archive ZIP UCDP")
    analyseur.add_argument("--csv", type=Path, default=None, help="CSV UCDP extrait")
    analyseur.add_argument(
        "--sortie",
        type=Path,
        default=DOSSIER_DATA,
        help="dossier de sortie des extraits",
    )
    analyseur.add_argument(
        "--annee-recente",
        type=int,
        default=ANNEE_RECENTE_DEFAUT,
        help="première année conservée dans les événements géolocalisés",
    )
    arguments = analyseur.parse_args(argv)
    chemin_pays, chemin_evenements = generer_extrait(
        chemin_csv=arguments.csv,
        chemin_zip=arguments.zip,
        dossier_sortie=arguments.sortie,
        annee_recente=arguments.annee_recente,
    )
    print(f"Agrégats écrits : {chemin_pays}")
    print(f"Événements récents écrits : {chemin_evenements}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
