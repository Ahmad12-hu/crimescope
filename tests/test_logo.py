from __future__ import annotations

from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"


def test_logos_sources_et_fichiers_presents():
    for nom in (
        "logo_crimescope.png",
        "logo_icone.png",
        "logo_entete.svg",
        "favicon.png",
    ):
        chemin = ASSETS / nom
        assert chemin.is_file(), nom
        assert chemin.stat().st_size > 0, nom

    with Image.open(ASSETS / "logo_crimescope.png") as logo:
        assert logo.width > logo.height >= 400
    with Image.open(ASSETS / "logo_icone.png") as icone:
        assert icone.size == (512, 512)
        assert icone.mode == "RGBA"
    with Image.open(ASSETS / "favicon.png") as favicon:
        assert favicon.size == (64, 64)

    entete = (ASSETS / "logo_entete.svg").read_bytes()
    assert b"Inter" in entete
    assert b"Crime" in entete
    assert b"Scope" in entete


def test_application_utilise_le_logo_comme_icone_et_dans_entete():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    assert "page_icon=str(LOGO_ICONE)" in source
    assert 'st.logo(str(LOGO_HORIZONTAL), size="large")' in source
    assert "LOGO_ENTETE_DATA_URI" in source
    assert 'LOGO_FAVICON, "assistant"' not in source
    assert 'avatar = str(LOGO_FAVICON) if message["role"] == "assistant"' in source
    assert "LOGO_FAVICON_DATA_URI" in source
    assert "assets/logo_crimescope.png" in (ROOT / "README.md").read_text(
        encoding="utf-8"
    )


def test_carte_du_senegal_habille_la_page_accueil():
    carte = ASSETS / "carte_senegal.svg"
    assert carte.is_file()
    contenu = carte.read_text(encoding="utf-8")
    assert "Sénégal" in contenu
    for ville in ("Dakar", "Saint-Louis", "Touba", "Ziguinchor", "Tambacounda"):
        assert ville in contenu

    source = (ROOT / "app.py").read_text(encoding="utf-8")
    assert "CARTE_SENEGAL_DATA_URI" in source
    assert 'class="cs-carte-senegal"' in source
    assert 'class="cs-map-dakar"' in source
    assert "cs-map-preview" in source
    assert "La sécurité au Sénégal, en un regard." in source
    assert "Natural Earth" in (ROOT / "README.md").read_text(encoding="utf-8")
