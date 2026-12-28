from __future__ import annotations

import sys
import threading
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import database  # noqa: E402
import news_monitor  # noqa: E402
import real_incidents  # noqa: E402
import report  # noqa: E402
import url_security  # noqa: E402
import visualization  # noqa: E402
from web_app import create_server  # noqa: E402


@pytest.mark.parametrize(
    "url",
    [
        "",
        "http://aps.sn/article",
        "javascript:alert(1)",
        "file:///etc/passwd",
        "https://user:pass@aps.sn/article",
        "https://localhost/article",
        "https://127.0.0.1/article",
        "https://127.1/article",
        "https://169.254.169.254/latest/meta-data",
        "https://10.0.0.1/admin",
        "https://[::1]/article",
        "https://service.local/api",
        "https://metadata.internal/token",
        "https://intranet/path",
        "https://aps.sn/a b",
        "https://aps.sn/a\nb",
    ],
)
def test_url_https_publique_refuse_les_urls_dangereuses_ou_internes(url):
    assert url_security.url_https_publique(url) is False


@pytest.mark.parametrize(
    "url",
    [
        "https://aps.sn/article-1",
        "https://www.dakaractu.com/article_a1.html",
        "https://example.test/article",
    ],
)
def test_url_https_publique_accepte_les_urls_publiques_https(url):
    assert url_security.url_https_publique(url) is True


def test_real_incidents_refuse_injection_formule_csv_et_ssrf(tmp_path):
    entete = "date_evenement,date_publication,type,commune,statut,source,lien\n"
    chemin = tmp_path / "incidents_reels.csv"
    chemin.write_text(
        entete
        + '2026-01-02,2026-01-03,vol,Commune de Yoff,"rapporté, non confirmé",=CMD|calc,https://aps.sn/a\n'
        + '2026-01-02,2026-01-03,vol,Commune de Yoff,"rapporté, non confirmé",+SUM(1;2),https://aps.sn/b\n'
        + '2026-01-02,2026-01-03,vol,Commune de Yoff,"rapporté, non confirmé",APS,https://169.254.169.254/latest/meta-data\n'
        + '2026-01-02,2026-01-03,vol,Commune de Yoff,"rapporté, non confirmé",APS,https://127.0.0.1/secret\n',
        encoding="utf-8",
    )

    resultat = real_incidents.valider_incidents_reels(chemin)

    assert resultat.donnees.empty
    assert len(resultat.erreurs) == 4
    assert any("source invalide" in err for err in resultat.erreurs)
    assert any("lien https invalide" in err for err in resultat.erreurs)


def test_real_incidents_erreur_fichier_absent_ne_divulgue_pas_chemin_complet(tmp_path):
    absent = tmp_path / "sous_dossier_secret" / "inconnu.csv"
    resultat = real_incidents.valider_incidents_reels(absent)

    assert resultat.erreurs == ("Fichier introuvable : inconnu.csv",)


def test_news_monitor_refuse_doctype_entity_xml():
    bombe = (
        b'<?xml version="1.0"?>'
        b'<!DOCTYPE lolz [<!ENTITY lol "lol">]>'
        b"<rss><channel><item><title>Accident Dakar</title>"
        b"<link>https://example.test/a</link></item></channel></rss>"
    )
    with pytest.raises(ET.ParseError):
        news_monitor.analyser_flux(bombe, "APS")


def test_news_monitor_refuse_doctype_au_dela_de_4096_octets():
    remplissage = b"<!--" + b"a" * 5000 + b"-->"
    bombe = (
        b'<?xml version="1.0"?>'
        + remplissage
        + b'<!DOCTYPE rss [<!ENTITY x "lol">]>'
        + b"<rss><channel><item><title>Accident Dakar</title>"
        b"<link>https://example.test/a</link></item></channel></rss>"
    )
    with pytest.raises(ET.ParseError):
        news_monitor.analyser_flux(bombe, "APS")


def test_news_monitor_refuse_doctype_encode_utf16():
    bombe = (
        '<?xml version="1.0" encoding="UTF-16"?>'
        '<!DOCTYPE rss [<!ENTITY x "lol">]>'
        "<rss><channel><item><title>Accident Dakar</title>"
        "<link>https://example.test/a</link></item></channel></rss>"
    ).encode("utf-16")
    with pytest.raises(ET.ParseError):
        news_monitor.analyser_flux(bombe, "APS")


def _resoudre_vers(monkeypatch, adresses):
    def faux_getaddrinfo(*args, **kwargs):
        return [
            (2, 1, 6, "", (adresse, 443))
            for adresse in adresses
        ]

    monkeypatch.setattr(url_security.socket, "getaddrinfo", faux_getaddrinfo)


@pytest.mark.parametrize(
    "adresses",
    [
        ["127.0.0.1"],
        ["169.254.169.254"],
        ["10.0.0.5"],
        ["::1"],
        ["::ffff:127.0.0.1"],
        ["93.184.216.34", "127.0.0.1"],
    ],
)
def test_url_https_publique_reseau_refuse_une_resolution_privee(monkeypatch, adresses):
    _resoudre_vers(monkeypatch, adresses)
    assert url_security.url_https_publique_reseau("https://example.test/feed") is False


def test_url_https_publique_reseau_accepte_une_resolution_publique(monkeypatch):
    _resoudre_vers(monkeypatch, ["93.184.216.34", "2606:2800:220:1:248:1893:25c8:1946"])
    assert url_security.url_https_publique_reseau("https://example.test/feed") is True


def test_news_monitor_refuse_flux_dont_le_domaine_resout_en_prive(monkeypatch):
    _resoudre_vers(monkeypatch, ["127.0.0.1"])

    def opener_interdit(*args, **kwargs):
        raise AssertionError("La connexion ne doit pas être tentée.")

    monkeypatch.setattr(news_monitor._OPENER_HTTPS, "open", opener_interdit)
    source, articles, erreur = news_monitor._lire_flux(
        "APS", "https://exemple-public.test/feed/"
    )
    assert source == "APS"
    assert articles == []
    assert erreur == "URL de flux non sécurisée."


def test_news_monitor_refuse_redirection_vers_domaine_prive(monkeypatch):
    _resoudre_vers(monkeypatch, ["10.1.2.3"])
    handler = news_monitor._RedirectHTTPSPublicHandler()
    req = Request("https://aps.sn/feed/")
    with pytest.raises(URLError):
        handler.redirect_request(req, None, 302, "Found", {}, "https://exemple.test/feed")


@pytest.mark.parametrize(
    "cible",
    [
        "http://aps.sn/feed/",
        "file:///etc/passwd",
        "https://127.0.0.1/feed",
        "https://169.254.169.254/latest/meta-data",
        "https://user:pass@aps.sn/feed/",
    ],
)
def test_news_monitor_refuse_redirection_non_securisee(cible):
    handler = news_monitor._RedirectHTTPSPublicHandler()
    req = Request("https://aps.sn/feed/")
    with pytest.raises(URLError):
        handler.redirect_request(req, None, 302, "Found", {}, cible)


def test_database_ignore_les_liens_non_https_ou_internes(tmp_path):
    db_path = tmp_path / "sec.db"
    articles = [
        {
            "title": "Lien http",
            "url": "http://aps.sn/a",
            "published_at": "2026-01-02T10:00:00+00:00",
            "sources": [{"name": "APS", "url": "http://aps.sn/a"}],
        },
        {
            "title": "Lien metadata",
            "url": "https://169.254.169.254/meta",
            "published_at": "2026-01-02T10:00:00+00:00",
            "sources": [{"name": "APS", "url": "https://169.254.169.254/meta"}],
        },
        {
            "title": "Lien valide",
            "url": "https://aps.sn/ok",
            "published_at": "2026-01-02T10:00:00+00:00",
            "sources": [{"name": "APS", "url": "https://aps.sn/ok"}],
        },
    ]

    assert database.enregistrer_veille(articles, db_path=db_path) == 1
    archives, _ = database.charger_veille_archivee(db_path=db_path)
    assert [a["url"] for a in archives] == ["https://aps.sn/ok"]


def test_report_html_echappe_et_ajoute_noopener(tmp_path):
    sortie = tmp_path / "rapport.html"
    report.generer_rapport(
        {
            "total": 1,
            "zone_plus_touchee": ("<script>x</script>", 1),
            "heure_plus_chargee": ("12 h", 1),
            "par_type": [("<img src=x>", 1)],
            "par_quartier": [("Plateau", 1)],
            "par_heure": [("12 h", 1)],
        },
        [],
        Path("javascript:alert(1)"),
        sortie,
        rapport_nettoyage={"doublons": 0, "rejets": {"<tag>": 2}},
    )
    contenu = sortie.read_text(encoding="utf-8")

    assert "<script>x</script>" not in contenu
    assert "<img src=x>" not in contenu
    assert "<tag>" not in contenu
    assert "javascript:alert(1)" not in contenu
    assert 'rel="noopener noreferrer"' in contenu


def test_carte_leaflet_controle_les_liens_cote_python(tmp_path):
    donnees = pd.DataFrame(
        {
            "latitude": [14.7, 14.71],
            "longitude": [-17.45, -17.46],
            "type": ["vol", "vol"],
            "quartier": ["Plateau", "Plateau"],
            "date": ["2026-01-02", "2026-01-03"],
            "lien": [
                "https://aps.sn/article",
                "https://user:pass@aps.sn/article",
            ],
        }
    )
    contenu = visualization.carte(donnees, tmp_path / "carte.html").read_text(
        encoding="utf-8"
    )
    assert "point.lien_valide" in contenu
    assert "/^https:\\/\\/[^@\\s]+$/i.test(point.lien)" not in contenu
    assert '"lien_valide": true' in contenu
    assert '"lien_valide": false' in contenu


def test_web_app_envoie_entetes_securite_et_sri(tmp_path):
    fixture = ROOT / "tests" / "fixtures" / "osm_overpass.json"
    server = create_server(fixture_json=fixture, output=tmp_path / "p.csv", port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{server.server_port}"
    try:
        with urlopen(f"{base_url}/") as response:
            headers = {k.lower(): v for k, v in response.headers.items()}
            page = response.read().decode("utf-8")
        assert headers.get("x-content-type-options") == "nosniff"
        assert headers.get("x-frame-options") == "DENY"
        assert headers.get("referrer-policy") == "no-referrer"
        assert "content-security-policy" in headers
        assert 'integrity="sha256-' in page
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
