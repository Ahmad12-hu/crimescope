"""Module 4 - Visualiser (src/visualization.py).

Produit :
  - 3 graphiques PNG (matplotlib, sans GUI) : barres par type, par quartier,
    par heure locale ;
  - une carte interactive HTML autonome (Leaflet + fond OSM) :
      * limites des communes et contour régional découpés sur la terre ferme ;
      * total par département en vue dézoomée, par commune au zoom intermédiaire ;
      * points individuels d'incidents affichés uniquement au zoom rapproché ;
      * mise en page mobile compacte sous 600 px (recherche en haut, légende repliée).
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
from shapely.geometry import mapping  # noqa: E402
from shapely.ops import unary_union  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from coastline import charger_masque_terre, extraire_polygones  # noqa: E402
from osm_geography import (  # noqa: E402
    Geographie,
    charger_geographie,
    commune_contenant,
    zone_geojson,
)
from url_security import url_https_publique  # noqa: E402

COULEURS_TYPE = {
    "vol": "#E69F00",
    "agression": "#D55E00",
    "cambriolage": "#CC79A7",
    "accident": "#009E73",
    "vandalisme": "#56B4E9",
    "trafic": "#E8C547",
    "incendie": "#FF6B6B",
}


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
    couleurs = (
        [COULEURS_TYPE.get(k, "#94A3B8") for k in libelles]
        if couleur_par_libelle else ["#2563EB"] * len(libelles)
    )
    largeur = 10 if len(libelles) > 12 else len(libelles) * 0.9 + 2
    fig, ax = plt.subplots(figsize=(largeur, 4.5))
    ax.bar(libelles, valeurs, color=couleurs, edgecolor="#0F172A", linewidth=0.4)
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


def carte(
    donnees: pd.DataFrame,
    sortie: Path,
    *,
    geographie: Geographie | None = None,
    fond: str = "Clair",
    afficher_points: bool = True,
    afficher_remplissage: bool = True,
    fictif: bool = True,
) -> Path:
    """Génère la carte Leaflet à partir des limites du snapshot OSM local."""
    sortie = Path(sortie)
    geographie = geographie or charger_geographie()
    if fond not in {"Sombre", "Clair"}:
        raise ValueError("Le fond doit être « Sombre » ou « Clair ».")
    qualificatif_incidents = "fictif(s)" if fictif else "réel(s)"
    titre_carte = (
        "Carte des incidents fictifs — région de Dakar"
        if fictif
        else "Carte des incidents réels — région de Dakar"
    )

    masque_terre = charger_masque_terre()
    communes_geojson = zone_geojson(geographie.communes)
    limite_region = extraire_polygones(
        unary_union(
            [departement.geometry for departement in geographie.departements]
        ).intersection(masque_terre)
    )
    region_geojson = {
        "type": "Feature",
        "properties": {"name": "Région de Dakar"},
        "geometry": mapping(limite_region),
    }
    quartiers_labels = []
    communes_par_id = {
        commune.osm_id: commune for commune in geographie.communes
    }
    for quartier in geographie.quartiers:
        point = quartier.label_point
        quartiers_labels.append(
            {
                "name": quartier.nom,
                "lat": round(point.y, 6),
                "lon": round(point.x, 6),
                "bounds": (
                    [round(float(coord), 6) for coord in quartier.geometry.bounds]
                    if quartier.geometry.geom_type in {"Polygon", "MultiPolygon"}
                    else None
                ),
                "commune": (
                    communes_par_id[quartier.commune_id].nom
                    if quartier.commune_id in communes_par_id
                    else ""
                ),
            }
        )

    comptes_communes = {commune.nom: 0 for commune in geographie.communes}
    comptes_departements = {
        departement.nom: 0 for departement in geographie.departements
    }
    points = []
    for ligne in donnees.itertuples(index=False):
        lat, lon = float(ligne.latitude), float(ligne.longitude)
        if not (math.isfinite(lat) and math.isfinite(lon)):
            continue
        if hasattr(ligne, "commune"):
            nom_commune = str(ligne.commune)
        else:
            commune = commune_contenant(lat, lon, geographie)
            nom_commune = commune.nom if commune is not None else ""
        if nom_commune in comptes_communes:
            comptes_communes[nom_commune] += 1
        lien = str(getattr(ligne, "lien", "") or "")
        points.append(
            {
                "lat": round(lat, 6),
                "lon": round(lon, 6),
                "type": str(ligne.type),
                "quartier": str(ligne.quartier),
                "date": str(getattr(ligne, "date_evenement", ligne.date)),
                "statut": str(getattr(ligne, "statut", "") or ""),
                "source": str(getattr(ligne, "source", "") or ""),
                "lien": lien,
                "lien_valide": url_https_publique(lien),
            }
        )

    maximum = max(comptes_communes.values(), default=0)
    communes_par_osm_id = {
        commune.osm_id: commune for commune in geographie.communes
    }
    departements_par_osm_id = {
        departement.osm_id: departement for departement in geographie.departements
    }
    for feature in communes_geojson["features"]:
        compte = comptes_communes.get(feature["properties"]["name"], 0)
        feature["properties"]["count"] = compte
        commune = communes_par_osm_id[feature["properties"]["osm_id"]]
        departement = departements_par_osm_id[commune.departement_id]
        comptes_departements[departement.nom] += compte
        feature["properties"]["departement"] = departement.nom
        point_label = commune.label_point
        feature["properties"]["label_lat"] = round(point_label.y, 6)
        feature["properties"]["label_lon"] = round(point_label.x, 6)

    departements_labels = [
        {
            "name": departement.nom.removeprefix("Département de "),
            "full_name": departement.nom,
            "count": comptes_departements.get(departement.nom, 0),
            "lat": round(departement.label_point.y, 6),
            "lon": round(departement.label_point.x, 6),
        }
        for departement in geographie.departements
    ]
    maximum_departement = max(comptes_departements.values(), default=0)

    def script_json(value: object) -> str:
        return (
            json.dumps(value, ensure_ascii=False)
            .replace("<", "\\u003c")
            .replace(">", "\\u003e")
            .replace("&", "\\u0026")
        )

    communes_json = script_json(communes_geojson)
    departements_json = script_json(departements_labels)
    region_json = script_json(region_geojson)
    quartiers_json = script_json(quartiers_labels)
    points_json = script_json(points)
    couleurs_json = script_json(COULEURS_TYPE)
    maximum_json = json.dumps(maximum)
    maximum_dept_json = json.dumps(maximum_departement)
    points_visible_json = json.dumps(afficher_points)
    remplissage_visible_json = json.dumps(afficher_remplissage)
    fond_json = json.dumps(fond, ensure_ascii=False)
    attribution = "&copy; OpenStreetMap contributors"
    tuiles_osm = "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
    tuiles_osm_json = json.dumps(tuiles_osm)
    options_osm_json = json.dumps({"maxZoom": 19})
    attribution_json = json.dumps(attribution)

    html = f"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{titre_carte}</title>
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"
      integrity="sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY=" crossorigin="" />
<style>
  html, body, #map {{ height: 100%; margin: 0; padding: 0; }}
  body {{ background: #f8fafc; }}
  #map {{ box-sizing: border-box; border: 1px solid rgba(148, 163, 184, .16);
          border-radius: 12px; overflow: hidden; }}
  .dark-map-tiles {{ filter: grayscale(1) invert(1) brightness(.78) contrast(.92); }}
  .legende {{ background: rgba(15, 23, 42, .94); color: #e2e8f0; padding: 9px 12px;
              border: 1px solid rgba(148, 163, 184, .2); border-radius: 8px;
              font: 12px/1.5 system-ui, sans-serif; box-shadow: 0 4px 16px rgba(0,0,0,.35); }}
  .legende-toggle {{ display: none; }}
  .legende-contenu span {{ display:inline-block; width:11px; height:11px; border-radius:50%;
                           margin-right:6px; vertical-align:middle; }}
  .zone-total {{ display: grid; place-items: center; background: transparent; border: 0; }}
  .zone-total span {{ display: inline-flex; align-items: center; justify-content: center;
                      min-width: 20px; height: 18px; padding: 0 5px;
                      box-sizing: border-box; border: 1.5px solid rgba(255,255,255,.92);
                      border-radius: 6px; color: #fff; font: 700 10px/1 system-ui, sans-serif;
                      text-shadow: 0 1px 2px rgba(0,0,0,.45);
                      box-shadow: 0 2px 6px rgba(0,0,0,.32); }}
  .zone-total--dept span {{ min-width: 24px; height: 20px; padding: 0 6px;
                            font-size: 11px; border-radius: 999px; }}
  .quartier-label {{ color: #1e293b; font: 600 11px/1.2 system-ui, sans-serif;
    text-shadow: 0 1px 3px #fff, 1px 0 3px #fff, 0 -1px 3px #fff,
      -1px 0 3px #fff; white-space: nowrap; }}
  .leaflet-popup-content-wrapper, .leaflet-popup-tip {{ background: #0f172a; color: #e2e8f0; }}
  .leaflet-popup-content-wrapper {{ border: 1px solid rgba(148, 163, 184, .2); }}
  .leaflet-popup-close-button {{ color: #cbd5e1 !important; }}
  .map-search {{ width: min(320px, calc(100vw - 90px)); padding: 10px;
    border: 1px solid #cbd5e1; border-radius: 10px; background: rgba(255,255,255,.97);
    box-shadow: 0 2px 10px rgba(15,23,42,.18); color: #0f172a;
    font: 13px/1.4 system-ui, sans-serif; }}
  .map-search form {{ display: flex; gap: 6px; }}
  .map-search label {{ position: absolute; width: 1px; height: 1px; padding: 0;
    margin: -1px; overflow: hidden; clip: rect(0,0,0,0); white-space: nowrap;
    border: 0; }}
  .map-search input {{ flex: 1 1 auto; min-width: 0; padding: 8px;
    border: 1px solid #94a3b8; border-radius: 6px; color: #0f172a;
    font: inherit; }}
  .map-search button {{ padding: 8px 10px; border: 0; border-radius: 6px;
    background: #1d4ed8; color: #fff; cursor: pointer; font: 600 12px system-ui, sans-serif; }}
  .map-search button:focus-visible, .map-search input:focus-visible,
  .fullscreen-control:focus-visible {{ outline: 3px solid #f59e0b; outline-offset: 2px; }}
  .map-search-status {{ min-height: 1.4em; margin-top: 5px; }}
  .fullscreen-control {{ padding: 8px 10px; border: 1px solid #cbd5e1;
    border-radius: 6px; background: #fff; color: #0f172a; cursor: pointer;
    font: 600 12px system-ui, sans-serif; box-shadow: 0 1px 5px rgba(15,23,42,.2); }}
  #map:fullscreen {{ width: 100vw; height: 100vh; border: 0; border-radius: 0; }}
  @media (max-width: 600px) {{
    .leaflet-top.leaflet-left {{
      right: 0;
      display: flex;
      flex-direction: column;
      align-items: flex-start;
      pointer-events: none;
    }}
    .leaflet-top.leaflet-left .leaflet-control {{ pointer-events: auto; }}
    .map-search {{
      order: -1;
      width: calc(100% - 16px);
      margin: 8px 8px 0 8px !important;
      padding: 5px 7px;
      box-sizing: border-box;
      border-radius: 8px;
    }}
    .map-search form {{ flex-wrap: nowrap; gap: 5px; align-items: center; }}
    .map-search input {{ padding: 5px 8px; font-size: 12px; height: 30px; box-sizing: border-box; }}
    .map-search button {{
      padding: 5px 9px;
      font-size: 11px;
      height: 30px;
      white-space: nowrap;
      flex-shrink: 0;
    }}
    .map-search-status {{ min-height: 0; margin-top: 4px; font-size: 11px; }}
    .map-search-status:empty {{ display: none; margin-top: 0; }}
    .leaflet-top.leaflet-left .leaflet-control-zoom {{ margin: 6px 0 0 8px !important; }}
    .leaflet-control-zoom a {{
      width: 28px !important;
      height: 28px !important;
      line-height: 28px !important;
      font-size: 16px !important;
    }}
    .leaflet-top.leaflet-right {{
      top: 48px !important;
      display: flex;
      flex-direction: row-reverse;
      align-items: flex-start;
      gap: 6px;
      padding-right: 8px;
    }}
    .leaflet-top.leaflet-right .leaflet-control {{ margin: 6px 0 0 0 !important; }}
    .fullscreen-control {{ padding: 6px 8px; font-size: 11px; }}
    .leaflet-control-layers-toggle {{
      width: 32px !important;
      height: 32px !important;
      background-size: 18px 18px !important;
    }}
    .zone-total span {{ min-width: 18px; height: 16px; padding: 0 4px; font-size: 9px; }}
    .zone-total--dept span {{ min-width: 22px; height: 18px; padding: 0 5px; font-size: 10px; }}
    .legende {{
      padding: 0;
      background: transparent;
      border: 0;
      box-shadow: none;
      display: flex;
      flex-direction: column;
      align-items: flex-end;
      gap: 6px;
    }}
    .legende-toggle {{
      display: inline-flex;
      align-items: center;
      padding: 6px 10px;
      border: 1px solid rgba(148, 163, 184, .35);
      border-radius: 8px;
      background: rgba(15, 23, 42, .94);
      color: #e2e8f0;
      cursor: pointer;
      font: 600 11px/1 system-ui, sans-serif;
      box-shadow: 0 2px 8px rgba(0,0,0,.35);
    }}
    .legende-toggle:focus-visible {{ outline: 3px solid #f59e0b; outline-offset: 2px; }}
    .legende-contenu {{
      display: none;
      background: rgba(15, 23, 42, .95);
      color: #e2e8f0;
      padding: 8px 10px;
      border: 1px solid rgba(148, 163, 184, .25);
      border-radius: 8px;
      font: 11px/1.4 system-ui, sans-serif;
      box-shadow: 0 4px 16px rgba(0,0,0,.4);
      max-height: 46vh;
      overflow-y: auto;
    }}
    .legende.is-open .legende-contenu {{ display: block; }}
    .leaflet-control-attribution {{
      font-size: 9px !important;
      max-width: 58vw;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }}
  }}
</style>
</head>
<body>
<div id="map"></div>
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"
        integrity="sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=" crossorigin=""></script>
<script>
const COMMUNES = {communes_json};
const DEPARTEMENTS = {departements_json};
const REGION = {region_json};
const QUARTIERS = {quartiers_json};
const POINTS = {points_json};
const COULEURS = {couleurs_json};
const MAXIMUM = {maximum_json};
const MAXIMUM_DEPT = {maximum_dept_json};
const AFFICHER_POINTS = {points_visible_json};
const AFFICHER_REMPLISSAGE = {remplissage_visible_json};
const FOND_INITIAL = {fond_json};
const map = L.map('map', {{ preferCanvas: true }});
const attribution = {attribution_json};
const tiles = {{
  'Sombre': L.tileLayer({tuiles_osm_json},
    {{ ...{options_osm_json}, className: 'dark-map-tiles', attribution }}),
  'Clair': L.tileLayer({tuiles_osm_json},
    {{ ...{options_osm_json}, attribution }})
}};
tiles[FOND_INITIAL].addTo(map);
L.control.layers(tiles, null, {{ position: 'topright' }}).addTo(map);

function echapper(texte) {{
  return String(texte ?? '').replace(/[&<>"']/g, caractere => ({{
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  }})[caractere]);
}}
function couleurZone(nombre, maxRef) {{
  if (!nombre) return '#64748b';
  const ratio = nombre / Math.max(maxRef, 1);
  return ratio <= 0.33 ? '#2563eb' : ratio <= 0.66 ? '#d97706' : '#dc2626';
}}
function couleurCommune(nombre) {{
  return couleurZone(nombre, MAXIMUM);
}}
const couchesCommunes = new Map();
const coucheCommunes = L.geoJSON(COMMUNES, {{
  style: feature => ({{
    color: '#64748b', weight: 0.8, opacity: 0.78,
    fillColor: couleurCommune(feature.properties.count),
    fillOpacity: AFFICHER_REMPLISSAGE ? 0.08 : 0
  }}),
  onEachFeature: (feature, couche) => {{
    const propriete = feature.properties;
    couchesCommunes.set(String(propriete.osm_id), couche);
    couche.bindTooltip(echapper(propriete.name), {{ sticky: true }});
    couche.bindPopup(`<b>${{echapper(propriete.name)}}</b><br>` +
      `${{echapper(propriete.departement)}}<br>` +
      `${{propriete.count}} incident(s) {qualificatif_incidents}`);
  }}
}}).addTo(map);
const coucheRegion = L.geoJSON(REGION, {{
  style: {{ color: '#dc2626', weight: 3, opacity: 0.9, fillOpacity: 0, dashArray: '8 7' }},
  interactive: false
}}).addTo(map);
const ZOOM_COMMUNES = 12;
const ZOOM_POINTS = 14;
const quartiersLayer = L.layerGroup();
QUARTIERS.forEach(quartier => {{
  L.marker([quartier.lat, quartier.lon], {{
    interactive: false,
    icon: L.divIcon({{
      className: 'quartier-label',
      html: echapper(quartier.name),
      iconSize: [150, 18],
      iconAnchor: [75, 9]
    }})
  }}).addTo(quartiersLayer);
}});

const totauxDepartementsLayer = L.layerGroup();
DEPARTEMENTS.forEach(dept => {{
  const count = Number(dept.count || 0);
  if (count <= 0) return;
  const marqueurDept = L.marker([dept.lat, dept.lon], {{
    icon: L.divIcon({{
      className: 'zone-total zone-total--dept',
      html: `<span style="background:${{couleurZone(count, MAXIMUM_DEPT)}}">${{count}}</span>`,
      iconSize: [28, 20],
      iconAnchor: [14, 10]
    }})
  }});
  marqueurDept.bindTooltip(
    `${{echapper(dept.full_name)}} : ${{count}} incident(s) {qualificatif_incidents}`,
    {{ direction: 'top', offset: [0, -10] }}
  );
  marqueurDept.bindPopup(
    `<b>${{echapper(dept.full_name)}}</b><br>` +
    `${{count}} incident(s) {qualificatif_incidents}`
  );
  marqueurDept.addTo(totauxDepartementsLayer);
}});

const totauxCommunesLayer = L.layerGroup();
COMMUNES.features.forEach(feature => {{
  const propriete = feature.properties;
  const count = Number(propriete.count || 0);
  if (count <= 0) return;
  const marqueurTotal = L.marker([propriete.label_lat, propriete.label_lon], {{
    icon: L.divIcon({{
      className: 'zone-total',
      html: `<span style="background:${{couleurCommune(count)}}">${{count}}</span>`,
      iconSize: [24, 18],
      iconAnchor: [12, 9]
    }})
  }});
  marqueurTotal.bindTooltip(
    `${{echapper(propriete.name)}} : ${{count}} incident(s) {qualificatif_incidents}`,
    {{ direction: 'top', offset: [0, -9] }}
  );
  marqueurTotal.bindPopup(
    `<b>${{echapper(propriete.name)}}</b><br>` +
    `${{echapper(propriete.departement)}}<br>` +
    `${{count}} incident(s) {qualificatif_incidents}`
  );
  marqueurTotal.addTo(totauxCommunesLayer);
}});

const pointsLayer = L.layerGroup();
if (AFFICHER_POINTS) {{
  POINTS.forEach(point => {{
    const couleur = COULEURS[point.type] || '#777';
    const marqueur = L.circleMarker([point.lat, point.lon], {{
      radius: 5, color: '#fff', weight: 1, fillColor: couleur, fillOpacity: 0.88
    }});
    let contenuInfobulle =
      `<b>${{echapper(point.type)}}</b><br>${{echapper(point.date)}}` +
      `${{point.statut ? '<br>' + echapper(point.statut) : ''}}` +
      `${{point.source ? '<br>Source : ' + echapper(point.source) : ''}}`;
    if (point.lien_valide) {{
      contenuInfobulle +=
        `<br><a href="${{echapper(point.lien)}}" target="_blank" rel="noopener noreferrer">Ouvrir la source</a>`;
    }}
    marqueur.bindPopup(contenuInfobulle);
    marqueur.addTo(pointsLayer);
  }});
}}

function synchroniserCouchesZoom() {{
  const zoom = map.getZoom();
  const zoomQuartiers = zoom >= 13;
  if (zoomQuartiers && !map.hasLayer(quartiersLayer)) map.addLayer(quartiersLayer);
  if (!zoomQuartiers && map.hasLayer(quartiersLayer)) map.removeLayer(quartiersLayer);

  const montrerPoints = AFFICHER_POINTS && zoom >= ZOOM_POINTS;
  if (montrerPoints) {{
    if (!map.hasLayer(pointsLayer)) map.addLayer(pointsLayer);
    if (map.hasLayer(totauxCommunesLayer)) map.removeLayer(totauxCommunesLayer);
    if (map.hasLayer(totauxDepartementsLayer)) map.removeLayer(totauxDepartementsLayer);
  }} else if (zoom >= ZOOM_COMMUNES) {{
    if (map.hasLayer(pointsLayer)) map.removeLayer(pointsLayer);
    if (!map.hasLayer(totauxCommunesLayer)) map.addLayer(totauxCommunesLayer);
    if (map.hasLayer(totauxDepartementsLayer)) map.removeLayer(totauxDepartementsLayer);
  }} else {{
    if (map.hasLayer(pointsLayer)) map.removeLayer(pointsLayer);
    if (map.hasLayer(totauxCommunesLayer)) map.removeLayer(totauxCommunesLayer);
    if (!map.hasLayer(totauxDepartementsLayer)) map.addLayer(totauxDepartementsLayer);
  }}
}}
map.on('zoomend', synchroniserCouchesZoom);

function normaliser(texte) {{
  return String(texte ?? '').normalize('NFD')
    .replace(/[\\u0300-\\u036f]/g, '').toLocaleLowerCase('fr').trim();
}}
const ciblesRecherche = [
  ...COMMUNES.features.map(feature => ({{
    kind: 'commune',
    name: feature.properties.name,
    id: String(feature.properties.osm_id)
  }})),
  ...QUARTIERS.map(quartier => ({{
    kind: 'quartier',
    name: quartier.name,
    commune: quartier.commune,
    lat: quartier.lat,
    lon: quartier.lon,
    bounds: quartier.bounds
  }}))
];
function nomRecherche(cible) {{
  if (cible.kind === 'quartier' && cible.commune) {{
    return normaliser(cible.name + ' ' + cible.commune);
  }}
  return normaliser(cible.name);
}}
const rechercheControl = L.control({{ position: 'topleft' }});
rechercheControl.onAdd = function () {{
  const conteneur = L.DomUtil.create('div', 'map-search');
  const formulaire = document.createElement('form');
  const label = document.createElement('label');
  label.htmlFor = 'map-search-input';
  label.textContent = 'Commune ou quartier';
  const entree = document.createElement('input');
  entree.id = 'map-search-input';
  entree.type = 'search';
  entree.placeholder = 'Commune ou quartier';
  entree.autocomplete = 'off';
  entree.setAttribute('aria-label', 'Rechercher une commune ou un quartier');
  const bouton = document.createElement('button');
  bouton.type = 'submit';
  bouton.textContent = 'Rechercher';
  const statut = document.createElement('div');
  statut.className = 'map-search-status';
  statut.setAttribute('role', 'status');
  statut.setAttribute('aria-live', 'polite');
  formulaire.append(label, entree, bouton);
  conteneur.append(formulaire, statut);
  L.DomEvent.disableClickPropagation(conteneur);
  L.DomEvent.disableScrollPropagation(conteneur);
  formulaire.addEventListener('submit', event => {{
    event.preventDefault();
    const requete = normaliser(entree.value);
    if (!requete) {{
      statut.textContent = 'Saisissez un nom de commune ou de quartier.';
      return;
    }}
    let resultats = ciblesRecherche.filter(
      cible => normaliser(cible.name) === requete
    );
    if (!resultats.length) {{
      resultats = ciblesRecherche.filter(
        cible => nomRecherche(cible) === requete
      );
    }}
    if (!resultats.length) {{
      resultats = ciblesRecherche.filter(
        cible => nomRecherche(cible).startsWith(requete)
      );
    }}
    if (!resultats.length) {{
      resultats = ciblesRecherche.filter(
        cible => nomRecherche(cible).includes(requete)
      );
    }}
    if (!resultats.length) {{
      statut.textContent = `Aucun quartier ou commune trouvé pour « ${{entree.value.trim()}} ».`;
      return;
    }}
    if (resultats.length > 1) {{
      const noms = resultats.slice(0, 3).map(cible =>
        cible.kind === 'quartier' && cible.commune
          ? cible.name + ' (' + cible.commune + ')'
          : cible.name
      );
      statut.textContent = `Plusieurs lieux correspondent : ${{noms.join(', ')}}. Précisez votre recherche.`;
      return;
    }}
    const cible = resultats[0];
    if (cible.kind === 'commune') {{
      const couche = couchesCommunes.get(cible.id);
      if (couche) map.fitBounds(couche.getBounds(), {{ padding: [24, 24], maxZoom: 14 }});
      statut.textContent = `Commune trouvée : ${{cible.name}}.`;
      return;
    }}
    if (cible.bounds) {{
      const [ouest, sud, est, nord] = cible.bounds;
      map.fitBounds([[sud, ouest], [nord, est]], {{ padding: [24, 24], maxZoom: 16 }});
    }} else {{
      map.setView([cible.lat, cible.lon], 16);
    }}
    statut.textContent = `Quartier trouvé : ${{cible.name}}.`;
  }});
  return conteneur;
}};
rechercheControl.addTo(map);

function cadrerRegion() {{
  const limites = coucheRegion.getBounds();
  if (!limites.isValid()) return;
  const mobile = window.innerWidth <= 600;
  map.fitBounds(limites, mobile
    ? {{ paddingTopLeft: [12, 92], paddingBottomRight: [12, 42] }}
    : {{ padding: [12, 12] }}
  );
}}
cadrerRegion();
synchroniserCouchesZoom();
const pleinEcranControl = L.control({{ position: 'topright' }});
pleinEcranControl.onAdd = function () {{
  const bouton = L.DomUtil.create('button', 'fullscreen-control');
  bouton.type = 'button';
  bouton.textContent = 'Plein écran';
  bouton.setAttribute('aria-label', 'Afficher la carte en plein écran');
  L.DomEvent.disableClickPropagation(bouton);
  L.DomEvent.on(bouton, 'click', async () => {{
    try {{
      if (document.fullscreenElement) {{
        await document.exitFullscreen();
      }} else if (map.getContainer().requestFullscreen) {{
        await map.getContainer().requestFullscreen();
      }} else {{
        bouton.textContent = 'Plein écran indisponible';
      }}
    }} catch (erreur) {{
      bouton.textContent = 'Plein écran indisponible';
      bouton.title = 'Le navigateur ou la fenêtre intégrée bloque le plein écran.';
    }}
  }});
  document.addEventListener('fullscreenchange', () => {{
    const actif = document.fullscreenElement === map.getContainer();
    bouton.textContent = actif ? 'Quitter le plein écran' : 'Plein écran';
    bouton.setAttribute(
      'aria-label',
      actif ? 'Quitter le plein écran' : 'Afficher la carte en plein écran'
    );
    map.invalidateSize();
  }});
  return bouton;
}};
pleinEcranControl.addTo(map);
const legende = L.control({{ position: 'bottomright' }});
legende.onAdd = function () {{
  const div = L.DomUtil.create('div', 'legende');
  const contenu = document.createElement('div');
  contenu.className = 'legende-contenu';
  contenu.innerHTML = '<b>Totaux (départements / communes)</b><br>' +
    '<span style="background:#64748b"></span>0<br>' +
    '<span style="background:#2563eb"></span>Faible<br>' +
    '<span style="background:#d97706"></span>Intermédiaire<br>' +
    '<span style="background:#dc2626"></span>Élevé<br>' +
    `<hr><b>Points (zoom &ge; ${{ZOOM_POINTS}})</b><br>` + Object.entries(COULEURS)
      .map(([nom, couleur]) => `<span style="background:${{couleur}}"></span>${{echapper(nom)}}`)
      .join('<br>');
  const bouton = document.createElement('button');
  bouton.type = 'button';
  bouton.className = 'legende-toggle';
  bouton.textContent = 'Légende';
  bouton.setAttribute('aria-expanded', 'false');
  bouton.setAttribute('aria-label', 'Afficher ou masquer la légende');
  bouton.addEventListener('click', () => {{
    const ouverte = div.classList.toggle('is-open');
    bouton.setAttribute('aria-expanded', String(ouverte));
  }});
  div.append(contenu, bouton);
  L.DomEvent.disableClickPropagation(div);
  L.DomEvent.disableScrollPropagation(div);
  return div;
}};
legende.addTo(map);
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
