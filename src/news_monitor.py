"""Collecte limitée de titres de presse publiés dans des flux RSS publics."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from functools import lru_cache
from html.parser import HTMLParser
import re
import unicodedata
import xml.etree.ElementTree as ET
from typing import TypedDict
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from url_security import url_https_publique, url_https_publique_reseau

NON_RENSEIGNE = "Non renseigné"

FLUX = (
    ("APS", "https://aps.sn/feed/"),
    ("Dakaractu", "https://www.dakaractu.com/xml/syndication.rss"),
    ("PressAfrik", "https://www.pressafrik.com/xml/syndication.rss"),
    ("Le Soleil", "https://lesoleil.sn/feed/"),
    ("SeneNews", "https://www.senenews.com/feed"),
    ("Leral", "https://www.leral.net/xml/syndication.rss"),
    ("Le Quotidien", "https://lequotidien.sn/feed/"),
    ("Xalima", "https://xalimasn.com/feed/"),
)
TAILLE_MAX_FLUX = 1_000_000
NOMBRE_MAX_ARTICLES_PAR_FLUX = 50

MOTS_INCIDENTS = (
    "agress",
    "braquage",
    "cambriolage",
    "meurtre",
    "assassinat",
    "homicide",
    "viol",
    "violence",
    "enlevement",
    "kidnapping",
    "drogue",
    "trafic",
    "escroquerie",
    "fraude",
    "arrestation",
    "interpelle",
    "incendie",
    "accident",
    "collision",
    "noyade",
    "disparition",
    "blesse",
    "crime",
    "racket",
    "evasion",
    "detention",
    "saisie",
    "affrontement",
)
MOTIFS_INCIDENTS = tuple(
    re.compile(rf"\b{re.escape(mot)}\w*\b") for mot in MOTS_INCIDENTS
) + (
    # Les formes réflexives « s'attaque » / « s’attaque » sont figurées.
    re.compile(r"(?<!s['’])\battaqu\w*\b"),
)
# « vol » est ambigu : on n'accepte que le mot entier et ses dérivés de vol,
# pas les mots qui commencent par « vol » (volaille, volonté, volet…).
MOTIFS_VOL = (
    re.compile(r"\bvols?\b"),
    re.compile(r"\bvoleu(?:r|se)s?\b"),
    re.compile(r"\bvol(?:e|ee)s?\b"),
)
MOTIF_VOLS_ANNULES = re.compile(
    r"\bvols?\s+(?:annul|retard|report|supprim|deprogram)\w*\b"
)
LIEUX_SENEGAL = (
    "senegal",
    "dakar",
    "thies",
    "mbour",
    "saint-louis",
    "kaolack",
    "touba",
    "diourbel",
    "kolda",
    "ziguinchor",
    "tambacounda",
    "matam",
    "louga",
    "fatick",
    "kedougou",
    "sedhiou",
    "rufisque",
    "pikine",
    "guediawaye",
    "keur massar",
    "bargny",
    "joal",
    "kaffrine",
    "bignona",
    "tivaouane",
    "linguere",
    "richard toll",
    "podor",
    "bambey",
    "mbacke",
)


class SourceArticle(TypedDict):
    name: str
    url: str


class ArticlePresse(TypedDict):
    title: str
    url: str
    published_at: str
    sources: list[SourceArticle]
    commune_detectee: str
    quartier_detectee: str


class _ExtracteurTexte(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._ignored_tags: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style"}:
            self._ignored_tags.append(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag in self._ignored_tags:
            self._ignored_tags.remove(tag)

    def handle_data(self, data: str) -> None:
        if not self._ignored_tags:
            self.parts.append(data)


def _normaliser(texte: str) -> str:
    sans_accents = unicodedata.normalize("NFKD", texte.casefold())
    return "".join(
        caractere for caractere in sans_accents
        if not unicodedata.combining(caractere)
    )


_LIGATURES = str.maketrans({"œ": "oe", "Œ": "oe", "æ": "ae", "Æ": "ae"})
_NOMS_COURANTS_REFUSES = frozenset({"liberte", "amitie"})
_NOMS_A_CONTEXTE = frozenset({"ngor", "arafat", "castor", "gardien"})
_MOTS_CONTEXTE_LIEU = frozenset(
    {
        "a",
        "au",
        "aux",
        "en",
        "dans",
        "sur",
        "vers",
        "de",
        "du",
        "des",
        "pres",
        "quartier",
        "commune",
        "communes",
        "village",
        "cite",
        "route",
        "autoroute",
        "rue",
        "avenue",
        "boulevard",
        "plage",
        "port",
        "gare",
        "aeroport",
    }
)
_PREFIXES_ADMINISTRATIFS = (
    "commune de ",
    "commune du ",
    "commune de la ",
    "communaute rurale de ",
    "communaute urbaine de ",
)
def _normaliser_lieu(texte: str) -> str:
    """Normalise un nom de lieu : accents, ligatures, casse et séparateurs."""
    sans_accents = _normaliser(texte.translate(_LIGATURES))
    caracteres = [
        caractere if caractere.isalnum() else " "
        for caractere in sans_accents
    ]
    return " ".join("".join(caracteres).split())


_VILLES_HORS_REGION = tuple(
    _normaliser_lieu(ville)
    for ville in (
        "Thiès",
        "Mbour",
        "Saint-Louis",
        "Kaolack",
        "Touba",
        "Diourbel",
        "Kolda",
        "Ziguinchor",
        "Tambacounda",
        "Matam",
        "Louga",
        "Fatick",
        "Kédougou",
        "Sédhiou",
        "Joal",
        "Kaffrine",
        "Bignona",
        "Tivaouane",
        "Linguère",
        "Richard Toll",
        "Podor",
        "Bambey",
        "Mbacké",
        "Bruxelles",
        "Paris",
        "Abidjan",
        "Bamako",
        "Conakry",
        "Banjul",
        "Nouakchott",
        "Genève",
        "Londres",
        "Madrid",
        "Rome",
        "Berlin",
        "New York",
        "Washington",
        "Montréal",
        "Toronto",
        "Dubaï",
        "Casablanca",
        "Marrakech",
        "Rabat",
        "Tunis",
        "Alger",
        "Nairobi",
        "Lagos",
        "Accra",
        "Lomé",
        "Cotonou",
        "Bissau",
        "Praia",
        "Addis-Abeba",
    )
)


_MOTIF_VILLES_HORS_REGION = re.compile(
    rf"(?<!\w)(?:{'|'.join(re.escape(ville) for ville in _VILLES_HORS_REGION)})(?!\w)"
)


@dataclass(frozen=True)
class _CandidatLieu:
    est_commune: bool
    osm_id: int
    nom: str
    commune_id: int | None = None


@lru_cache(maxsize=1)
def _referentiel_lieux() -> tuple[
    dict[str, tuple[_CandidatLieu, ...]], dict[int, str], re.Pattern[str]
]:
    """Construit l'index des communes et quartiers à partir du snapshot OSM."""
    from osm_geography import charger_geographie  # noqa: PLC0415

    geographie = charger_geographie()
    communes_par_id = {
        commune.osm_id: commune.nom for commune in geographie.communes
    }
    alias: dict[str, list[_CandidatLieu]] = {}

    for commune in geographie.communes:
        candidat = _CandidatLieu(
            est_commune=True,
            osm_id=commune.osm_id,
            nom=commune.nom,
        )
        nom_complet = _normaliser_lieu(commune.nom)
        noms = {nom_complet}
        for prefixe in _PREFIXES_ADMINISTRATIFS:
            if nom_complet.startswith(prefixe):
                reste = nom_complet[len(prefixe):].strip()
                if reste:
                    noms.add(reste)
                break
        for nom in noms:
            if nom:
                alias.setdefault(nom, []).append(candidat)

    quartiers_deja_vus: set[tuple[str, int | None]] = set()
    for quartier in geographie.quartiers:
        nom = _normaliser_lieu(quartier.nom)
        if not nom or nom in _NOMS_COURANTS_REFUSES:
            continue
        cle = (nom, quartier.commune_id)
        if cle in quartiers_deja_vus:
            continue
        quartiers_deja_vus.add(cle)
        alias.setdefault(nom, []).append(
            _CandidatLieu(
                est_commune=False,
                osm_id=quartier.osm_id,
                nom=quartier.nom,
                commune_id=quartier.commune_id,
            )
        )

    alias_tries = sorted(alias, key=len, reverse=True)
    motif = re.compile(
        rf"(?<!\w)(?:{'|'.join(re.escape(nom) for nom in alias_tries)})(?!\w)"
    )
    index = {nom: tuple(candidats) for nom, candidats in alias.items()}
    return index, communes_par_id, motif


def _contient_ville_hors_region(
    texte_normalise: str, debut_fin_lieux: list[tuple[int, int]]
) -> bool:
    if not debut_fin_lieux:
        return _MOTIF_VILLES_HORS_REGION.search(texte_normalise) is not None
    caracteres = list(texte_normalise)
    for debut, fin in debut_fin_lieux:
        for position in range(debut, fin):
            caracteres[position] = " "
    texte_sans_lieux = "".join(caracteres)
    return _MOTIF_VILLES_HORS_REGION.search(texte_sans_lieux) is not None


def detecter_lieux(texte: str) -> tuple[str, str]:
    """Détecte une commune et un quartier OSM uniques, sinon Non renseigné."""
    texte_normalise = _normaliser_lieu(texte)
    if not texte_normalise:
        return NON_RENSEIGNE, NON_RENSEIGNE

    index, communes_par_id, motif = _referentiel_lieux()
    correspondances: list[tuple[_CandidatLieu, ...]] = []
    positions_lieux: list[tuple[int, int]] = []

    for correspondance in motif.finditer(texte_normalise):
        nom = correspondance.group(0)
        candidats = index.get(nom)
        if not candidats:
            continue
        if nom in _NOMS_A_CONTEXTE:
            contexte = texte_normalise[: correspondance.start()].split()[-3:]
            if not any(mot in _MOTS_CONTEXTE_LIEU for mot in contexte):
                continue
        correspondances.append(candidats)
        positions_lieux.append(correspondance.span())

    if _contient_ville_hors_region(texte_normalise, positions_lieux):
        return NON_RENSEIGNE, NON_RENSEIGNE
    if not correspondances:
        return NON_RENSEIGNE, NON_RENSEIGNE

    communes_impliquees: set[int | None] = set()
    quartiers: list[str] = []
    for candidats in correspondances:
        for candidat in candidats:
            if candidat.est_commune:
                communes_impliquees.add(candidat.osm_id)
            else:
                communes_impliquees.add(candidat.commune_id)
                if candidat.commune_id is not None:
                    quartiers.append(candidat.nom)

    if len(communes_impliquees) != 1:
        return NON_RENSEIGNE, NON_RENSEIGNE
    commune_id = next(iter(communes_impliquees))
    if commune_id is None or commune_id not in communes_par_id:
        return NON_RENSEIGNE, NON_RENSEIGNE

    quartiers_uniques = sorted(set(quartiers))
    if len(quartiers_uniques) > 1:
        return NON_RENSEIGNE, NON_RENSEIGNE
    commune = communes_par_id[commune_id]
    quartier = quartiers_uniques[0] if quartiers_uniques else NON_RENSEIGNE
    return commune, quartier


def _extraire_texte(description: str) -> str:
    extracteur = _ExtracteurTexte()
    extracteur.feed(description)
    return " ".join(" ".join(extracteur.parts).split())


def _date_iso(pub_date: str) -> str:
    if not pub_date:
        return ""
    try:
        date = parsedate_to_datetime(pub_date)
    except (TypeError, ValueError, OverflowError):
        return ""
    if date.tzinfo is None:
        date = date.replace(tzinfo=timezone.utc)
    return date.astimezone(timezone.utc).isoformat()


def _url_https_valide(url: str) -> bool:
    return url_https_publique(url)


_MOTIF_DOCTYPE_XML = re.compile(r"<!\s*(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)


def _texte_xml_pour_controle(xml_bytes: bytes) -> str:
    """Décode le XML pour inspecter tout le document, y compris UTF-16/UTF-32."""
    if xml_bytes.startswith((b"\x00\x00\xfe\xff", b"\xff\xfe\x00\x00")):
        return xml_bytes.decode("utf-32", errors="ignore")
    if xml_bytes.startswith((b"\xff\xfe", b"\xfe\xff")):
        return xml_bytes.decode("utf-16", errors="ignore")
    if xml_bytes.startswith(b"\x00\x00\x00<"):
        return xml_bytes.decode("utf-32-be", errors="ignore")
    if xml_bytes.startswith(b"<\x00\x00\x00"):
        return xml_bytes.decode("utf-32-le", errors="ignore")
    if xml_bytes.startswith(b"\x00<\x00?"):
        return xml_bytes.decode("utf-16-be", errors="ignore")
    if xml_bytes.startswith(b"<\x00?\x00"):
        return xml_bytes.decode("utf-16-le", errors="ignore")
    return xml_bytes.decode("utf-8", errors="ignore")


class _RedirectHTTPSPublicHandler(HTTPRedirectHandler):
    """Refuse toute redirection vers un schéma non HTTPS ou une cible privée."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not url_https_publique_reseau(newurl):
            raise URLError("Redirection refusée vers une URL non sécurisée.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_OPENER_HTTPS = build_opener(_RedirectHTTPSPublicHandler())


def _est_pertinent(titre: str, description: str) -> bool:
    titre_normalise = _normaliser(titre)
    texte_geographique = _normaliser(f"{titre} {description}")
    concerne_incident = any(
        motif.search(titre_normalise) for motif in MOTIFS_INCIDENTS
    ) or (
        MOTIF_VOLS_ANNULES.search(titre_normalise) is None
        and any(motif.search(titre_normalise) for motif in MOTIFS_VOL)
    )
    concerne_senegal = any(
        re.search(rf"\b{re.escape(lieu)}\b", texte_geographique)
        for lieu in LIEUX_SENEGAL
    )
    return concerne_incident and concerne_senegal


def analyser_flux(xml_bytes: bytes, source: str) -> list[ArticlePresse]:
    """Extrait uniquement les titres et liens pertinents, sans conserver le corps."""
    if _MOTIF_DOCTYPE_XML.search(_texte_xml_pour_controle(xml_bytes)):
        raise ET.ParseError("Déclaration DOCTYPE/ENTITY XML refusée.")
    racine = ET.fromstring(xml_bytes)
    articles: list[ArticlePresse] = []

    for element in racine.findall(".//item")[:NOMBRE_MAX_ARTICLES_PAR_FLUX]:
        titre = (element.findtext("title") or "").strip()
        url = (element.findtext("link") or "").strip()
        description = _extraire_texte(element.findtext("description") or "")
        if (
            not titre
            or not _url_https_valide(url)
            or not _est_pertinent(titre, description)
        ):
            continue

        categories = [
            (categorie.text or "").strip()
            for categorie in element.findall("category")
            if categorie.text
        ]
        nom_source = source
        if source == "APS" and any("aps-tv" in _normaliser(categorie) for categorie in categories):
            nom_source = "APS · APS-TV"
        elif any("television" in _normaliser(categorie) for categorie in categories):
            nom_source = f"{source} · Télévision"

        commune_detectee, quartier_detectee = detecter_lieux(
            f"{titre} {description}"
        )
        articles.append(
            {
                "title": titre,
                "url": url,
                "published_at": _date_iso(element.findtext("pubDate") or ""),
                "sources": [{"name": nom_source, "url": url}],
                "commune_detectee": commune_detectee,
                "quartier_detectee": quartier_detectee,
            }
        )
    return articles


def _lire_flux(source: str, url: str) -> tuple[str, list[ArticlePresse], str | None]:
    if not url_https_publique_reseau(url):
        return source, [], "URL de flux non sécurisée."
    requete = Request(
        url,
        headers={
            "User-Agent": "CrimeScope/1.0 (veille de titres RSS; contact: local app)",
            "Accept": "application/rss+xml, application/xml, text/xml",
        },
    )
    try:
        with _OPENER_HTTPS.open(requete, timeout=7) as reponse:
            contenu = reponse.read(TAILLE_MAX_FLUX + 1)
        if len(contenu) > TAILLE_MAX_FLUX:
            return source, [], "Le flux dépasse la taille maximale autorisée."
        return source, analyser_flux(contenu, source), None
    except HTTPError as exc:
        return source, [], f"Le flux a répondu avec le code HTTP {exc.code}."
    except (URLError, TimeoutError, OSError):
        return source, [], "Connexion au flux impossible."
    except ET.ParseError:
        return source, [], "Le flux n’est pas un document RSS/XML valide."


def collecter_veille() -> tuple[list[ArticlePresse], dict[str, str]]:
    """Récupère les flux indépendamment et fusionne les titres identiques."""
    resultats: dict[str, tuple[list[ArticlePresse], str | None]] = {}
    with ThreadPoolExecutor(max_workers=len(FLUX)) as pool:
        travaux = {
            pool.submit(_lire_flux, source, url): source for source, url in FLUX
        }
        for travail in as_completed(travaux):
            source, articles, erreur = travail.result()
            resultats[source] = (articles, erreur)

    articles_fusionnes: dict[str, ArticlePresse] = {}
    erreurs: dict[str, str] = {}
    for source, _ in FLUX:
        articles, erreur = resultats[source]
        if erreur:
            erreurs[source] = erreur
        for article in articles:
            cle = " ".join(_normaliser(article["title"]).split())
            existant = articles_fusionnes.get(cle)
            if existant is None:
                articles_fusionnes[cle] = article
            else:
                existant["sources"].extend(article["sources"])
                if article["published_at"] > existant["published_at"]:
                    existant["published_at"] = article["published_at"]

    articles = sorted(
        articles_fusionnes.values(),
        key=lambda article: article["published_at"],
        reverse=True,
    )
    return articles, erreurs


def executer_veille_arriere_plan(
    db_path=None,
) -> tuple[int, int, dict[str, str]]:
    """Collecte les flux RSS et archive les nouveaux titres en base SQLite."""
    from database import DEFAULT_DB_PATH, enregistrer_veille  # noqa: PLC0415

    cible = DEFAULT_DB_PATH if db_path is None else db_path
    articles, erreurs = collecter_veille()
    inseres = enregistrer_veille(articles, db_path=cible)
    return len(articles), inseres, erreurs


if __name__ == "__main__":
    total_articles, nouveaux, erreurs_flux = executer_veille_arriere_plan()
    print(
        f"Veille terminée : {total_articles} titre(s) collecté(s), "
        f"{nouveaux} nouveau(x), {len(erreurs_flux)} erreur(s)."
    )
    for nom_source, detail in erreurs_flux.items():
        print(f"- {nom_source} : {detail}")
    try:
        from database import exporter_veille_json  # noqa: PLC0415

        exportes = exporter_veille_json()
        print(f"Instantané JSON : {exportes} titre(s) exporté(s).")
    except Exception as exc:  # pragma: no cover - dépend du système de fichiers
        print(f"Impossible d'exporter l'instantané JSON : {exc}")

