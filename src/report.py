"""Module 5 - Rapport (src/report.py).

Construit un rapport HTML autonome :
  - titre + date de génération + fichier source ;
  - chiffres clés : total, zone la plus touchée, heure de pointe, lignes rejetées ;
  - les 3 graphiques (encodés en base64 → rapport .html autonome, déplaçable) ;
  - un tableau récapitulatif par type/quartier/heure ;
  - un lien vers la carte.
"""
from __future__ import annotations

import base64
import html
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd


def _b64_image(path: Path) -> str:
    data = base64.b64encode(Path(path).read_bytes()).decode("ascii")
    return f"data:image/png;base64,{data}"


def _tableau(items: list[tuple[str, int]], colonne: str) -> str:
    if not items:
        return "<p>Aucune donnée.</p>"
    total = sum(n for _, n in items) or 1
    lignes = []
    for k, n in items:
        pct = 100 * n / total
        lignes.append(
            f"<tr><td>{html.escape(str(k))}</td><td class='num'>{n}</td>"
            f"<td class='num'>{pct:.1f}%</td></tr>")
    return (f"<table><thead><tr><th>{html.escape(str(colonne))}</th><th class='num'>Nombre</th>"
            f"<th class='num'>Part</th></tr></thead><tbody>"
            + "".join(lignes) + "</tbody></table>")


def generer_rapport(stats: dict, images: list[Path], carte: Path,
                    sortie: Path, source: str = "", rapport_nettoyage: dict | None = None) -> Path:
    """Écrit le rapport HTML dans `sortie` et renvoie son chemin."""
    sortie = Path(sortie)
    sortie.parent.mkdir(parents=True, exist_ok=True)
    date_gen = datetime.now(timezone.utc).strftime("%d/%m/%Y %H:%M UTC")

    zone, n_zone = stats.get("zone_plus_touchee", ("", 0))
    heure, n_heure = stats.get("heure_plus_chargee", ("", 0))
    total = stats.get("total", 0)

    rejets_txt = ""
    if rapport_nettoyage:
        r = {k: v for k, v in rapport_nettoyage.get("rejets", {}).items() if k != "doublons"}
        details = ", ".join(
            f"{html.escape(str(k).replace('_', ' '))} : {html.escape(str(v))}"
            for k, v in r.items()
            if v
        )
        doublons = html.escape(str(rapport_nettoyage.get("doublons", 0)))
        rejets_txt = (f"<p class='muted'>Nettoyage : {doublons} "
                      f"doublon(s), rejets ({details or 'aucun'}).</p>")

    prox = stats.get("proximite", {})
    prox_html = (
        "<section><h2>Proximité (rayon de 300 m)</h2>"
        f"<p>Incidents à moins de 300 m d'une école : <b>{prox.get('ecole', 'non calculé')}</b></p>"
        f"<p>Incidents à moins de 300 m d'un marché : <b>{prox.get('marche', 'non calculé')}</b></p>"
        "<p class='muted'>Incidents fictifs : ces chiffres ne mesurent pas un danger réel. "
        "Lieux : © contributeurs OpenStreetMap (ODbL).</p></section>"
    )

    # Chemin relatif de la carte depuis le dossier du rapport
    try:
        lien_carte = Path(carte).resolve().relative_to(sortie.parent.resolve()).as_posix()
    except ValueError:
        lien_carte = str(carte)

    if lien_carte.strip().lower().startswith(("javascript:", "data:", "vbscript:")):
        lien_carte = "carte.html"

    img_html = "".join(
        f"<div class='graph'><img src='{_b64_image(p)}' alt='{html.escape(Path(p).stem)}' /></div>"
        for p in images)

    doc = f"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Rapport des incidents — Dakar</title>
<style>
  :root {{ --bleu:#1f4e79; --gris:#f4f6f8; --bord:#d0d7de; }}
  * {{ box-sizing: border-box; }}
  body {{ font-family: -apple-system, Segoe UI, Roboto, Helvetica, Arial, sans-serif;
         margin: 0; background: var(--gris); color: #1b1f23; line-height: 1.5; }}
  header {{ background: var(--bleu); color: #fff; padding: 24px 32px; }}
  header h1 {{ margin: 0 0 4px; font-size: 24px; }}
  header p {{ margin: 0; opacity: .85; font-size: 13px; }}
  main {{ max-width: 960px; margin: 24px auto; padding: 0 16px; }}
  .cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
            gap: 14px; margin-bottom: 24px; }}
  .card {{ background: #fff; border: 1px solid var(--bord); border-radius: 10px;
           padding: 16px; }}
  .card .label {{ font-size: 12px; text-transform: uppercase; letter-spacing: .04em;
                  color: #57606a; }}
  .card .value {{ font-size: 26px; font-weight: 700; color: var(--bleu); margin-top: 4px; }}
  .card .sub {{ font-size: 12px; color: #57606a; }}
  section {{ background: #fff; border: 1px solid var(--bord); border-radius: 10px;
             padding: 18px 20px; margin-bottom: 20px; }}
  h2 {{ font-size: 17px; margin: 0 0 12px; color: var(--bleu); }}
  .graph img {{ max-width: 100%; height: auto; display: block; margin: 0 auto; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 14px; }}
  th, td {{ padding: 7px 10px; border-bottom: 1px solid #eaeef2; text-align: left; }}
  th {{ background: #f0f4f8; }}
  td.num, th.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
  .muted {{ color: #57606a; font-size: 13px; }}
  a.bouton {{ display: inline-block; background: var(--bleu); color: #fff; padding: 9px 16px;
              border-radius: 8px; text-decoration: none; font-size: 14px; }}
  .grid2 {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 20px; }}
  footer {{ text-align: center; color: #57606a; font-size: 12px; padding: 12px; }}
</style>
</head>
<body>
<header>
  <h1>Rapport des incidents — Dakar</h1>
  <p>Généré le {date_gen} &middot; Source : {html.escape(source or 'data/incidents.csv')} &middot; Données fictives</p>
</header>
<main>
  <div class="cards">
    <div class="card"><div class="label">Total incidents</div>
      <div class="value">{total}</div><div class="sub">après nettoyage</div></div>
    <div class="card"><div class="label">Zone la plus touchée</div>
      <div class="value">{html.escape(str(zone))}</div><div class="sub">{n_zone} incidents</div></div>
    <div class="card"><div class="label">Heure de pointe</div>
      <div class="value">{html.escape(str(heure))}</div><div class="sub">{n_heure} incidents</div></div>
  </div>

  <section>
    <h2>Visualisations</h2>
    {img_html}
    <p><a class="bouton" href="{html.escape(lien_carte)}" target="_blank" rel="noopener noreferrer">Ouvrir la carte interactive →</a></p>
  </section>

  <section>
    <h2>Détail par type</h2>
    {_tableau(stats.get("par_type", []), "Type")}
  </section>

  <div class="grid2">
    <section>
      <h2>Par quartier</h2>
      {_tableau(stats.get("par_quartier", []), "Quartier")}
    </section>
    <section>
      <h2>Par heure locale</h2>
      {_tableau(stats.get("par_heure", []), "Heure")}
    </section>
  </div>
  {prox_html}
  {rejets_txt}
</main>
<footer>Rapport généré automatiquement.</footer>
</body>
</html>"""
    sortie.write_text(doc, encoding="utf-8")
    return sortie
