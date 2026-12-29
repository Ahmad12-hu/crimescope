from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from database import (  # noqa: E402
    charger_veille_archivee,
    charger_veille_json,
    enregistrer_veille,
    exporter_veille_json,
    init_db,
)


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


def test_charger_veille_archivee_renvoie_les_titres_sans_dupliquer(tmp_path):
    db_path = tmp_path / "veille_archive.db"
    assert charger_veille_archivee(db_path=db_path) == ([], None)

    articles = [
        {
            "title": "Incident ancien",
            "url": "https://example.test/ancien",
            "published_at": "2026-01-01T10:00:00+00:00",
            "sources": [{"name": "APS", "url": "https://example.test/ancien"}],
            "commune_detectee": "Commune de Yoff",
            "quartier_detectee": "Non renseigné",
        },
        {
            "title": "Incident récent",
            "url": "https://example.test/recent",
            "published_at": "2026-01-03T10:00:00+00:00",
            "sources": [
                {"name": "APS", "url": "https://example.test/recent"},
                {"name": "Le Soleil", "url": "https://example.test/recent"},
            ],
            "commune_detectee": "Commune de Dakar-Plateau",
            "quartier_detectee": "Plateau",
        },
    ]
    assert enregistrer_veille(articles, db_path=db_path) == 2

    archives, derniere_collecte = charger_veille_archivee(limit=10, db_path=db_path)
    assert derniere_collecte is not None
    assert [item["title"] for item in archives] == [
        "Incident récent",
        "Incident ancien",
    ]
    assert [s["name"] for s in archives[0]["sources"]] == ["APS", "Le Soleil"]
    assert archives[0]["commune_detectee"] == "Commune de Dakar-Plateau"


def test_executer_veille_arriere_plan_enregistre_en_base(tmp_path, monkeypatch):
    import news_monitor

    db_path = tmp_path / "veille_worker.db"
    monkeypatch.setattr(
        news_monitor,
        "collecter_veille",
        lambda: (
            [
                {
                    "title": "Incident collecté en fond",
                    "url": "https://example.test/fond",
                    "published_at": "2026-01-05T10:00:00+00:00",
                    "sources": [{"name": "SeneNews", "url": "https://example.test/fond"}],
                    "commune_detectee": "Non renseigné",
                    "quartier_detectee": "Non renseigné",
                }
            ],
            {"PressAfrik": "Timeout"},
        ),
    )

    total, inseres, erreurs = news_monitor.executer_veille_arriere_plan(
        db_path=db_path
    )
    assert total == 1
    assert inseres == 1
    assert erreurs == {"PressAfrik": "Timeout"}

    archives, _ = charger_veille_archivee(db_path=db_path)
    assert len(archives) == 1
    assert archives[0]["title"] == "Incident collecté en fond"


def test_export_et_rechargement_json_sans_texte_article(tmp_path):
    db_path = tmp_path / "veille.db"
    json_path = tmp_path / "veille_presse.json"
    articles = [
        {
            "title": "Incident collecté",
            "url": "https://example.test/collecte",
            "published_at": "2026-01-05T10:00:00+00:00",
            "sources": [{"name": "SeneNews", "url": "https://example.test/collecte"}],
            "commune_detectee": "Commune de Yoff",
            "quartier_detectee": "Yoff Mbenguéne",
            "description": "Texte complet à ne jamais exporter.",
        }
    ]
    assert enregistrer_veille(articles, db_path=db_path) == 1

    assert exporter_veille_json(
        limit=10, db_path=db_path, json_path=json_path
    ) == 1
    donnees = json.loads(json_path.read_text(encoding="utf-8"))
    assert donnees["schema_version"] == 1
    assert "non vérifiés" in donnees["avertissement"]
    assert set(donnees["articles"][0]) == {
        "title",
        "url",
        "published_at",
        "sources",
        "commune_detectee",
        "quartier_detectee",
    }
    assert "Texte complet" not in json_path.read_text(encoding="utf-8")

    archives, derniere_collecte = charger_veille_json(
        json_path=json_path, limit=10
    )
    assert derniere_collecte is not None
    assert [item["title"] for item in archives] == ["Incident collecté"]
    assert archives[0]["sources"] == [
        {"name": "SeneNews", "url": "https://example.test/collecte"}
    ]
    assert archives[0]["commune_detectee"] == "Commune de Yoff"


def test_charger_veille_json_refuse_liens_invalides_et_fichier_corrompu(tmp_path):
    json_path = tmp_path / "veille_presse.json"
    assert charger_veille_json(json_path=json_path) == ([], None)

    json_path.write_text(
        json.dumps(
            {
                "derniere_collecte": "2026-01-05T10:00:00+00:00",
                "articles": [
                    {
                        "title": "Lien interdit",
                        "url": "http://example.test/interdit",
                        "sources": [{"name": "APS"}],
                    },
                    {
                        "title": "Lien public",
                        "url": "https://example.test/public",
                        "sources": [{"name": "APS"}],
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    archives, _ = charger_veille_json(json_path=json_path)
    assert [item["title"] for item in archives] == ["Lien public"]

    json_path.write_text("{invalide", encoding="utf-8")
    assert charger_veille_json(json_path=json_path) == ([], None)
