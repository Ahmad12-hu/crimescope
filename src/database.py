"""Couche SQLite minimale pour la persistance de la veille presse.

La base stocke uniquement les métadonnées des articles (titre, lien, source,
date de publication, statut de vérification). Le corps des articles n'est
jamais copié ni stocké.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "crimescope.db"


def _connect(db_path: Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    """Ouvre une connexion SQLite et crée le dossier parent si nécessaire."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db(db_path: Path = DEFAULT_DB_PATH) -> None:
    """Crée la table presse_veille si elle n'existe pas déjà."""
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
                statut_verification TEXT NOT NULL DEFAULT 'non_verifie'
            )
            """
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
            sources = article.get("sources", [])
            source_noms = ", ".join(
                s.get("name", "") for s in sources if s.get("name")
            )
            cursor = conn.execute(
                """
                INSERT INTO presse_veille
                    (titre, lien, source, date_publication, date_collecte, statut_verification)
                VALUES (?, ?, ?, ?, ?, 'non_verifie')
                ON CONFLICT(lien) DO NOTHING
                """,
                (
                    article.get("title", ""),
                    article.get("url", ""),
                    source_noms,
                    article.get("published_at", ""),
                    date_collecte,
                ),
            )
            inserted += cursor.rowcount or 0
        conn.commit()
    return inserted