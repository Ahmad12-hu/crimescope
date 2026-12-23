"""Module de calcul de proximité : distance haversine et comptage d'incidents
près d'écoles et de marchés.

- Distance haversine entre deux points (lat, lon).
- Compter les incidents à moins de `rayon` mètres d'une catégorie de POI (école/marché).
- Chaque incident n'est compté qu'une seule fois par catégorie.
- Si la liste des POI est vide ou manquante, renvoie 0 sans planter.
"""

from __future__ import annotations

import math
from typing import Tuple


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distance haversine en kilomètres entre deux points sur Terre.

    Paramètres
    ----------
    lat1, lon1 : coordinates du premier point en décimales.
    lat2, lon2 : coordinates du second point en décimales.

    Retourne
    --------
    Distance en km.
    """
    R = 6371.0  # rayon moyen de la Terre en km
    φ1, φ2 = math.radians(lat1), math.radians(lat2)
    Δφ = math.radians(lat2 - lat1)
    Δλ = math.radians(lon2 - lon1)

    a = math.sin(Δφ / 2) ** 2 + math.cos(φ1) * math.cos(φ2) * math.sin(Δλ / 2) ** 2
    c = 2 * math.asin(math.sqrt(a))

    return R * c


def compter_proximite(
    incidents: list[tuple[float, float]],
    pois: list[tuple[float, float]],
    rayon_m: float = 300.0,
) -> int:
    """Compte le nombre d'incidents à moins de `rayon_m` mètres d'un POI.

    Chaque incident n'est compté qu'une seule fois par catégorie (on s'arrête
    dès qu'on en trouve un suffisamment proche).

    Paramètres
    ----------
    incidents : liste de (latitude, longitude) des incidents.
    pois : liste de (latitude, longitude) des points d'intérêt (écoles ou marchés).
    rayon_m : rayon de recherche en mètres (par défaut 300).

    Retourne
    --------
    Nombre d'incidents dans le rayon.
    """
    if not incidents or not pois:
        return 0

    rayon_km = rayon_m / 1000.0
    compteur = 0

    for lat_i, lon_i in incidents:
        for lat_p, lon_p in pois:
            if haversine_km(lat_i, lon_i, lat_p, lon_p) <= rayon_km:
                compteur += 1
                break  # cet incident est déjà compté pour cette catégorie

    return compteur