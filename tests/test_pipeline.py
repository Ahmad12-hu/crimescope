"""Tests du pipeline incidents.

Lancement : python -m pytest tests/ -v     (ou : python tests/test_pipeline.py)
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "data"))

from cleaning import nettoyer, nettoyer_avec_rapport  # noqa: E402
from analysis import analyser, compter_par, heure_la_plus_chargee, zone_la_plus_touchee  # noqa: E402
from visualization import carte, graphiques, visualiser  # noqa: E402
import visualization  # noqa: E402
from report import generer_rapport  # noqa: E402
from main import main as main_pipeline  # noqa: E402
from osm_geography import charger_geographie, commune_contenant  # noqa: E402

spec = importlib.util.spec_from_file_location("generate_data", ROOT / "data" / "generate_data.py")
gen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gen)


# ---------------------------------------------------------------- Cleaning ---
def test_generateur_ecrit_un_en_tete_valide(tmp_path):
    p = gen.generate(tmp_path / "inc.csv", rows=50, seed=1)
    entete = p.read_text(encoding="utf-8").splitlines()[0]
    assert entete == "id,date,type,quartier,latitude,longitude"


def test_generateur_reproductible_avec_seed_et_t0(tmp_path):
    t0 = "2026-01-01T00:00:00Z"
    gen.main(["--rows", "40", "--seed", "7", "--t0", t0, "--bruit",
              "--out", str(tmp_path / "a.csv")])
    gen.main(["--rows", "40", "--seed", "7", "--t0", t0, "--bruit",
              "--out", str(tmp_path / "b.csv")])
    assert (tmp_path / "a.csv").read_bytes() == (tmp_path / "b.csv").read_bytes()


def test_generateur_refuse_un_nombre_de_lignes_non_positif(tmp_path):
    with pytest.raises(ValueError, match="supérieur à 0"):
        gen.generate(tmp_path / "inc.csv", rows=0, seed=1)
    with pytest.raises(SystemExit) as exc_info:
        gen.main(["--rows", "0", "--out", str(tmp_path / "inc.csv")])
    assert exc_info.value.code == 2


def test_incidents_fictifs_couvrent_les_communes_osm(tmp_path):
    """Les points synthétiques sont répartis dans les polygones OSM."""
    geographie = charger_geographie()
    p = gen.generate(
        tmp_path / "inc.csv",
        rows=len(geographie.communes),
        seed=3,
    )
    df = nettoyer(p)
    communes = [
        commune_contenant(row.latitude, row.longitude, geographie)
        for row in df.itertuples(index=False)
    ]

    assert len(df) == len(geographie.communes)
    assert {commune.osm_id for commune in communes if commune is not None} == {
        commune.osm_id for commune in geographie.communes
    }


def test_nettoyage_rejette_les_lignes_invalides(tmp_path):
    p = tmp_path / "s.csv"
    p.write_text(
        "id,date,type,quartier,latitude,longitude\n"
        "1,2024-01-01T10:00:00+00:00,vol,Plateau,14.68,-17.44\n"
        "2,pas-une-date,vol,Plateau,14.68,-17.44\n"
        "3,2024-01-01T10:00:00+00:00,,Plateau,14.68,-17.44\n"
        "4,2024-01-01T10:00:00+00:00,meteorite,Plateau,14.68,-17.44\n"
        "5,2024-01-01T10:00:00+00:00,vol,Plateau,999,-17.44\n"
        "6,2024-01-01T10:00:00+00:00,vol,Plateau,abc,-17.44\n",
        encoding="utf-8")
    df, rap = nettoyer_avec_rapport(p)
    assert len(df) == 1
    r = rap["rejets"]
    assert r["date_invalide"] == 1
    assert r["champ_vide"] == 1
    assert r["type_inconnu"] == 1
    assert r["coord_hors_bornes"] == 1
    assert r["coord_non_numerique"] == 1


def test_nettoyage_rejette_les_coordonnees_hors_zone_de_dakar(tmp_path):
    p = tmp_path / "coordonnees.csv"
    p.write_text(
        "id,date,type,quartier,latitude,longitude\n"
        "1,2024-01-01T10:00:00+00:00,vol,Plateau,14.6937,-17.4441\n"
        "2,2024-01-01T10:00:00+00:00,vol,Plateau,0,0\n"
        "3,2024-01-01T10:00:00+00:00,vol,Plateau,14.6937,0\n"
        "4,2024-01-01T10:00:00+00:00,vol,Plateau,14.7400,-17.5800\n",
        encoding="utf-8",
    )

    df, rapport = nettoyer_avec_rapport(p)

    assert len(df) == 1
    assert rapport["rejets"]["coord_hors_zone"] == 3


def test_nettoyage_exige_une_date_iso_avec_fuseau_et_normalise_utc(tmp_path):
    p = tmp_path / "dates.csv"
    p.write_text(
        "id,date,type,quartier,latitude,longitude\n"
        "1,2024-01-01T10:00:00+02:00,vol,Plateau,14.6937,-17.4441\n"
        "2,2024-01-01T10:00:00,vol,Plateau,14.6937,-17.4441\n"
        "3,2024-01-01,vol,Plateau,14.6937,-17.4441\n"
        "4,Jan 1 2024,vol,Plateau,14.6937,-17.4441\n",
        encoding="utf-8",
    )

    df, rapport = nettoyer_avec_rapport(p)

    assert len(df) == 1
    assert df.iloc[0]["date"] == pd.Timestamp("2024-01-01T08:00:00Z")
    assert rapport["rejets"]["date_invalide"] == 3


def test_nettoyage_rejette_un_quartier_inconnu(tmp_path):
    p = tmp_path / "quartiers.csv"
    p.write_text(
        "id,date,type,quartier,latitude,longitude\n"
        "1,2024-01-01T10:00:00+00:00,vol,Plateau,14.68,-17.44\n"
        "2,2024-01-01T10:00:00+00:00,vol,QuartierInconnu,14.68,-17.44\n",
        encoding="utf-8")
    df, rapport = nettoyer_avec_rapport(p)
    assert len(df) == 1
    assert df.iloc[0]["quartier"] == "Plateau"
    assert rapport["rejets"]["quartier_inconnu"] == 1


def test_main_retourne_une_erreur_propre_si_le_fuseau_est_invalide(capsys):
    assert main_pipeline(["--tz", "Fuseau_Invalide"]) == 1
    erreur = capsys.readouterr().err
    assert "fuseau horaire invalide" in erreur
    assert "Traceback" not in erreur


def test_deduplication_apres_validation(tmp_path):
    """Le doublon exact est supprimé, et il n'est compté qu'une fois."""
    p = tmp_path / "d.csv"
    ligne = "2024-01-01T10:00:00+00:00,vol,Plateau,14.68,-17.44"
    p.write_text(
        "id,date,type,quartier,latitude,longitude\n"
        f"1,{ligne}\n2,{ligne}\n3,{ligne}\n", encoding="utf-8")
    df, rap = nettoyer_avec_rapport(p)
    assert len(df) == 1
    assert rap["doublons"] == 2


def test_entete_invalide_leve_une_erreur(tmp_path):
    p = tmp_path / "bad.csv"
    p.write_text("a,b,c\n1,2,3\n", encoding="utf-8")
    with pytest.raises(ValueError):
        nettoyer(p)


# ---------------------------------------------------------------- Analysis ---
def test_compter_par_est_trie_et_deterministe():
    df = pd.DataFrame({"type": ["vol", "vol", "accident", "vol", "accident"]})
    items = compter_par(df, "type")
    assert items == [("vol", 3), ("accident", 2)]


def test_egalites_departagees_par_ordre_alphabetique():
    df = pd.DataFrame({"quartier": ["B", "A", "C"]})
    assert zone_la_plus_touchee(df)[0] == "A"


def test_heure_locale_et_non_utc():
    """Dakar est en UTC+0 : l'heure locale y est identique à l'UTC.
    Le test vérifie que le fuseau est bien appliqué (et pas ignoré)."""
    df = pd.DataFrame({"date": pd.to_datetime(["2024-07-01T11:00:00+00:00"], utc=True)})
    assert heure_la_plus_chargee(df, tz="Africa/Dakar")[0] == "11:00"
    # Un fuseau décalé donne bien une heure différente : le paramètre agit.
    assert heure_la_plus_chargee(df, tz="Europe/Paris")[0] == "13:00"
    assert heure_la_plus_chargee(df, tz="UTC")[0] == "11:00"


def test_analyser_sur_dataframe_vide():
    stats = analyser(pd.DataFrame(columns=["id", "date", "type", "quartier",
                                           "latitude", "longitude"]))
    assert stats["total"] == 0
    assert stats["zone_plus_touchee"] == ("", 0)


# ------------------------------------------------------------ Visualization ---
def test_visualisation_genere_trois_images_et_une_carte(tmp_path):
    df = nettoyer(gen.generate(tmp_path / "inc.csv", rows=120, seed=11))
    stats = analyser(df)
    images, chemin_carte = visualiser(df, stats, tmp_path)
    assert len(images) == 3
    for p in images:
        assert p.exists() and p.stat().st_size > 1000
    assert chemin_carte.exists()
    contenu = chemin_carte.read_text(encoding="utf-8")
    assert "totauxDepartementsLayer" in contenu
    assert "totauxCommunesLayer" in contenu
    assert "pointsLayer" in contenu
    assert "markerClusterGroup" not in contenu
    assert "leaflet" in contenu


def test_graphiques_utilise_le_fuseau_dans_le_titre(tmp_path, monkeypatch):
    titres = []

    def capturer_titre(compteur, titre, sortie, **kwargs):
        titres.append(titre)
        return Path(sortie)

    monkeypatch.setattr(visualization, "graphique_barres", capturer_titre)
    visualization.graphiques(
        {"par_type": [], "par_quartier": [], "par_heure": []},
        tmp_path,
        tz="Europe/Paris",
    )
    assert "Incidents par heure locale (Europe/Paris)" in titres


# ------------------------------------------------------------------ Report ---
def test_rapport_html_contient_les_chiffres_cles(tmp_path):
    df = nettoyer(gen.generate(tmp_path / "inc.csv", rows=80, seed=5))
    stats = analyser(df)
    images, chemin_carte = visualiser(df, stats, tmp_path)
    r = generer_rapport(stats, images, chemin_carte, tmp_path / "rapport.html",
                        source="test.csv", rapport_nettoyage={"rejets": {}, "doublons": 0})
    texte = r.read_text(encoding="utf-8")
    assert stats["zone_plus_touchee"][0] in texte
    assert stats["heure_plus_chargee"][0] in texte
    assert "data:image/png;base64," in texte
    assert "<table>" in texte


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))
