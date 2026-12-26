from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from database import enregistrer_veille  # noqa: E402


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