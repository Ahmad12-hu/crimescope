from __future__ import annotations

import importlib.util
import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import real_incidents  # noqa: E402

APP = ROOT / "app.py"
FICHIER_REELS = ROOT / "data" / "incidents_reels.csv"
ENTETE = (
    "date_evenement,date_publication,type,commune,statut,source,lien"
)


def _ecrire(tmp_path: Path, lignes: list[str]) -> Path:
    chemin = tmp_path / "incidents_reels.csv"
    chemin.write_text(ENTETE + "\n" + "\n".join(lignes) + "\n", encoding="utf-8")
    return chemin


def test_fichier_reel_contient_entete_et_incidents_valides():
    contenu = FICHIER_REELS.read_text(encoding="utf-8")
    lignes = [ligne for ligne in contenu.splitlines() if ligne.strip()]

    assert lignes[0] == ENTETE
    assert len(lignes) > 1

    resultat = real_incidents.valider_incidents_reels(FICHIER_REELS)
    assert resultat.erreurs == ()
    assert resultat.doublons == ()
    assert len(resultat.donnees) == len(lignes) - 1


def test_valide_les_lignes_reelles_et_accepte_non_renseigne(tmp_path):
    chemin = _ecrire(
        tmp_path,
        [
            "2026-01-02,2026-01-03,vol,Commune de Yoff,\"rapporté, non confirmé\",APS,https://aps.sn/article-1",
            "2026-01-04,2026-01-04,agression,Non renseigné,annoncé officiellement,Ministère,https://exemple.sn/article-2",
        ],
    )

    resultat = real_incidents.valider_incidents_reels(chemin)

    assert resultat.erreurs == ()
    assert resultat.doublons == ()
    assert list(resultat.donnees["commune"]) == ["Commune de Yoff", "Non renseigné"]
    assert list(resultat.donnees["statut"]) == [
        "rapporté, non confirmé",
        "annoncé officiellement",
    ]


def test_refuse_source_absente_lien_non_https_et_commune_inconnue(tmp_path):
    chemin = _ecrire(
        tmp_path,
        [
            "2026-01-02,2026-01-03,vol,Commune de Yoff,\"rapporté, non confirmé\",,https://aps.sn/article-1",
            "2026-01-02,2026-01-03,vol,Commune de Yoff,\"rapporté, non confirmé\",APS,http://aps.sn/article-2",
            "2026-01-02,2026-01-03,vol,Commune inventée,\"rapporté, non confirmé\",APS,https://aps.sn/article-3",
            "2026-01-02,2026-01-03,vol,non renseigné,\"rapporté, non confirmé\",APS,https://aps.sn/article-4",
            "2026-01-02,2026-01-03,vol,Commune de Yoff,\"rapporté, non confirmé\",APS,https://aps.sn/article-5",
        ],
    )

    resultat = real_incidents.valider_incidents_reels(chemin)

    assert len(resultat.donnees) == 1
    assert len(resultat.erreurs) == 4
    assert any("source manquante" in erreur for erreur in resultat.erreurs)
    assert any("lien https invalide" in erreur for erreur in resultat.erreurs)
    assert any("commune inconnue" in erreur for erreur in resultat.erreurs)


def test_refuse_lien_https_avec_identifiants(tmp_path):
    chemin = _ecrire(
        tmp_path,
        [
            "2026-01-02,2026-01-03,vol,Commune de Yoff,\"rapporté, non confirmé\",APS,https://user:pass@aps.sn/article-1",
        ],
    )

    resultat = real_incidents.valider_incidents_reels(chemin)

    assert resultat.donnees.empty
    assert any("lien https invalide" in erreur for erreur in resultat.erreurs)


def test_refuse_dates_futures(tmp_path):
    aujourd_hui = date.today()
    demain = (aujourd_hui + timedelta(days=1)).isoformat()
    hier = (aujourd_hui - timedelta(days=1)).isoformat()
    chemin = _ecrire(
        tmp_path,
        [
            f"{demain},{aujourd_hui.isoformat()},vol,Commune de Yoff,\"rapporté, non confirmé\",APS,https://aps.sn/article-1",
            f"{hier},{demain},vol,Commune de Yoff,\"rapporté, non confirmé\",APS,https://aps.sn/article-2",
        ],
    )

    resultat = real_incidents.valider_incidents_reels(chemin)

    assert resultat.donnees.empty
    assert any(
        "date_evenement dans le futur" in erreur
        for erreur in resultat.erreurs
    )
    assert any(
        "date_publication dans le futur" in erreur
        for erreur in resultat.erreurs
    )


def test_refuse_date_evenement_apres_date_publication(tmp_path):
    aujourd_hui = date.today()
    hier = (aujourd_hui - timedelta(days=1)).isoformat()
    chemin = _ecrire(
        tmp_path,
        [
            f"{aujourd_hui.isoformat()},{hier},vol,Commune de Yoff,\"rapporté, non confirmé\",APS,https://aps.sn/article-1",
        ],
    )

    resultat = real_incidents.valider_incidents_reels(chemin)

    assert resultat.donnees.empty
    assert any(
        "date_evenement après date_publication" in erreur
        for erreur in resultat.erreurs
    )


def test_accepte_type_incendie(tmp_path):
    maintenant = date.today()
    hier = (maintenant - timedelta(days=2)).isoformat()
    publication = (maintenant - timedelta(days=1)).isoformat()
    chemin = _ecrire(
        tmp_path,
        [
            f"{hier},{publication},incendie,Commune de Yoff,\"rapporté, non confirmé\",APS,https://aps.sn/article-1",
        ],
    )

    resultat = real_incidents.valider_incidents_reels(chemin)

    assert resultat.erreurs == ()
    assert list(resultat.donnees["type"]) == ["incendie"]


def test_detecte_les_doublons_apres_normalisation(tmp_path):
    chemin = _ecrire(
        tmp_path,
        [
            "2026-01-02,2026-01-03,vol,Commune de Yoff,\"rapporté, non confirmé\",APS,https://aps.sn/article-1",
            "2026-01-02,2026-01-04,vol,yoff,annoncé officiellement, aps ,HTTPS://APS.SN/ARTICLE-1/",
        ],
    )

    resultat = real_incidents.valider_incidents_reels(chemin)

    assert len(resultat.donnees) == 1
    assert resultat.doublons == (3,)
    assert "doublon de la ligne 2" in resultat.erreurs[0]


def test_refuse_colonne_supplementaire_et_ligne_invalide_sans_casser(tmp_path):
    chemin = tmp_path / "incidents_reels.csv"
    chemin.write_text(
        ENTETE + ",nom_personne\n"
        "2026-01-02,2026-01-03,vol,Commune de Yoff,\"rapporté, non confirmé\",APS,https://aps.sn/a,Jean\n",
        encoding="utf-8",
    )

    resultat = real_incidents.valider_incidents_reels(chemin)

    assert resultat.donnees.empty
    assert "En-tête CSV invalide" in resultat.erreurs[0]


def test_app_par_defaut_en_mode_reel_vide_sans_prevision_ni_melange(
    tmp_path, monkeypatch
):
    chemin_vide = tmp_path / "incidents_reels_vide.csv"
    chemin_vide.write_text(ENTETE + "\n", encoding="utf-8")
    monkeypatch.setenv("CRIMESCOPE_INCIDENTS_REELS", str(chemin_vide))
    monkeypatch.setattr(
        "news_monitor.collecter_veille",
        lambda: ([], {}),
    )
    app = AppTest.from_file(str(APP), default_timeout=10).run()

    assert not app.exception
    assert app.radio(key="mode_donnees").value == "Données réelles"
    assert app.metric[0].value == "0"
    assert any(
        "Aucun incident réel" in message.value for message in app.warning
    )
    assert all(
        "Prévision (démo)" not in onglet.label for onglet in app.tabs
    )
    contenus = "\n".join(
        [element.value for element in app.markdown]
        + [element.value for element in app.html]
        + [element.value for element in app.caption]
    )
    assert "DONNÉES FICTIVES" not in contenus
    assert "Carte des incidents réels" in "\n".join(
        element.value for element in app.subheader
    )


def test_app_par_defaut_charge_les_incidents_reels_du_projet(monkeypatch):
    monkeypatch.setattr(
        "news_monitor.collecter_veille",
        lambda: ([], {}),
    )
    app = AppTest.from_file(str(APP), default_timeout=10).run()

    assert not app.exception
    assert app.radio(key="mode_donnees").value == "Données réelles"
    assert int(app.metric[0].value) > 0
    assert all(
        "Prévision (démo)" not in onglet.label for onglet in app.tabs
    )
    assert any("DONNÉES RÉELLES SOURCÉES" in html.value for html in app.html)


def test_calcul_couverture_communes_du_fichier_reel():
    resultat = real_incidents.valider_incidents_reels(FICHIER_REELS)
    couverture = real_incidents.calculer_couverture_communes(resultat.donnees)

    assert couverture.total_communes == 53
    assert len(couverture.couvertes) == 18
    assert len(couverture.non_couvertes) == 35
    assert couverture.incidents_sans_commune == 5
    assert "Commune de Yoff" in couverture.couvertes
    assert "Non renseigné" not in couverture.non_couvertes
    assert set(couverture.couvertes).isdisjoint(couverture.non_couvertes)


def test_app_affiche_indicateur_et_liste_des_communes_non_couvertes(monkeypatch):
    monkeypatch.setattr(
        "news_monitor.collecter_veille",
        lambda: ([], {}),
    )
    app = AppTest.from_file(str(APP), default_timeout=10).run()

    assert not app.exception
    textes_html = "\n".join(element.value for element in app.html)
    assert "18 / 53 communes couvertes" in textes_html
    assert "18 communes couvertes sur 53" in textes_html
    assert "5 incidents sans commune renseignée." in textes_html
    assert "Communes sans incident documenté (35)" in textes_html

    resultat = real_incidents.valider_incidents_reels(FICHIER_REELS)
    couverture = real_incidents.calculer_couverture_communes(resultat.donnees)
    assert couverture.non_couvertes[0] in textes_html


def test_app_mode_demo_reste_separe(monkeypatch):
    monkeypatch.setattr(
        "news_monitor.collecter_veille",
        lambda: ([], {}),
    )
    app = AppTest.from_file(str(APP), default_timeout=10).run()
    app.radio(key="mode_donnees").set_value("Démonstration fictive").run()

    assert not app.exception
    assert app.metric[0].value == "500"
    assert len(app.echarts_chart) == 7
    assert any(
        "Prévision (démo)" in onglet.label for onglet in app.tabs
    )
    assert any(
        "toutes les données sont fictives" in message.value
        for message in app.warning
    )


def test_app_mode_reel_charge_les_incidents_valides_et_affiche_peu_de_donnees(
    tmp_path, monkeypatch
):
    chemin = _ecrire(
        tmp_path,
        [
            "2026-01-02,2026-01-03,vol,Commune de Yoff,\"rapporté, non confirmé\",APS,https://aps.sn/article-1",
            "2026-01-04,2026-01-04,agression,Non renseigné,annoncé officiellement,Ministère,https://exemple.sn/article-2",
        ],
    )
    monkeypatch.setenv("CRIMESCOPE_INCIDENTS_REELS", str(chemin))
    monkeypatch.setattr(
        "news_monitor.collecter_veille",
        lambda: ([], {}),
    )

    app = AppTest.from_file(str(APP), default_timeout=10).run()

    assert not app.exception
    assert app.radio(key="mode_donnees").value == "Données réelles"
    assert app.metric[0].value == "2"
    assert any(
        "Peu de données" in message.value for message in app.warning
    )
    assert all(
        "Prévision (démo)" not in onglet.label for onglet in app.tabs
    )
    assert any("Statut principal" in html.value for html in app.html)
    assert any("DONNÉES RÉELLES" in html.value for html in app.html)
    assert len(app.download_button) == 1


def test_rapport_pdf_reel_sans_projection_et_avec_sources(monkeypatch):
    spec = importlib.util.spec_from_file_location(
        "pdf_report_reel_test", ROOT / "src" / "pdf_report.py"
    )
    assert spec and spec.loader
    pdf_report = importlib.util.module_from_spec(spec)
    sys.modules["pdf_report_reel_test"] = pdf_report
    spec.loader.exec_module(pdf_report)

    paragraphes: list[str] = []
    paragraphe_original = pdf_report.Paragraph

    def capturer_paragraphe(texte, style):
        paragraphes.append(str(texte))
        return paragraphe_original(texte, style)

    monkeypatch.setattr(pdf_report, "Paragraph", capturer_paragraphe)
    donnees = pd.DataFrame(
        {
            "date_evenement": ["2026-01-02"],
            "date_publication": ["2026-01-03"],
            "type": ["vol"],
            "commune": ["Commune de Yoff"],
            "statut": ["rapporté, non confirmé"],
            "source": ["APS"],
            "lien": ["https://aps.sn/article-1"],
        }
    )
    prevision = [(f"{heure:02d}–{heure + 4:02d} h", 9.9) for heure in range(0, 24, 4)]

    contenu = pdf_report.generer_rapport_pdf(
        donnees,
        prevision,
        {"Commune": ["Commune de Yoff"]},
        None,
        mode="reel",
    )

    assert contenu.startswith(b"%PDF-")
    texte = "\n".join(paragraphes)
    assert "incidents réels" in texte.lower()
    assert "Projection illustrative" not in texte
    assert "9,900" not in texte and "9.900" not in texte
    assert "APS" in texte
    assert "https://aps.sn/article-1" in texte
    assert "rapporté, non confirmé" in texte
    assert "données fictives" not in texte.lower()
