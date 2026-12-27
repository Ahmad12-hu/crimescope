from __future__ import annotations

import sys
from pathlib import Path
from xml.sax.saxutils import escape

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from news_monitor import analyser_flux  # noqa: E402


def _titres_gardes(titres: list[str], description: str = "Sénégal, Dakar") -> list[str]:
    items = "".join(
        "<item>"
        f"<title>{escape(titre)}</title>"
        f"<link>https://example.test/article-{index}</link>"
        f"<description>{escape(description)}</description>"
        "</item>"
        for index, titre in enumerate(titres)
    )
    xml = f"<rss><channel>{items}</channel></rss>".encode("utf-8")
    return [article["title"] for article in analyser_flux(xml, "APS")]


@pytest.mark.parametrize(
    "titre",
    [
        "Taxe de 3 % sur les revenus, prélèvements sur les livraisons et les courses VTC… "
        "Le fisc sénégalais s’attaque aux plateformes numériques",
        "Décès du magistrat Fall Babacar Sy : « Le Palais de justice perd un monument » (Me Diop)",
        "Décès d'un magistrat à Dakar",
        "Contrebande de volaille : près de 350 cartons de cuisses de poulet saisis au large de Dakar",
        "Vente de volaille à Dakar",
        "La volonté politique affichée à Dakar",
        "Le volet social présenté à Dakar",
    ],
)
def test_articles_hors_sujet_refuses(titre):
    assert _titres_gardes([titre]) == []


@pytest.mark.parametrize(
    "titre",
    [
        "Accident de la route à Dakar",
        "Incendie d'un marché à Dakar",
        "Agression d'un passant à Dakar",
        "Vol de téléphone à Dakar",
        "Décès après un accident de la route à Dakar",
    ],
)
def test_vrais_incidents_toujours_acceptes(titre):
    assert _titres_gardes([titre]) == [titre]


@pytest.mark.parametrize(
    "titre",
    [
        "Collision entre deux véhicules à Dakar",
        "Noyade d'un enfant à Dakar",
    ],
)
def test_collision_et_noyade_acceptees(titre):
    assert _titres_gardes([titre]) == [titre]


@pytest.mark.parametrize(
    "titre",
    [
        "Un vol à Dakar",
        "Plusieurs vols à Dakar",
        "Un voleur en fuite à Dakar",
        "Deux voleurs en fuite à Dakar",
        "Un téléphone volé à Dakar",
        "Une moto volée à Dakar",
    ],
)
def test_formes_du_mot_vol_acceptees(titre):
    assert _titres_gardes([titre]) == [titre]


@pytest.mark.parametrize(
    "titre",
    [
        "Le fisc s'attaque aux plateformes numériques à Dakar",
        "Le fisc s’attaque aux plateformes numériques à Dakar",
        "Les autorités s'attaquent aux plateformes numériques à Dakar",
        "Les autorités s’attaquent aux plateformes numériques à Dakar",
    ],
)
def test_attaques_reflexives_refusees(titre):
    assert _titres_gardes([titre]) == []


def test_vols_annules_a_l_aeroport_refuses():
    assert _titres_gardes(["Vols annulés à l'aéroport de Dakar"]) == []


def test_vol_a_l_aeroport_avec_arrestation_accepte():
    titre = "Vol à l'aéroport de Dakar : un agent arrêté"
    assert _titres_gardes([titre]) == [titre]
