"""Interface locale pour consulter les points d'intérêt OSM dans un navigateur."""
from __future__ import annotations

import argparse
import json
import logging
import math
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from urllib.error import URLError

from ingest_osm import (
    DEFAULT_OUT,
    SCOPE_BBOX,
    _fetch_overpass,
    _load_fixture,
    _rows,
    _write_csv,
)

logger = logging.getLogger(__name__)
FIXTURE_PATH = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "osm_overpass.json"

PAGE = """<!doctype html>
<html lang="fr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Points d'intérêt publics — Sénégal</title>
  <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"
        integrity="sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY=" crossorigin="">
  <style>
    * { box-sizing: border-box; }
    html, body { height: 100%; margin: 0; font: 15px system-ui, sans-serif; color: #17212b; }
    header { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; padding: 12px 18px; }
    h1 { margin: 0 auto 0 0; font-size: 20px; }
    button, select { font: inherit; padding: 8px 12px; }
    button { border: 0; border-radius: 6px; color: white; background: #176b54; cursor: pointer; }
    #status { padding: 0 18px 10px; min-height: 28px; color: #34495e; }
    #map { height: calc(100% - 104px); min-height: 360px; }
    footer { padding: 8px 18px; font-size: 12px; color: #46515c; }
    .legend { background: white; padding: 9px 12px; border-radius: 5px; line-height: 1.7;
      box-shadow: 0 1px 5px #888; }
    .dot { display: inline-block; width: 10px; height: 10px; margin-right: 7px;
      border-radius: 50%; }
  </style>
</head>
<body>
  <header>
    <h1>Points d'intérêt publics — Sénégal</h1>
    <label for="scope">Zone :</label>
    <select id="scope"><option value="dakar">Dakar</option><option value="senegal">Sénégal</option></select>
    <button id="load">Charger les points</button>
  </header>
  <div id="status" role="status">Prêt à charger les points d'intérêt.</div>
  <div id="map" aria-label="Carte interactive des points d'intérêt"></div>
  <footer>Source : OpenStreetMap — contributeurs OSM. Données sous licence ODbL.
    Fond de carte © OpenStreetMap contributors.</footer>
  <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"
          integrity="sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=" crossorigin=""></script>
  <script>
    const colors = {ecole:'#2563eb', hopital:'#dc2626', pharmacie:'#16a34a', marche:'#d97706'};
    const map = L.map('map').setView([14.7, -17.45], 12);
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19, attribution: '&copy; OpenStreetMap contributors'
    }).addTo(map);
    const markers = L.featureGroup().addTo(map);
    const status = document.getElementById('status');

    function addTextLine(container, value, tag = 'div') {
      const line = document.createElement(tag);
      line.textContent = value || 'Non renseigne';
      container.appendChild(line);
    }

    async function loadPoints() {
      status.textContent = 'Chargement des données…';
      document.getElementById('load').disabled = true;
      markers.clearLayers();
      try {
        const scope = document.getElementById('scope').value;
        const response = await fetch(`/api/points?scope=${encodeURIComponent(scope)}`);
        const result = await response.json();
        if (!response.ok) throw new Error(result.error || `Erreur HTTP ${response.status}`);
        const bounds = [];
        for (const point of result.points) {
          const marker = L.circleMarker([point.latitude, point.longitude], {
            radius: 7, color: '#fff', weight: 1.5,
            fillColor: colors[point.type] || '#555', fillOpacity: 0.9
          });
          const popup = document.createElement('div');
          addTextLine(popup, point.source_name, 'strong');
          addTextLine(popup, point.type);
          addTextLine(popup, point.quartier);
          addTextLine(popup, point.osm_ref, 'small');
          marker.bindPopup(popup);
          markers.addLayer(marker);
          bounds.push([point.latitude, point.longitude]);
        }
        if (bounds.length) map.fitBounds(bounds, {padding: [35, 35], maxZoom: 16});
        status.textContent = `${result.points.length} point(s) chargés pour ${scope}. `
          + `Collecte UTC : ${result.collected_at_utc}.`
          + (result.fixture_mode ? ' Fixture de démonstration — données non collectées en direct.' : '');
      } catch (error) {
        status.textContent = `Échec du chargement : ${error.message}`;
      } finally {
        document.getElementById('load').disabled = false;
      }
    }

    document.getElementById('load').addEventListener('click', loadPoints);
    const legend = L.control({position: 'bottomright'});
    legend.onAdd = () => {
      const box = L.DomUtil.create('div', 'legend');
      box.innerHTML = Object.entries(colors)
        .map(([type, color]) => `<span class="dot" style="background:${color}"></span>${type}`)
        .join('<br>');
      return box;
    };
    legend.addTo(map);
    loadPoints();
  </script>
</body>
</html>
"""


def _positive_port(value: str) -> int:
    try:
        port = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("--port doit être un entier entre 1 et 65535") from exc
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("--port doit être compris entre 1 et 65535")
    return port


def _handler(fixture_json: Path | None, timeout: float, output: Path):
    class CrimeScopeHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            logger.info("%s - %s", self.address_string(), format % args)

        def _send(self, status: int, content_type: str, body: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            if content_type.startswith("text/html"):
                self.send_header(
                    "Content-Security-Policy",
                    "default-src 'self'; "
                    "script-src 'self' 'unsafe-inline' https://unpkg.com; "
                    "style-src 'self' 'unsafe-inline' https://unpkg.com; "
                    "img-src 'self' data: https://*.tile.openstreetmap.org https://unpkg.com; "
                    "connect-src 'self'; "
                    "base-uri 'none'; frame-ancestors 'none'",
                )
            self.end_headers()
            self.wfile.write(body)

        def _hote_autorise(self) -> bool:
            entete_hote = (self.headers.get("Host") or "").strip()
            if (
                not entete_hote
                or any(caractere.isspace() for caractere in entete_hote)
                or any(caractere in entete_hote for caractere in ("/", "@", "\\"))
            ):
                return False
            try:
                hote = (urlsplit(f"//{entete_hote}").hostname or "").lower()
            except ValueError:
                return False
            return hote in {"127.0.0.1", "localhost", "::1"}

        def _origine_autorisee(self) -> bool:
            site = (self.headers.get("Sec-Fetch-Site") or "").strip().lower()
            if site in {"cross-site", "same-site"}:
                return False
            origine = (self.headers.get("Origin") or "").strip()
            if not origine:
                return True
            try:
                morceaux = urlsplit(origine)
            except ValueError:
                return False
            hote_requete = (self.headers.get("Host") or "").strip()
            return (
                morceaux.scheme == "http"
                and morceaux.netloc.lower() == hote_requete.lower()
            )

        def do_GET(self) -> None:
            path = urlsplit(self.path)
            if not self._hote_autorise():
                self._send(403, "application/json; charset=utf-8",
                           b'{"error":"Hote non autorise"}')
                return
            if path.path == "/":
                self._send(200, "text/html; charset=utf-8", PAGE.encode("utf-8"))
                return
            if path.path != "/api/points":
                self._send(404, "application/json; charset=utf-8",
                           b'{"error":"Route introuvable"}')
                return
            if not self._origine_autorisee():
                self._send(403, "application/json; charset=utf-8",
                           b'{"error":"Origine non autorisee"}')
                return

            query = parse_qs(path.query)
            scope_values = query.get("scope", ["dakar"])
            scope = scope_values[0] if len(scope_values) == 1 else ""
            if scope not in SCOPE_BBOX:
                self._send(400, "application/json; charset=utf-8",
                           b'{"error":"Zone inconnue; choisir dakar ou senegal"}')
                return

            try:
                response = (_load_fixture(fixture_json) if fixture_json
                            else _fetch_overpass(scope, timeout))
                if response.get("remark"):
                    raise RuntimeError(f"Overpass a signalé une erreur : {response['remark']}")
                collected_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
                points, skipped = _rows(response["elements"], collected_at)
                _write_csv(points, output)
            except (OSError, ValueError, RuntimeError, URLError) as exc:
                logger.error("Collecte des points impossible : %s", exc)
                body = json.dumps(
                    {"error": "Collecte des points d'intérêt impossible."},
                    ensure_ascii=False,
                ).encode("utf-8")
                self._send(502, "application/json; charset=utf-8", body)
                return

            if skipped:
                logger.warning("%d élément(s) Overpass ignoré(s), non exploitable(s).", skipped)
            body = json.dumps({
                "points": points,
                "collected_at_utc": collected_at,
                "skipped": skipped,
                "fixture_mode": fixture_json is not None,
            }, ensure_ascii=False).encode("utf-8")
            self._send(200, "application/json; charset=utf-8", body)

    return CrimeScopeHandler


def create_server(
    fixture_json: Path | None = None,
    timeout: float = 60.0,
    output: Path = DEFAULT_OUT,
    port: int = 8765,
) -> ThreadingHTTPServer:
    """Crée le serveur local, lié uniquement à l'interface loopback."""
    handler = _handler(fixture_json, timeout, output)
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    server.daemon_threads = True
    return server


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Carte locale des points d'intérêt OSM.")
    parser.add_argument("--port", type=_positive_port, default=8765)
    parser.add_argument("--timeout", type=float, default=60.0)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--fixture-json", type=Path,
                        help="utilise une réponse Overpass locale, sans appel réseau")
    parser.add_argument("--no-browser", action="store_true",
                        help="ne pas ouvrir Firefox au démarrage")
    args = parser.parse_args(argv)
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("--timeout doit être un nombre fini supérieur à 0")

    try:
        server = create_server(args.fixture_json, args.timeout, args.out, args.port)
    except OSError as exc:
        logger.error("Impossible de démarrer le serveur local : %s", exc)
        return 1
    url = f"http://127.0.0.1:{server.server_port}/"
    print(f"CrimeScope est disponible sur {url} (Ctrl+C pour arrêter).")
    if not args.no_browser:
        try:
            if not webbrowser.get("firefox").open(url):
                logger.warning("Firefox n'a pas confirmé l'ouverture de %s", url)
        except webbrowser.Error as exc:
            logger.error("Impossible d'ouvrir Firefox : %s", exc)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nArrêt du serveur CrimeScope.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    raise SystemExit(main())
