from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import news_monitor  # noqa: E402

NON_RENSEIGNE = "Non renseigné"


def _detecter(texte: str) -> tuple[str, str]:
    fonction = getattr(news_monitor, "detecter_lieux", None)
    assert callable(fonction), "detecter_lieux doit exister dans news_monitor"
    return fonction(texte)


@pytest.mark.parametrize(
    "texte, attendu",
    [
        ("Un cambriolage à Yoff.", ("Commune de Yoff", NON_RENSEIGNE)),
        ("Agression à la Commune de Yoff", ("Commune de Yoff", NON_RENSEIGNE)),
        ("Incendie à la commune de YOFF", ("Commune de Yoff", NON_RENSEIGNE)),
        ("Cambriolage à Médina", ("Commune de Médina", NON_RENSEIGNE)),
        ("Cambriolage à MEDINA", ("Commune de Médina", NON_RENSEIGNE)),
    ],
)
def test_communes_reconnues_avec_prefixe_casse_et_accents(texte, attendu):
    assert _detecter(texte) == attendu


@pytest.mark.parametrize(
    "texte, attendu",
    [
        (
            "Incendie à Yoff Mbenguéne.",
            ("Commune de Yoff", "Yoff Mbenguéne"),
        ),
        (
            "Vol de téléphone à Sacré-Cœur.",
            ("Commune de Mermoz-Sacré-Cœur", "Sacré Coeur"),
        ),
        (
            "Cambriolage à Fann.",
            ("Commune de Fann-Point E-Amitié", "Fann"),
        ),
    ],
)
def test_quartiers_uniques_et_commune_parente(texte, attendu):
    assert _detecter(texte) == attendu


def test_nom_de_commune_complet_ne_declenche_pas_ses_sous_quartiers():
    assert _detecter("Cambriolage à Fann-Point E-Amitié.") == (
        "Commune de Fann-Point E-Amitié",
        NON_RENSEIGNE,
    )


@pytest.mark.parametrize(
    "texte",
    [
        "Affrontement entre Yoff et Ouakam.",
        "Cambriolage à Yoff et au quartier Fann.",
        "Cambriolage à Dalifort.",
    ],
)
def test_lieux_ambigus_ou_incompatibles_refuses(texte):
    assert _detecter(texte) == (NON_RENSEIGNE, NON_RENSEIGNE)


@pytest.mark.parametrize(
    "texte",
    [
        "La liberté d'expression est un droit.",
        "Chacun réclame plus de liberté.",
        "Agression dans le quartier Liberté.",
    ],
)
def test_nom_courant_liberté_refuse(texte):
    assert _detecter(texte) == (NON_RENSEIGNE, NON_RENSEIGNE)


@pytest.mark.parametrize(
    "texte",
    [
        "Ngor a annoncé sa candidature.",
        "Ngor est arrivé au palais.",
        "Le prénom Ngor est courant.",
    ],
)
def test_nom_pouvant_etre_un_prenom_sans_contexte_refuse(texte):
    assert _detecter(texte) == (NON_RENSEIGNE, NON_RENSEIGNE)


@pytest.mark.parametrize(
    "texte",
    [
        "Cérémonie à Ngor.",
        "La commune de Ngor finance des travaux.",
    ],
)
def test_ngor_accepte_avec_contexte_de_lieu(texte):
    assert _detecter(texte) == ("Commune de Ngor", NON_RENSEIGNE)


@pytest.mark.parametrize(
    "ville",
    ["Thiès", "Kaolack", "Touba", "Diourbel", "Saint-Louis", "Ziguinchor", "Mbour"],
)
def test_ville_hors_region_de_dakar_refusee(ville):
    assert _detecter(f"Cambriolage à {ville}.") == (
        NON_RENSEIGNE,
        NON_RENSEIGNE,
    )


@pytest.mark.parametrize(
    "texte",
    [
        "Incendie à Thiès, un suspect originaire de Yoff.",
        "Agression à Kaolack près du quartier Fann.",
        "Une habitante de Ngor en visite à Thiès.",
        "Cambriolage à Bruxelles.",
        "Incendie à Dakar.",
    ],
)
def test_ville_hors_region_ou_sans_commune_precise_refusee(texte):
    assert _detecter(texte) == (NON_RENSEIGNE, NON_RENSEIGNE)


def test_analyser_flux_ajoute_les_lieux_sans_stocker_la_description():
    xml = """<rss><channel>
      <item>
        <title>Cambriolage signalé à Dakar</title>
        <link>https://example.test/lieux</link>
        <description>Les faits se sont déroulés à Yoff selon un témoin.</description>
      </item>
    </channel></rss>""".encode("utf-8")

    articles = news_monitor.analyser_flux(xml, "APS")

    assert len(articles) == 1
    article = articles[0]
    assert article.get("commune_detectee") == "Commune de Yoff"
    assert article.get("quartier_detectee") == NON_RENSEIGNE
    assert "description" not in article
    assert "Les faits se sont déroulés" not in json.dumps(
        article, ensure_ascii=False
    )


def test_analyser_flux_met_non_renseigne_si_aucun_lieu():
    xml = """<rss><channel>
      <item>
        <title>Cambriolage signalé à Dakar</title>
        <link>https://example.test/sans-lieu</link>
        <description>Aucun lieu précis n'est indiqué.</description>
      </item>
    </channel></rss>""".encode("utf-8")

    articles = news_monitor.analyser_flux(xml, "APS")

    assert len(articles) == 1
    assert articles[0].get("commune_detectee") == NON_RENSEIGNE
    assert articles[0].get("quartier_detectee") == NON_RENSEIGNE
