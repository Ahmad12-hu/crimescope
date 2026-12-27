from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from database import enregistrer_veille, init_db  # noqa: E402


def test_enregistrement_veille_insere_un_article(tmp_path):
    db_path = tmp_path / "veille.db"
    articles = [
        {
            "title": "Cambriolage à Dakar",
            "url": "https://example.test/article1",
            "published_at": "2026-01-02T10:00:00+00:00",
            "sources": [{"name": "APS", "url": "https://example.test/article1"}],
        }
    ]
    n = enregistrer_veille(articles, db_path=db_path)
    assert n == 1

    with sqlite3.connect(str(db_path)) as conn:
        row = conn.execute(
            "SELECT statut_verification FROM presse_veille WHERE lien = ?",
            ("https://example.test/article1",),
        ).fetchone()
    assert row is not None
    assert row[0] == "non_verifie"


def test_veille_reenregistrement_ne_ecrase_pas(tmp_path):
    db_path = tmp_path / "veille.db"
    articles = [
        {
            "title": "Cambriolage à Dakar",
            "url": "https://example.test/article1",
            "published_at": "2026-01-02T10:00:00+00:00",
            "sources": [{"name": "APS", "url": "https://example.test/article1"}],
        }
    ]
    enregistrer_veille(articles, db_path=db_path)
    n = enregistrer_veille(articles, db_path=db_path)
    assert n == 0

    with sqlite3.connect(str(db_path)) as conn:
        count = conn.execute(
            "SELECT COUNT(*) FROM presse_veille WHERE lien = ?",
            ("https://example.test/article1",),
        ).fetchone()[0]
    assert count == 1


def test_veille_liste_vide_retourne_zero(tmp_path):
    db_path = tmp_path / "veille.db"
    assert enregistrer_veille([], db_path=db_path) == 0


def test_statut_verifie_conserve_apres_reenregistrement(tmp_path):
    db_path = tmp_path / "veille.db"
    articles = [
        {
            "title": "Cambriolage à Dakar",
            "url": "https://example.test/article1",
            "published_at": "2026-01-02T10:00:00+00:00",
            "sources": [{"name": "APS", "url": "https://example.test/article1"}],
        }
    ]
    enregistrer_veille(articles, db_path=db_path)

    # Un opérateur passe le statut en 'verifie' directement en base.
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            "UPDATE presse_veille SET statut_verification = 'verifie' WHERE lien = ?",
            ("https://example.test/article1",),
        )
        conn.commit()

    # Réenregistrement : aucun nouvel insert, et le statut est conservé.
    n = enregistrer_veille(articles, db_path=db_path)
    assert n == 0

    with sqlite3.connect(str(db_path)) as conn:
        row = conn.execute(
            "SELECT statut_verification FROM presse_veille WHERE lien = ?",
            ("https://example.test/article1",),
        ).fetchone()
    assert row is not None
    assert row[0] == "verifie"


def test_base_indisponible_leve_exception(tmp_path):
    # Le parent du fichier de base est un fichier, pas un dossier :
    # la création de la base doit échouer.
    faux_dossier = tmp_path / "fichier.txt"
    faux_dossier.write_text("je suis un fichier, pas un dossier")
    db_path = faux_dossier / "veille.db"

    articles = [
        {
            "title": "Cambriolage à Dakar",
            "url": "https://example.test/article1",
            "published_at": "2026-01-02T10:00:00+00:00",
            "sources": [{"name": "APS", "url": "https://example.test/article1"}],
        }
    ]
    with pytest.raises(OSError):
        enregistrer_veille(articles, db_path=db_path)


def test_migration_ajoute_les_colonnes_sans_effacer_les_articles(tmp_path):
    db_path = tmp_path / "ancienne_veille.db"
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            """
            CREATE TABLE presse_veille (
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
        conn.execute(
            """
            INSERT INTO presse_veille
                (titre, lien, source, date_publication, date_collecte, statut_verification)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                "Ancien article inventé",
                "https://example.test/ancien",
                "APS",
                "2026-01-01T10:00:00+00:00",
                "2026-01-01T10:01:00+00:00",
                "non_verifie",
            ),
        )
        conn.commit()

    init_db(db_path)

    with sqlite3.connect(str(db_path)) as conn:
        colonnes = {
            ligne[1]
            for ligne in conn.execute("PRAGMA table_info(presse_veille)").fetchall()
        }
        assert {"commune_detectee", "quartier_detectee"} <= colonnes
        ligne = conn.execute(
            """
            SELECT titre, statut_verification, commune_detectee, quartier_detectee
            FROM presse_veille
            WHERE lien = ?
            """,
            ("https://example.test/ancien",),
        ).fetchone()
    assert ligne == (
        "Ancien article inventé",
        "non_verifie",
        "Non renseigné",
        "Non renseigné",
    )


def test_enregistrement_stocke_les_lieux_sans_texte_d_article(tmp_path):
    db_path = tmp_path / "veille.db"
    articles = [
        {
            "title": "Cambriolage inventé",
            "url": "https://example.test/lieux",
            "published_at": "2026-01-02T10:00:00+00:00",
            "sources": [{"name": "APS", "url": "https://example.test/lieux"}],
            "commune_detectee": "Commune de Yoff",
            "quartier_detectee": "Yoff Mbenguéne",
            "description": "Texte inventé qui ne doit pas être stocké.",
        }
    ]

    assert enregistrer_veille(articles, db_path=db_path) == 1

    with sqlite3.connect(str(db_path)) as conn:
        colonnes = {
            ligne[1]
            for ligne in conn.execute("PRAGMA table_info(presse_veille)").fetchall()
        }
        assert "description" not in colonnes
        ligne = conn.execute(
            """
            SELECT commune_detectee, quartier_detectee
            FROM presse_veille
            WHERE lien = ?
            """,
            ("https://example.test/lieux",),
        ).fetchone()
    assert ligne == ("Commune de Yoff", "Yoff Mbenguéne")


def test_reenregistrement_ne_modifie_pas_les_lieux_deja_stockes(tmp_path):
    db_path = tmp_path / "veille.db"
    premier = {
        "title": "Cambriolage inventé",
        "url": "https://example.test/lieux",
        "published_at": "2026-01-02T10:00:00+00:00",
        "sources": [{"name": "APS", "url": "https://example.test/lieux"}],
        "commune_detectee": "Commune de Yoff",
        "quartier_detectee": "Yoff Mbenguéne",
    }
    second = {
        **premier,
        "commune_detectee": "Commune de Ouakam",
        "quartier_detectee": "Non renseigné",
    }

    assert enregistrer_veille([premier], db_path=db_path) == 1
    assert enregistrer_veille([second], db_path=db_path) == 0

    with sqlite3.connect(str(db_path)) as conn:
        ligne = conn.execute(
            "SELECT commune_detectee, quartier_detectee FROM presse_veille WHERE lien = ?",
            ("https://example.test/lieux",),
        ).fetchone()
    assert ligne == ("Commune de Yoff", "Yoff Mbenguéne")