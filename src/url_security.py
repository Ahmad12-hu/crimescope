"""Utilitaires partagés de validation d'URL HTTPS publiques et de champs CSV."""
from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlsplit

_PREFIXES_FORMULE = ("=", "+", "-", "@", "\t", "\r")
_SUFFIXES_INTERNES = (".local", ".localhost", ".internal", ".arpa")


def contient_caracteres_controle(valeur: object) -> bool:
    """Retourne True si la chaîne contient des caractères de contrôle ASCII."""
    texte = str(valeur or "")
    return any(ord(caractere) < 32 or ord(caractere) == 127 for caractere in texte)


def contient_formule_tableur(valeur: object) -> bool:
    """Détecte les préfixes d'injection de formule tableur (CSV injection)."""
    texte = str(valeur or "").lstrip(" ")
    return bool(texte) and texte[0] in _PREFIXES_FORMULE


def url_https_publique(url: str) -> bool:
    """Vérifie qu'une URL est HTTPS, sans identifiants ni hôte local/privé."""
    if not url or any(caractere.isspace() for caractere in url):
        return False
    if contient_caracteres_controle(url):
        return False
    try:
        morceaux = urlsplit(url)
    except ValueError:
        return False

    if morceaux.scheme.lower() != "https":
        return False
    if morceaux.username is not None or morceaux.password is not None:
        return False

    hote = (morceaux.hostname or "").strip().rstrip(".").lower()
    if not hote or hote == "localhost" or any(
        hote.endswith(suffixe) for suffixe in _SUFFIXES_INTERNES
    ):
        return False

    # Refuse les adresses IP littérales (IPv4/IPv6, privées, loopback, métadonnées)
    # ainsi que les formes IPv4 raccourcies ou numériques.
    try:
        ipaddress.ip_address(hote)
        return False
    except ValueError:
        pass
    try:
        socket.inet_aton(hote)
        return False
    except OSError:
        pass

    labels = hote.split(".")
    if len(labels) < 2 or any(not label for label in labels):
        return False
    if labels[-1].isdigit():
        return False
    return True
