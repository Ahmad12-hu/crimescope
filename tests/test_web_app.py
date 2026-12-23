from __future__ import annotations

import json
import sys
import threading
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from web_app import create_server  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "osm_overpass.json"


def test_web_app_sert_la_page_et_les_points_de_fixture(tmp_path):
    output = tmp_path / "web-points.csv"
    server = create_server(fixture_json=FIXTURE, output=output, port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{server.server_port}"
    try:
        with urlopen(f"{base_url}/") as response:
            page = response.read().decode("utf-8")
        assert "Points d'intérêt publics" in page
        assert "/api/points" in page

        with urlopen(f"{base_url}/api/points?scope=dakar") as response:
            payload = json.load(response)
        assert response.status == 200
        assert len(payload["points"]) == 5
        assert payload["fixture_mode"] is True
        assert payload["points"][0]["type"] == "ecole"
        assert output.exists()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
