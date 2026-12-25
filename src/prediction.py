"""Estimations de démonstration à partir des incidents fictifs."""
from __future__ import annotations

import pandas as pd


def prevoir_par_creneau(
    donnees: pd.DataFrame, tz: str = "Africa/Dakar"
) -> list[tuple[str, float]]:
    """Projette la fréquence moyenne observée par créneau de 4 h sur une journée."""
    creneaux = [
        (f"{debut:02d}–{debut + 4:02d} h", debut)
        for debut in range(0, 24, 4)
    ]
    if donnees.empty:
        return [(libelle, 0.0) for libelle, _ in creneaux]

    dates = pd.to_datetime(donnees["date"], utc=True).dt.tz_convert(tz)
    premiere_journee = dates.dt.normalize().min()
    derniere_journee = dates.dt.normalize().max()
    jours_observes = max((derniere_journee - premiere_journee).days + 1, 1)
    heures = dates.dt.hour

    return [
        (
            libelle,
            round(
                float(((heures >= debut) & (heures < debut + 4)).sum())
                / jours_observes,
                3,
            ),
        )
        for libelle, debut in creneaux
    ]
