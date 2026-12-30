"""Génération d'un rapport PDF à partir des données filtrées du tableau de bord."""
from __future__ import annotations

from datetime import datetime, timezone
from html import escape
from io import BytesIO
from typing import Sequence

import pandas as pd

from url_security import url_https_publique
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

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
UNITES_UNODC_FR = {"Counts": "Nombre de cas"}


def _comptes(series: pd.Series) -> list[tuple[str, int]]:
    comptes = series.astype(str).value_counts()
    return sorted(
        ((libelle, int(nombre)) for libelle, nombre in comptes.items()),
        key=lambda item: (-item[1], item[0]),
    )


def _tableau(
    titre_colonne: str,
    elements: list[tuple[str, str]],
    largeur: float,
) -> Table:
    donnees = [[titre_colonne, "Valeur"]]
    donnees.extend(
        [[escape(str(libelle)), escape(str(valeur))] for libelle, valeur in elements]
        or [["—", "Aucune donnée"]]
    )
    tableau = Table(
        donnees,
        colWidths=[largeur * 0.68, largeur * 0.32],
        repeatRows=1,
        hAlign="LEFT",
    )
    tableau.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e3a5f")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("LEADING", (0, 0), (-1, -1), 11),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#cbd5e1")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [
                    colors.white,
                    colors.HexColor("#f1f5f9"),
                ]),
                ("ALIGN", (1, 1), (1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    return tableau


def generer_rapport_pdf(
    donnees: pd.DataFrame,
    prevision: list[tuple[str, float]],
    filtres: dict[str, Sequence[str]],
    donnees_unodc: pd.DataFrame | None = None,
    *,
    mode: str = "demo",
    donnees_ansd: pd.DataFrame | None = None,
) -> bytes:
    """Construit en mémoire un rapport PDF des résultats filtrés."""
    est_reel = mode == "reel"
    tampon = BytesIO()
    document = SimpleDocTemplate(
        tampon,
        pagesize=A4,
        rightMargin=18 * mm,
        leftMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
        title=(
            "CrimeScope Dakar — rapport d’incidents réels"
            if est_reel
            else "CrimeScope Dakar — rapport de démonstration"
        ),
        author="CrimeScope Dakar",
    )
    styles = getSampleStyleSheet()
    styles.add(
        ParagraphStyle(
            name="CrimeScopeTitle",
            parent=styles["Title"],
            fontName="Helvetica-Bold",
            fontSize=20,
            leading=24,
            textColor=colors.HexColor("#1e3a5f"),
            alignment=TA_CENTER,
            spaceAfter=5 * mm,
        )
    )
    styles.add(
        ParagraphStyle(
            name="CrimeScopeSection",
            parent=styles["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=12,
            leading=15,
            textColor=colors.HexColor("#1e3a5f"),
            spaceBefore=5 * mm,
            spaceAfter=2 * mm,
        )
    )
    styles.add(
        ParagraphStyle(
            name="CrimeScopeNote",
            parent=styles["BodyText"],
            fontSize=8,
            leading=11,
            textColor=colors.HexColor("#475569"),
        )
    )

    largeur = document.width
    story = [
        Paragraph("CrimeScope Dakar", styles["CrimeScopeTitle"]),
        Paragraph(
            (
                "Rapport d’incidents réels sourcés"
                if est_reel
                else "Rapport de démonstration — données entièrement fictives"
            ),
            styles["CrimeScopeNote"],
        ),
        Paragraph(
            f"Généré le {datetime.now(timezone.utc).strftime('%d/%m/%Y %H:%M UTC')}",
            styles["CrimeScopeNote"],
        ),
        Spacer(1, 4 * mm),
        Paragraph("Avertissement", styles["CrimeScopeSection"]),
        Paragraph(
            (
                "Les incidents listés proviennent de sources publiques citées et "
                "conservent leur statut : « rapporté, non confirmé » ne vaut pas "
                "confirmation officielle. Aucune prévision n’est calculée sur ces "
                "données réelles. Les statistiques UNODC (nationales) et ANSD "
                "(régionales sur les interventions des secours) sont séparées."
                if est_reel
                else
                "Les indicateurs, répartitions et projections locales reposent sur des "
                "incidents fictifs et ne reflètent aucun incident réel à Dakar. La "
                "projection est une extrapolation statistique illustrative, pas une IA "
                "entraînée ni une prévision fiable."
            ),
            styles["CrimeScopeNote"],
        ),
    ]

    filtres_actifs = [
        f"{escape(nom)} : {', '.join(escape(str(valeur)) for valeur in valeurs)}"
        for nom, valeurs in filtres.items()
        if valeurs
    ]
    story.extend(
        [
            Paragraph("Filtres appliqués", styles["CrimeScopeSection"]),
            Paragraph(
                "<br/>".join(filtres_actifs) if filtres_actifs else "Aucun filtre.",
                styles["CrimeScopeNote"],
            ),
        ]
    )

    def top(colonne: str) -> tuple[str, int]:
        if donnees.empty or colonne not in donnees:
            return "—", 0
        comptes = _comptes(donnees[colonne])
        return comptes[0] if comptes else ("—", 0)

    if est_reel:
        type_principal, nombre_type = top("type")
        commune_principale, nombre_commune = top("commune")
        statut_principal, nombre_statut = top("statut")
        story.extend(
            [
                Paragraph("Indicateurs filtrés", styles["CrimeScopeSection"]),
                _tableau(
                    "Indicateur",
                    [
                        ("Incidents réels", str(len(donnees))),
                        ("Type principal", f"{type_principal} ({nombre_type})"),
                        (
                            "Commune principale",
                            f"{commune_principale} ({nombre_commune})",
                        ),
                        (
                            "Statut principal",
                            f"{statut_principal} ({nombre_statut})",
                        ),
                    ],
                    largeur,
                ),
            ]
        )
        if 0 < len(donnees) < 10:
            story.append(
                Paragraph(
                    "Peu de données : cet échantillon est trop limité pour "
                    "interpréter des tendances.",
                    styles["CrimeScopeNote"],
                )
            )
        story.extend(
            [
                Paragraph("Répartition par type", styles["CrimeScopeSection"]),
                _tableau(
                    "Type",
                    [
                        (libelle, str(nombre))
                        for libelle, nombre in _comptes(donnees["type"])
                    ]
                    if not donnees.empty and "type" in donnees
                    else [],
                    largeur,
                ),
                Paragraph("Répartition par commune", styles["CrimeScopeSection"]),
                _tableau(
                    "Commune",
                    [
                        (libelle, str(nombre))
                        for libelle, nombre in _comptes(donnees["commune"])
                    ]
                    if not donnees.empty and "commune" in donnees
                    else [],
                    largeur,
                ),
                Paragraph("Répartition par statut", styles["CrimeScopeSection"]),
                _tableau(
                    "Statut",
                    [
                        (libelle, str(nombre))
                        for libelle, nombre in _comptes(donnees["statut"])
                    ]
                    if not donnees.empty and "statut" in donnees
                    else [],
                    largeur,
                ),
                Paragraph("Répartition par source", styles["CrimeScopeSection"]),
                _tableau(
                    "Source",
                    [
                        (libelle, str(nombre))
                        for libelle, nombre in _comptes(donnees["source"])
                    ]
                    if not donnees.empty and "source" in donnees
                    else [],
                    largeur,
                ),
                Paragraph("Incidents sourcés", styles["CrimeScopeSection"]),
            ]
        )
        if donnees.empty:
            story.append(
                Paragraph(
                    "Aucun incident réel ne correspond aux filtres.",
                    styles["CrimeScopeNote"],
                )
            )
        else:
            for ligne in donnees.itertuples(index=False):
                date_evenement = escape(str(getattr(ligne, "date_evenement", "")))
                type_incident = escape(str(getattr(ligne, "type", "")))
                commune = escape(str(getattr(ligne, "commune", "")))
                statut = escape(str(getattr(ligne, "statut", "")))
                source = escape(str(getattr(ligne, "source", "")))
                lien = str(getattr(ligne, "lien", ""))
                texte = (
                    f"{date_evenement} — {type_incident} — {commune} — "
                    f"{statut} — Source : {source}"
                )
                if url_https_publique(lien):
                    lien_secouru = escape(lien)
                    texte += (
                        f'<br/><link href="{lien_secouru}" color="#2563eb">'
                        f"{lien_secouru}</link>"
                    )
                story.append(Paragraph(texte, styles["CrimeScopeNote"]))
                story.append(Spacer(1, 1.5 * mm))
    else:
        type_principal, nombre_type = top("type")
        colonne_zone = "commune" if "commune" in donnees else "quartier"
        zone_principale, nombre_zone = top(colonne_zone)
        if "heure" in donnees:
            heures = donnees["heure"].astype(str)
        elif not donnees.empty:
            heures = (
                pd.to_datetime(donnees["date"], utc=True)
                .dt.tz_convert("Africa/Dakar")
                .dt.strftime("%H h")
            )
        else:
            heures = pd.Series(dtype="object")
        comptes_heures = _comptes(heures)
        heure_pointe, nombre_heure = (
            comptes_heures[0] if comptes_heures else ("—", 0)
        )

        story.extend(
            [
                Paragraph("Indicateurs filtrés", styles["CrimeScopeSection"]),
                _tableau(
                    "Indicateur",
                    [
                        ("Incidents", str(len(donnees))),
                        ("Type principal", f"{type_principal} ({nombre_type})"),
                        ("Zone principale", f"{zone_principale} ({nombre_zone})"),
                        ("Pic horaire", f"{heure_pointe} ({nombre_heure})"),
                    ],
                    largeur,
                ),
                Paragraph("Répartition par type", styles["CrimeScopeSection"]),
                _tableau(
                    "Type",
                    [
                        (libelle, str(nombre))
                        for libelle, nombre in _comptes(donnees["type"])
                    ]
                    if not donnees.empty and "type" in donnees
                    else [],
                    largeur,
                ),
                Paragraph(
                    "Répartition par commune"
                    if "commune" in donnees
                    else "Répartition par quartier",
                    styles["CrimeScopeSection"],
                ),
                _tableau(
                    "Commune" if "commune" in donnees else "Quartier",
                    [
                        (libelle, str(nombre))
                        for libelle, nombre in _comptes(donnees[colonne_zone])
                    ]
                    if not donnees.empty and colonne_zone in donnees
                    else [],
                    largeur,
                ),
            ]
        )
        if "commune" in donnees:
            story.extend(
                [
                    Paragraph("Répartition par quartier", styles["CrimeScopeSection"]),
                    _tableau(
                        "Quartier",
                        [
                            (libelle, str(nombre))
                            for libelle, nombre in _comptes(donnees["quartier"])
                        ]
                        if not donnees.empty and "quartier" in donnees
                        else [],
                        largeur,
                    ),
                ]
            )

        comptage_heures = dict(_comptes(heures))
        story.extend(
            [
                Paragraph("Répartition par heure locale", styles["CrimeScopeSection"]),
                _tableau(
                    "Heure",
                    [
                        (f"{heure:02d} h", str(comptage_heures.get(f"{heure:02d} h", 0)))
                        for heure in range(24)
                    ],
                    largeur,
                ),
                Paragraph(
                    "Projection illustrative sur 24 heures",
                    styles["CrimeScopeSection"],
                ),
                _tableau(
                    "Créneau",
                    [
                        (libelle, f"{valeur:.3f} incident(s) / jour")
                        for libelle, valeur in prevision
                    ],
                    largeur,
                ),
            ]
        )
    if donnees_unodc is not None and not donnees_unodc.empty:
        story.extend(
            [
                Paragraph(
                    "Statistiques nationales officielles — Sénégal (UNODC)",
                    styles["CrimeScopeSection"],
                ),
                Paragraph(
                    "Ces données réelles sont agrégées au niveau national et ne "
                    "décrivent pas Dakar. Certaines catégories se recoupent. Source : "
                    '<link href="https://data.unodc.org/datareport/violent-offences" '
                    'color="#2563eb">UNODC, enquête sur les tendances de la criminalité (CTS)</link>.',
                    styles["CrimeScopeNote"],
                ),
                Spacer(1, 2 * mm),
                _tableau(
                    "Catégorie (année)",
                    [
                        (
                            f"{CATEGORIES_UNODC_FR.get(ligne.category, ligne.category)}"
                            f" ({ligne.year})",
                            f"{int(ligne.value)} "
                            f"{UNITES_UNODC_FR.get(ligne.unitofmeasurement, ligne.unitofmeasurement)}",
                        )
                        for ligne in donnees_unodc.itertuples(index=False)
                    ],
                    largeur,
                ),
            ]
        )
    if donnees_ansd is not None and not donnees_ansd.empty:
        valeurs_par_categorie: dict[tuple[int, str], dict[int, int]] = {}
        for ligne in donnees_ansd.itertuples(index=False):
            cle = (int(ligne.niveau), str(ligne.categorie))
            valeurs_par_categorie.setdefault(cle, {})[int(ligne.annee)] = int(
                ligne.valeur
            )
        annees = sorted(
            {int(annee) for ligne in donnees_ansd.itertuples(index=False) for annee in [ligne.annee]}
        )
        story.extend(
            [
                Paragraph(
                    "Statistiques régionales officielles — Dakar (ANSD)",
                    styles["CrimeScopeSection"],
                ),
                Paragraph(
                    "Interventions des sapeurs-pompiers (BNSP) dans la région de Dakar "
                    "en 2023 et 2024, publiées par l’ANSD (SES Dakar, édition 2024, "
                    "décembre 2025, tableau IX-1). Ce ne sont pas des incidents "
                    "CrimeScope. Les niveaux total, grands postes et sous-catégories "
                    "se recoupent : ne pas les additionner entre eux. Source : "
                    '<link href="https://www.ansd.sn/sites/default/files/2026-01/'
                    'SES%20DAKAR%202024_VERSION%20FINALE.pdf" color="#2563eb">'
                    "ANSD, SES Dakar édition 2024</link>.",
                    styles["CrimeScopeNote"],
                ),
                Spacer(1, 2 * mm),
                _tableau(
                    "Catégorie (niveau)",
                    [
                        (
                            f"{categorie} (niveau {niveau})",
                            " · ".join(
                                f"{annee} : {valeurs.get(annee, 0)} sorties"
                                for annee in annees
                            ),
                        )
                        for (niveau, categorie), valeurs in sorted(
                            valeurs_par_categorie.items()
                        )
                    ],
                    largeur,
                ),
            ]
        )

    def pied_de_page(canvas, doc) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#64748b"))
        canvas.drawString(
            18 * mm,
            10 * mm,
            (
                "CrimeScope Dakar — incidents réels sourcés"
                if est_reel
                else "CrimeScope Dakar — données fictives"
            ),
        )
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {doc.page}")
        canvas.restoreState()

    document.build(story, onFirstPage=pied_de_page, onLaterPages=pied_de_page)
    return tampon.getvalue()
