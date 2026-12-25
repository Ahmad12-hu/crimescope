"""Module 4 - Visualiser (src/visualization.py).

Produit :
  - 3 graphiques PNG (matplotlib, sans GUI) : barres par type, par quartier,
    par heure locale ;
  - une carte interactive HTML autonome (Leaflet + fond OSM désaturé) :
      * marqueurs AGRÉGÉS en clusters (au lieu de 500 marqueurs bruts) ;
      * couleur par type d'incident et clusters bleu/ambre/rouge ;
      * cercles de zone des quartiers (importés du générateur, pas recopiés) ;
      * légende et popups avec le détail de chaque point.

Les couleurs et les zones sont importées du module de génération afin d'avoir
une seule source de vérité.
"""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
from urllib.parse import quote

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent

COULEURS_TYPE = {
    "vol": "#e6194b",
    "agression": "#f58231",
    "cambriolage": "#911eb4",
    "accident": "#3cb44b",
    "vandalisme": "#4363d8",
    "trafic": "#f032e6",
}


def _charger_generateur():
    """Importe data/generate_data.py pour récupérer QUARTIERS et la conversion
    mètres -> lat/lon (source unique de vérité)."""
    path = ROOT / "data" / "generate_data.py"
    spec = importlib.util.spec_from_file_location("generate_data", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _zones_depuis_generateur():
    mod = _charger_generateur()
    zones = []
    for nom, q in mod.QUARTIERS.items():
        lat, lon = mod._to_latlon(q["dx"], q["dy"])
        zones.append((nom, round(lat, 6), round(lon, 6), int(q["rayon"])))
    return zones, mod.CENTER_LAT, mod.CENTER_LON


def _barres(items: list[tuple[str, int]], titre: str, xlabel: str,
            sortie: Path, couleur_par_libelle: bool = False,
            rotation: int = 30):
    """Dessine un graphique en barres et le sauvegarde en PNG."""
    if not items:
        fig, ax = plt.subplots(figsize=(8, 4))
        ax.text(0.5, 0.5, "Aucune donnée", ha="center", va="center")
        ax.set_title(titre)
        fig.savefig(sortie, dpi=130, bbox_inches="tight")
        plt.close(fig)
        return sortie
    libelles = [k for k, _ in items]
    valeurs = [v for _, v in items]
    couleurs = ([COULEURS_TYPE.get(k, "#888888") for k in libelles]
                if couleur_par_libelle else ["#4c72b0"] * len(libelles))
    largeur = 10 if len(libelles) > 12 else len(libelles) * 0.9 + 2
    fig, ax = plt.subplots(figsize=(largeur, 4.5))
    ax.bar(libelles, valeurs, color=couleurs, edgecolor="black", linewidth=0.4)
    ax.set_title(titre, fontsize=13)
    ax.set_xlabel(xlabel)
    ax.set_ylabel("Nombre d'incidents")
    ax.tick_params(axis="x", rotation=rotation)
    ax.grid(axis="y", linestyle="--", alpha=0.4)
    for i, v in enumerate(valeurs):
        ax.text(i, v, str(v), ha="center", va="bottom", fontsize=8)
    fig.tight_layout()
    fig.savefig(sortie, dpi=130, bbox_inches="tight")
    plt.close(fig)
    return sortie


def graphique_barres(compteur, titre: str, sortie: Path, xlabel: str = "",
                     couleur_par_libelle: bool = False, rotation: int = 30):
    """`compteur` peut être une liste [(libelle, n)] ou un dict."""
    if isinstance(compteur, dict):
        items = sorted(compteur.items(), key=lambda kv: (-kv[1], kv[0]))
    else:
        items = list(compteur)
    return _barres(items, titre, xlabel, Path(sortie),
                   couleur_par_libelle=couleur_par_libelle, rotation=rotation)


def graphiques(stats: dict, dossier: Path, tz: str = "Africa/Dakar") -> list[Path]:
    dossier = Path(dossier)
    dossier.mkdir(parents=True, exist_ok=True)
    chemins = []
    chemins.append(graphique_barres(
        stats["par_type"], "Incidents par type", dossier / "par_type.png",
        xlabel="Type d'incident", couleur_par_libelle=True, rotation=20))
    chemins.append(graphique_barres(
        stats["par_quartier"], "Incidents par quartier", dossier / "par_quartier.png",
        xlabel="Quartier", rotation=20))
    chemins.append(graphique_barres(
        stats["par_heure"], f"Incidents par heure locale ({tz})",
        dossier / "par_heure.png", xlabel="Heure", rotation=45))
    return chemins


def carte(donnees: pd.DataFrame, sortie: Path) -> Path:
    """Génère une carte avec tuiles OSM locales ou fond CARTO si une clé existe."""
    sortie = Path(sortie)
    zones, centre_lat, centre_lon = _zones_depuis_generateur()
    if not donnees.empty:
        centre_lat = float(donnees["latitude"].mean())
        centre_lon = float(donnees["longitude"].mean())
    pts = []
    for _, r in donnees.iterrows():
        pts.append({
            "lat": round(float(r["latitude"]), 6),
            "lon": round(float(r["longitude"]), 6),
            "type": str(r["type"]),
            "quartier": str(r["quartier"]),
            "date": str(r["date"]),
        })
    data_json = json.dumps(pts, ensure_ascii=False)
    couleurs_json = json.dumps(COULEURS_TYPE, ensure_ascii=False)
    zones_json = json.dumps(zones, ensure_ascii=False)
    basemap_api_key = os.getenv("CARTO_BASEMAP_API_KEY", "").strip()
    if basemap_api_key:
        tile_url = (
            "https://{s}.basemaps.cartocdn.com/dark_all/"
            "{z}/{x}/{y}{r}.png?key="
            f"{quote(basemap_api_key, safe='')}"
        )
        tile_options = {
            "subdomains": "abcd",
            "maxZoom": 20,
            "attribution": "&copy; OpenStreetMap contributors &copy; CARTO",
        }
    else:
        tile_url = "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
        tile_options = {
            "maxZoom": 19,
            "className": "dark-map-tiles",
            "attribution": "&copy; OpenStreetMap contributors",
        }
    tile_url_json = json.dumps(tile_url)
    tile_options_json = json.dumps(tile_options)

    html = f"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Carte des incidents — Dakar</title>
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
<link rel="stylesheet" href="https://unpkg.com/leaflet.markercluster@1.5.3/dist/MarkerCluster.css" />
<link rel="stylesheet" href="https://unpkg.com/leaflet.markercluster@1.5.3/dist/MarkerCluster.Default.css" />
<style>
  html, body, #map {{ height: 100%; margin: 0; padding: 0; }}
  body {{ background: #0b1220; }}
  #map {{ box-sizing: border-box; border: 1px solid rgba(148, 163, 184, .16);
          border-radius: 12px; overflow: hidden; }}
  .dark-map-tiles {{ filter: grayscale(1) invert(1) brightness(.78) contrast(.92); }}
  .legende {{ background: rgba(15, 23, 42, .94); color: #e2e8f0; padding: 9px 12px;
              border: 1px solid rgba(148, 163, 184, .2); border-radius: 8px;
              font: 12px/1.5 system-ui, sans-serif; box-shadow: 0 4px 16px rgba(0,0,0,.35); }}
  .legende span {{ display:inline-block; width:11px; height:11px; border-radius:50%;
                   margin-right:6px; vertical-align:middle; }}
  .crime-cluster {{ display: grid; place-items: center; background: transparent; border: 0; }}
  .crime-cluster span {{ display: grid; width: 38px; height: 38px; place-items: center;
                         box-sizing: border-box; border: 2px solid rgba(255,255,255,.92);
                         border-radius: 50%; color: #fff; font: 700 12px/1 system-ui, sans-serif;
                         text-shadow: 0 1px 2px rgba(0,0,0,.45);
                         box-shadow: 0 4px 12px rgba(0,0,0,.4); }}
  .crime-cluster--blue span {{ background: #2563eb; }}
  .crime-cluster--amber span {{ background: #d97706; }}
  .crime-cluster--red span {{ background: #dc2626; }}
  .leaflet-popup-content-wrapper, .leaflet-popup-tip {{ background: #0f172a; color: #e2e8f0; }}
  .leaflet-popup-content-wrapper {{ border: 1px solid rgba(148, 163, 184, .2); }}
  .leaflet-popup-close-button {{ color: #cbd5e1 !important; }}
</style>
</head>
<body>
<div id="map"></div>
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script src="https://unpkg.com/leaflet.markercluster@1.5.3/dist/leaflet.markercluster.js"></script>
<script>
const POINTS = {data_json};
const COULEURS = {couleurs_json};
const ZONES = {zones_json};
const map = L.map('map').setView([{centre_lat}, {centre_lon}], 14);
L.tileLayer({tile_url_json}, {tile_options_json}).addTo(map);

// Cercles de zone par quartier (rayon approximatif en mètres)
ZONES.forEach(([nom, lat, lon, rayon]) => {{
  L.circle([lat, lon], {{radius: rayon, color: '#94a3b8', weight: 1, opacity: 0.65,
    dashArray: '4 4', fillColor: '#64748b', fillOpacity: 0.08}}).addTo(map).bindPopup(nom);
}});

const clusters = L.markerClusterGroup({{
  maxClusterRadius: 45,
  iconCreateFunction: cluster => {{
    const count = cluster.getChildCount();
    const tone = count < 10 ? 'blue' : count < 35 ? 'amber' : 'red';
    return L.divIcon({{
      html: `<span>${{count}}</span>`,
      className: `crime-cluster crime-cluster--${{tone}}`,
      iconSize: [40, 40]
    }});
  }}
}});
POINTS.forEach(p => {{
  const c = COULEURS[p.type] || '#777';
  const m = L.circleMarker([p.lat, p.lon], {{radius: 5, color: '#fff', weight: 1,
    fillColor: c, fillOpacity: 0.85}});
  m.bindPopup(`<b>${{p.type}}</b><br>${{p.quartier}}<br>${{p.date}}`);
  clusters.addLayer(m);
}});
clusters.addTo(map);

const leg = L.control({{ position: 'bottomright' }});
leg.onAdd = function () {{
  const div = L.DomUtil.create('div', 'legende');
  div.innerHTML = '<b>Type d\\'incident</b><br>' + Object.entries(COULEURS)
    .map(([k, v]) => `<span style="background:${{v}}"></span>${{k}}`).join('<br>');
  return div;
}};
leg.addTo(map);
</script>
</body>
</html>"""
    sortie.write_text(html, encoding="utf-8")
    return sortie


def visualiser(donnees: pd.DataFrame, stats: dict, dossier: Path,
               tz: str = "Africa/Dakar"):
    """Retourne (images, chemin_carte) et écrit les fichiers dans `dossier`."""
    dossier = Path(dossier)
    images = graphiques(stats, dossier, tz=tz)
    chemin_carte = carte(donnees, dossier / "carte.html")
    return images, chemin_carte


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from cleaning import nettoyer
    from analysis import analyser
    df = nettoyer(sys.argv[1] if len(sys.argv) > 1 else "data/incidents.csv")
    imgs, carte_path = visualiser(df, analyser(df), Path("output"))
    print("Images:", [str(p) for p in imgs], "Carte:", carte_path)
