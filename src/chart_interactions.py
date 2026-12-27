"""Lecture des sélections ECharts et application aux filtres du tableau de bord."""
from __future__ import annotations

from collections.abc import Mapping, MutableMapping, Sequence
from typing import Any


def _champ(objet: Any, nom: str, defaut: Any) -> Any:
    if objet is None:
        return defaut
    if isinstance(objet, Mapping):
        return objet.get(nom, defaut)
    return getattr(objet, nom, defaut)


def indices_selectionnes(etat: Any) -> list[int]:
    """Extrait les indices de données sélectionnés depuis un état ECharts."""
    selection = _champ(etat, "selection", {})
    groupes = _champ(selection, "selected", [])
    indices: list[int] = []
    for groupe in groupes or []:
        for index in _champ(groupe, "data_indices", []) or []:
            if isinstance(index, int) and index not in indices:
                indices.append(index)
    return indices


def valeurs_selectionnees(etat: Any, libelles: Sequence[str]) -> list[str]:
    """Convertit les indices sélectionnés en libellés valides du graphique."""
    return [
        libelles[index]
        for index in indices_selectionnes(etat)
        if 0 <= index < len(libelles)
    ]


def appliquer_selection_filtre(
    etat: Any,
    libelles: Sequence[str],
    session_state: MutableMapping[str, Any],
    cle_filtre: str,
) -> None:
    """Filtre selon les barres sélectionnées, ou retire le filtre au second clic."""
    valeurs = valeurs_selectionnees(etat, libelles)
    actuelles = list(session_state.get(cle_filtre, []))
    session_state[cle_filtre] = [] if valeurs == actuelles else valeurs
