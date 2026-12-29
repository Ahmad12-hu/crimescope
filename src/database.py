"""Couche SQLite minimale pour la persistance de la veille presse.

La base stocke uniquement les métadonnées des articles (titre, lien, source,
date de publication, statut de vérification). Le corps des articles n'est
jamais copié ni stocké.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from url_security import url_https_publique

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "crimescope.db"
DEFAULT_JSON_PATH = (
    Path(__file__).resolve().parent.parent / "data" / "veille_presse.json"
)
NON_RENSEIGNE = "Non renseigné"
COLONNES_LIEUX = ("commune_detectee", "quartier_detectee")


def _connect(db_path: Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    """Ouvre une connexion SQLite et crée le dossier parent si nécessaire."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=10.0)
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db(db_path: Path = DEFAULT_DB_PATH) -> None:
    """Crée la table presse_veille et ajoute les colonnes manquantes."""
    with _connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS presse_veille (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                titre TEXT NOT NULL,
                lien TEXT NOT NULL UNIQUE,
                source TEXT NOT NULL,
                date_publication TEXT,
                date_collecte TEXT NOT NULL,
                statut_verification TEXT NOT NULL DEFAULT 'non_verifie',
                commune_detectee TEXT NOT NULL DEFAULT 'Non renseigné',
                quartier_detectee TEXT NOT NULL DEFAULT 'Non renseigné'
            )
            """
        )
        colonnes = {
            ligne[1]
            for ligne in conn.execute("PRAGMA table_info(presse_veille)").fetchall()
        }
        for colonne in COLONNES_LIEUX:
            if colonne not in colonnes:
                conn.execute(
                    f"ALTER TABLE presse_veille ADD COLUMN {colonne} "
                    f"TEXT NOT NULL DEFAULT '{NON_RENSEIGNE}'"
                )
        conn.commit()


def enregistrer_veille(
    articles: list[dict[str, Any]],
    db_path: Path = DEFAULT_DB_PATH,
) -> int:
    """Enregistre les articles de presse sans écraser les existants.

    Un article déjà présent (même lien) conserve son statut et sa date de
    collecte d'origine. Retourne le nombre de nouveaux articles insérés.
    """
    if not articles:
        return 0

    init_db(db_path)
    date_collecte = datetime.now(timezone.utc).isoformat()

    inserted = 0
    with _connect(db_path) as conn:
        for article in articles:
            lien = str(article.get("url", "") or "").strip()
            if not url_https_publique(lien):
                continue
            sources = article.get("sources", [])
            source_noms = ", ".join(
                s.get("name", "") for s in sources if s.get("name")
            )
            cursor = conn.execute(
                """
                INSERT INTO presse_veille
                    (titre, lien, source, date_publication, date_collecte,
                     statut_verification, commune_detectee, quartier_detectee)
                VALUES (?, ?, ?, ?, ?, 'non_verifie', ?, ?)
                ON CONFLICT(lien) DO NOTHING
                """,
                (
                    article.get("title", ""),
                    lien,
                    source_noms,
                    article.get("published_at", ""),
                    date_collecte,
                    article.get("commune_detectee") or NON_RENSEIGNE,
                    article.get("quartier_detectee") or NON_RENSEIGNE,
                ),
            )
            inserted += cursor.rowcount or 0
        conn.commit()
    return inserted


def charger_veille_archivee(
    limit: int = 30,
    db_path: Path = DEFAULT_DB_PATH,
) -> tuple[list[dict[str, Any]], str | None]:
    """Charge les derniers titres archivés en base SQLite (métadonnées seules)."""
    if limit <= 0 or not db_path.exists():
        return [], None

    try:
        with _connect(db_path) as conn:
            existe = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='presse_veille'"
            ).fetchone()
            if not existe:
                return [], None
            lignes = conn.execute(
                """
                SELECT titre, lien, source, date_publication, date_collecte,
                       commune_detectee, quartier_detectee
                FROM presse_veille
                ORDER BY COALESCE(NULLIF(date_publication, ''), date_collecte) DESC,
                         id DESC
                LIMIT ?
                """,
                (int(limit),),
            ).fetchall()
    except sqlite3.Error:
        return [], None

    if not lignes:
        return [], None

    articles: list[dict[str, Any]] = []
    derniere_collecte: str | None = None
    for (
        titre,
        lien,
        source,
        date_publication,
        date_collecte,
        commune_detectee,
        quartier_detectee,
    ) in lignes:
        if not url_https_publique(str(lien or "")):
            continue
        if derniere_collecte is None or (
            date_collecte and date_collecte > derniere_collecte
        ):
            derniere_collecte = date_collecte
        noms_sources = [
            nom.strip() for nom in str(source or "").split(",") if nom.strip()
        ] or ["Presse"]
        articles.append(
            {
                "title": titre,
                "url": lien,
                "published_at": date_publication or "",
                "sources": [{"name": nom, "url": lien} for nom in noms_sources],
                "commune_detectee": commune_detectee or NON_RENSEIGNE,
                "quartier_detectee": quartier_detectee or NON_RENSEIGNE,
            }
        )
    return articles, derniere_collecte


def exporter_veille_json(
    limit: int = 60,
    db_path: Path = DEFAULT_DB_PATH,
    json_path: Path = DEFAULT_JSON_PATH,
) -> int:
    """Exporte les derniers titres archivés en instantané JSON versionnable.

    Seules les métadonnées publiques sont écrites : titre, lien, source, dates
    et lieux détectés. Le corps des articles n'est jamais exporté.
    """
    articles, derniere_collecte = charger_veille_archivee(
        limit=limit, db_path=db_path
    )
    if not articles:
        return 0

    donnees = {
        "schema_version": 1,
        "genere_le": datetime.now(timezone.utc).isoformat(),
        "derniere_collecte": derniere_collecte,
        "avertissement": (
            "Titres de presse non vérifiés, collectés automatiquement par "
            "mots-clés ; les lieux détectés sont indicatifs."
        ),
        "articles": [
            {
                "title": article["title"],
                "url": article["url"],
                "published_at": article["published_at"],
                "sources": [
                    {"name": source["name"]} for source in article["sources"]
                ],
                "commune_detectee": article["commune_detectee"],
                "quartier_detectee": article["quartier_detectee"],
            }
            for article in articles
        ],
    }
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(
        json.dumps(donnees, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return len(donnees["articles"])


def charger_veille_json(
    json_path: Path = DEFAULT_JSON_PATH,
    limit: int = 30,
) -> tuple[list[dict[str, Any]], str | None]:
    """Charge un instantané JSON de veille presse, sans faire confiance au fichier."""
    if limit <= 0:
        return [], None
    try:
        contenu = json.loads(json_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return [], None
    if not isinstance(contenu, dict):
        return [], None
    bruts = contenu.get("articles")
    if not isinstance(bruts, list):
        return [], None

    articles: list[dict[str, Any]] = []
    for brut in bruts:
        if len(articles) >= limit:
            break
        if not isinstance(brut, dict):
            continue
        lien = str(brut.get("url", "") or "").strip()
        titre = str(brut.get("title", "") or "").strip()
        if not titre or not url_https_publique(lien):
            continue
        sources_brutes = brut.get("sources", [])
        noms_sources: list[str] = []
        if isinstance(sources_brutes, list):
            for source in sources_brutes:
                if isinstance(source, dict):
                    nom = str(source.get("name", "") or "").strip()
                    if nom:
                        noms_sources.append(nom)
        if not noms_sources:
            noms_sources = ["Presse"]
        articles.append(
            {
                "title": titre,
                "url": lien,
                "published_at": str(brut.get("published_at", "") or ""),
                "sources": [
                    {"name": nom, "url": lien} for nom in noms_sources
                ],
                "commune_detectee": str(
                    brut.get("commune_detectee") or NON_RENSEIGNE
                ),
                "quartier_detectee": str(
                    brut.get("quartier_detectee") or NON_RENSEIGNE
                ),
            }
        )
    if not articles:
        return [], None
    derniere_collecte = contenu.get("derniere_collecte")
    return articles, (
        str(derniere_collecte)
        if isinstance(derniere_collecte, str) and derniere_collecte
        else None
    )
