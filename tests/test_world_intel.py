from __future__ import annotations

import sys
from pathlib import Path
import xml.etree.ElementTree as ET

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import ingest_ucdp  # noqa: E402
import scopia  # noqa: E402
import world_intel  # noqa: E402


def _contexte_local() -> dict:
    donnees = pd.DataFrame(
        [
            {
                "date_evenement": "2026-01-02",
                "date_publication": "2026-01-03",
                "type": "vol",
                "commune": "Commune de Yoff",
                "quartier": "Non renseigné",
                "statut": "rapporté, non confirmé",
                "source": "APS",
                "lien": "https://aps.sn/article-1",
            }
        ]
    )
    return scopia.construire_contexte(donnees, mode="reel")


def _contexte_monde() -> dict:
    return {
        "pays": ["Mali"],
        "regions": [],
        "ucdp": {
            "disponible": True,
            "source": world_intel.SOURCE_UCDP,
            "lien": world_intel.LIEN_UCDP,
            "portee": "pays",
            "annee_min": 1989,
            "annee_reference": 2025,
            "total_historique": {
                "evenements": 3079,
                "morts": 19870,
                "morts_civiles": 7390,
            },
            "recent": {
                "evenements": 506,
                "morts": 2157,
                "nombre_pays": 1,
            },
            "par_type": [
                {
                    "type": "conflit armé étatique",
                    "evenements": 337,
                    "morts": 1357,
                }
            ],
            "par_pays": [
                {
                    "pays": "Mali",
                    "evenements": 506,
                    "morts": 2157,
                }
            ],
            "par_annee": [
                {"annee": 2024, "evenements": 447, "morts": 1901},
                {"annee": 2025, "evenements": 506, "morts": 2157},
            ],
            "evenements_recents": [
                {
                    "date": "2025-12-30",
                    "pays": "Mali",
                    "region": "Mopti",
                    "type": "conflit armé étatique",
                    "morts": 4,
                }
            ],
        },
        "presse": {
            "articles": [
                {
                    "titre": "Attaque au Mali : plusieurs morts",
                    "source": "RFI",
                    "date": "2026-12-29T10:00:00+00:00",
                    "url": "https://example.org/mali",
                }
            ],
            "erreurs": {"GDELT": "GDELT indisponible (limite de débit atteinte)."},
        },
    }


def test_detection_pays_regions_et_questions_mondiales():
    assert world_intel.detecter_pays("Combien d'incidents au Mali ?") == ["Mali"]
    assert world_intel.detecter_pays("Que se passe-t-il en RDC ?") == [
        "République démocratique du Congo"
    ]
    assert world_intel.detecter_pays("au Niger") == ["Niger"]
    assert world_intel.detecter_pays("au Nigéria") == ["Nigéria"]
    assert world_intel.detecter_pays("en Guinée-Bissau") == ["Guinée-Bissau"]
    assert world_intel.detecter_pays("aux États-Unis") == ["États-Unis"]
    assert world_intel.detecter_regions("violences en Afrique") == ["Afrique"]

    assert not world_intel.question_concerne_monde(
        "Combien d'incidents au Sénégal ?"
    )
    assert not world_intel.question_concerne_monde("Combien d'incidents ?")
    assert world_intel.question_concerne_monde("Combien d'incidents au Mali ?")
    assert world_intel.question_concerne_monde("violences en Afrique")
    assert world_intel.question_concerne_monde("les crimes dans le monde entier")


def test_analyse_flux_international_et_securite_xml():
    xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><item>
      <title>Attaque meurtrière au Mali</title>
      <link>https://example.org/article</link>
      <description>&lt;script&gt;alert(1)&lt;/script&gt;Texte ignoré</description>
      <pubDate>Mon, 29 Dec 2026 10:00:00 +0000</pubDate>
    </item></channel></rss>""".encode("utf-8")

    articles = world_intel.analyser_flux_international(xml, "RFI")
    assert len(articles) == 1
    assert articles[0]["titre"] == "Attaque meurtrière au Mali"
    assert articles[0]["url"] == "https://example.org/article"
    assert articles[0]["date"] == "2026-12-29T10:00:00+00:00"

    avec_doctype = b'<!DOCTYPE rss [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><rss/>'
    with pytest.raises(ET.ParseError):
        world_intel.analyser_flux_international(avec_doctype, "RFI")

    lien_non_securise = b"""<rss><channel><item>
      <title>Attaque au Mali</title>
      <link>http://example.org/article</link>
    </item></channel></rss>"""
    assert world_intel.analyser_flux_international(lien_non_securise, "RFI") == []


def test_collecter_presse_monde_filtre_pays_et_ne_garde_que_les_metadonnees(
    monkeypatch,
):
    articles_rss = [
        {
            "titre": "Attaque au Mali : plusieurs morts",
            "description": "Corps de l'article ignoré",
            "source": "RFI",
            "date": "2026-12-29T10:00:00+00:00",
            "url": "https://example.org/mali",
        },
        {
            "titre": "Cambriolage au Sénégal",
            "description": "",
            "source": "RFI",
            "date": "2026-12-29T09:00:00+00:00",
            "url": "https://example.org/senegal",
        },
        {
            "titre": "Le Mali signe un accord commercial",
            "description": "",
            "source": "RFI",
            "date": "2026-12-29T08:00:00+00:00",
            "url": "https://example.org/commerce",
        },
    ]
    articles_gdelt = [
        {
            "titre": "Bamako : un attentat fait des victimes au Mali",
            "description": "description GDELT",
            "source": "GDELT · exemple.org",
            "date": "2026-12-29T11:00:00+00:00",
            "url": "https://example.org/gdelt-mali",
        }
    ]
    monkeypatch.setattr(
        world_intel,
        "_recuperer_flux_internationaux",
        lambda: (articles_rss, {"BBC World": "HTTP 503"}),
    )
    monkeypatch.setattr(
        world_intel,
        "_interroger_gdelt",
        lambda _pays, _regions: (articles_gdelt, None),
    )
    monkeypatch.setattr(
        world_intel,
        "_mots_geographiques",
        lambda _pays, _regions: ["mali", "bamako"],
    )

    resultat = world_intel.collecter_presse_monde(["Mali"], [])
    titres = [article["titre"] for article in resultat["articles"]]
    assert "Attaque au Mali : plusieurs morts" in titres
    assert "Bamako : un attentat fait des victimes au Mali" in titres
    assert "Cambriolage au Sénégal" not in titres
    assert "Le Mali signe un accord commercial" not in titres
    assert all(
        set(article) == {"titre", "source", "date", "url"}
        for article in resultat["articles"]
    )
    assert resultat["articles"][0]["titre"].startswith("Bamako")
    assert "Flux BBC World" in resultat["erreurs"]


def test_resumer_ucdp_agrege_et_filtre_par_pays_ou_region(tmp_path, monkeypatch):
    pays = tmp_path / "pays.csv"
    pays.write_text(
        "pays,region,annee,type_violence,evenements,morts,morts_civiles\n"
        "Mali,Africa,2024,conflit arme etatique,10,20,5\n"
        "Mali,Africa,2025,conflit arme etatique,12,30,8\n"
        "DR Congo (Zaire),Africa,2025,violence unilaterale,4,9,9\n"
        "France,Europe,2025,violence non etatique,2,3,0\n",
        encoding="utf-8",
    )
    evenements = tmp_path / "evenements.csv"
    evenements.write_text(
        "date_debut,date_fin,pays,region,type_violence,morts,morts_civiles,latitude,longitude\n"
        "2025-05-02,2025-05-02,Mali,Mopti,conflit arme etatique,7,2,14.0,-4.0\n"
        "2025-05-01,2025-05-01,France,Paris,violence non etatique,3,0,48.0,2.0\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(world_intel, "FICHIER_UCDP_PAYS", pays)
    monkeypatch.setattr(world_intel, "FICHIER_UCDP_EVENEMENTS", evenements)
    world_intel._charger_ucdp.cache_clear()
    try:
        monde = world_intel._resumer_ucdp([], [])
        assert monde["portee"] == "monde"
        assert monde["annee_reference"] == 2025
        assert monde["recent"]["evenements"] == 18
        assert monde["recent"]["morts"] == 42
        assert monde["recent"]["nombre_pays"] == 3
        assert monde["par_pays"][0]["pays"] == "Mali"
        assert monde["par_type"][0]["type"] == "conflit armé étatique"

        mali = world_intel._resumer_ucdp(["Mali"], [])
        assert mali["portee"] == "pays"
        assert mali["recent"]["evenements"] == 12
        assert mali["total_historique"]["evenements"] == 22
        assert mali["evenements_recents"][0]["region"] == "Mopti"
        assert mali["evenements_recents"][0]["morts"] == 7

        afrique = world_intel._resumer_ucdp([], ["Afrique"])
        assert afrique["portee"] == "region"
        assert afrique["recent"]["evenements"] == 16
        assert afrique["recent"]["nombre_pays"] == 2

        japon = world_intel._resumer_ucdp(["Japon"], [])
        assert japon["selection_vide"] is True
        assert japon["total_historique"]["evenements"] == 0
    finally:
        world_intel._charger_ucdp.cache_clear()


def test_scopia_repond_sur_le_monde_sans_melanger_dakar(monkeypatch):
    appels_modele: list[str] = []

    def _interdit(*_args, **_kwargs):
        appels_modele.append("appel")
        raise AssertionError("Le modèle ne doit pas être appelé pour ces données")

    monkeypatch.setattr(scopia, "appeler_modele", _interdit)
    reponse = scopia.repondre(
        "Combien d'incidents au Mali ?",
        contexte=_contexte_local(),
        configuration=scopia.charger_configuration({}),
        monde=_contexte_monde(),
    )

    assert "Données internationales" in reponse
    assert "hors incidents de Dakar" in reponse
    assert "UCDP" in reponse
    assert "Mali" in reponse
    assert "3079" in reponse
    assert "Presse internationale non vérifiée" in reponse
    assert "Attaque au Mali : plusieurs morts" in reponse
    assert "https://example.org/mali" in reponse
    assert "GDELT indisponible" in reponse
    assert "Données réelles sourcées" not in reponse
    assert "https://aps.sn/article-1" not in reponse
    assert scopia.RAPPEL_URGENCE not in reponse
    assert appels_modele == []

    reponse_locale = scopia.repondre(
        "Combien d'incidents ?",
        contexte=_contexte_local(),
        configuration=scopia.charger_configuration({}),
        monde=_contexte_monde(),
    )
    assert "Données réelles sourcées" in reponse_locale
    assert "https://aps.sn/article-1" in reponse_locale
    assert "UCDP" not in reponse_locale


def test_scopia_construit_le_contexte_monde_si_absent_et_gere_les_pannes(
    monkeypatch,
):
    monkeypatch.setattr(
        world_intel,
        "construire_contexte_monde",
        lambda _question: _contexte_monde(),
    )
    reponse = scopia.repondre(
        "Violences au Mali ?",
        contexte=_contexte_local(),
        configuration=scopia.charger_configuration({}),
    )
    assert "Données internationales" in reponse
    assert "Mali" in reponse

    def _panne(_question):
        raise RuntimeError("panne réseau")

    monkeypatch.setattr(world_intel, "construire_contexte_monde", _panne)
    reponse_panne = scopia.repondre(
        "Violences au Mali ?",
        contexte=_contexte_local(),
        configuration=scopia.charger_configuration({}),
    )
    assert "données internationales indisponibles" in reponse_panne
    assert scopia.RAPPEL_URGENCE not in reponse_panne


def test_application_scopia_repond_aux_questions_internationales(monkeypatch):
    from streamlit.testing.v1 import AppTest

    import database
    import news_monitor

    monkeypatch.setattr(news_monitor, "collecter_veille", lambda: ([], {}))
    monkeypatch.setattr(database, "enregistrer_veille", lambda *_args, **_kwargs: 0)
    monkeypatch.setattr(
        world_intel,
        "construire_contexte_monde",
        lambda _question: _contexte_monde(),
    )

    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=10).run()
    assert not app.exception
    app.chat_input(key="scopia_chat_input").set_value(
        "Combien d'incidents au Mali ?"
    ).run()
    assert not app.exception
    contenus = "\n".join(element.value for element in app.markdown)
    assert "Données internationales" in contenus
    assert "UCDP" in contenus
    assert "Attaque au Mali : plusieurs morts" in contenus
    assert scopia.RAPPEL_URGENCE not in contenus
    assert scopia.RAPPEL_URGENCE in [caption.value for caption in app.caption]


def test_generer_extrait_ucdp(tmp_path):
    source = tmp_path / "source.csv"
    source.write_text(
        "id,year,type_of_violence,country,region,adm_1,latitude,longitude,"
        "date_start,date_end,deaths_civilians,best\n"
        "1,2024,1,Mali,Africa,Bamako,12.6,-8.0,2024-12-01 00:00:00,2024-12-01 00:00:00,1,2\n"
        "2,2025,3,DR Congo (Zaire),Africa,Nord-Kivu,1.6,29.0,2025-01-02 00:00:00,2025-01-02 00:00:00,4,5\n"
        "3,2025,2,Mali,Africa,Mopti,14.5,-4.2,2025-02-03 00:00:00,2025-02-03 00:00:00,0,0\n",
        encoding="utf-8",
    )
    chemin_pays, chemin_evenements = ingest_ucdp.generer_extrait(
        chemin_csv=source,
        dossier_sortie=tmp_path,
        annee_recente=2025,
    )

    lignes_pays = pd.read_csv(chemin_pays)
    assert len(lignes_pays) == 3
    assert set(lignes_pays.columns) == {
        "pays",
        "region",
        "annee",
        "type_violence",
        "evenements",
        "morts",
        "morts_civiles",
    }
    assert (
        lignes_pays.loc[
            (lignes_pays["pays"] == "Mali") & (lignes_pays["annee"] == 2025),
            "morts",
        ].sum()
        == 0
    )

    lignes_evenements = pd.read_csv(chemin_evenements)
    assert len(lignes_evenements) == 2
    assert set(lignes_evenements["pays"]) == {"DR Congo (Zaire)", "Mali"}
    assert "2024-12-01" not in set(lignes_evenements["date_debut"])
    assert lignes_evenements.iloc[0]["date_debut"] == "2025-02-03"
