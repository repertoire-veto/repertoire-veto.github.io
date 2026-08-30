"""Génère le site de consultation des médicaments vétérinaires ANMV, en deux formats.

Deux sorties possibles à partir de la même base SQLite et du même gabarit ``template.html`` :

1. **Site** (``site/dist/``, par défaut) — ``index.html`` (index de recherche embarqué) +
   ``data/<num>.json`` (une fiche par spécialité, chargée à la demande au clic). Léger à
   l'ouverture ; à héberger avec son dossier ``data/``.

2. **Fichier unique** (``site/dist-unique/Medicaments-veterinaires-ANMV.html``, option ``--single``)
   — TOUT est embarqué dans un seul fichier HTML : aucun chargement externe, donc jamais d'erreur
   « Failed to fetch ». Fonctionne même en double-clic et sur n'importe quel hébergeur. Plus lourd
   (~40 Mo) mais increvable.

Usage :
    python site/build_site.py            # site (dist/)
    python site/build_site.py --single   # fichier unique (dist-unique/)
    python site/build_site.py --both     # les deux
"""

from __future__ import annotations

import argparse
import json
import shutil
from datetime import datetime
from pathlib import Path

from anmv_mcp import db as dbm
from anmv_mcp.classes import classify, families_for_menu
from anmv_mcp.paths import db_path

ROOT = Path(__file__).parent
TEMPLATE = ROOT / "template.html"
DIST = ROOT / "dist"
DIST_SINGLE = ROOT / "dist-unique"
SINGLE_NAME = "Medicaments-veterinaires-ANMV.html"


def clean(t: str) -> str:
    """Convertit les séquences d'échappement littérales de la source en vraie mise en forme."""
    return (
        t.replace("\\r\\n", "\n").replace("\\n", "\n")
        .replace("\\r", "\n").replace("\\t", " ").strip()
    )


def _collect() -> tuple[dict, list, dict]:
    """Parcourt la base une fois : renvoie (méta, index de recherche, détails par numéro)."""
    conn = dbm.connect(db_path())
    index: list[dict] = []
    details: dict[str, dict] = {}
    for m in conn.execute("SELECT * FROM medicament ORDER BY nom"):
        mid, num = m["id"], m["num"]
        subs = [r["denomination"] for r in dbm.substances_of(conn, mid)]
        esp = dbm.especes_of(conn, mid)
        atc = [x["code"] for x in conn.execute(
            "SELECT code FROM atcvet WHERE medicament_id=?", (mid,))]
        index.append(
            {"n": num, "m": m["nom"], "s": subs, "e": esp,
             "st": m["statut_libelle"], "v": int(m["en_vigueur"]), "f": m["forme"],
             "c": classify(atc)}
        )
        rcp: dict[str, str] = {}
        for r in conn.execute(
            "SELECT titre, contenu FROM rcp_paragraphe WHERE medicament_id=? "
            "AND trim(contenu)<>'' ORDER BY ordre", (mid,),
        ):
            titre = r["titre"] or ""
            if titre and titre not in rcp:
                rcp[titre] = clean(r["contenu"])
        pres = [dict(p) for p in conn.execute(
            "SELECT lib_mod, nb_unit, presentation, condition_delivrance, lib_condp "
            "FROM presentation WHERE medicament_id=?", (mid,))]
        gtin = [dict(g) for g in conn.execute(
            "SELECT lib_mod, code_gtin, pack_id FROM gtin WHERE medicament_id=?", (mid,))]
        ta = [dict(r) for r in conn.execute(
            "SELECT e.libelle esp, t.denree, t.valeur, t.unite, v.libelle voie "
            "FROM temps_attente t LEFT JOIN espece e ON e.id=t.espece_id "
            "LEFT JOIN voie v ON v.id=t.voie_id WHERE t.medicament_id=?", (mid,))]
        details[num] = {
            "tit": m["titulaire"], "nat": m["nature"], "proc": m["type_proc"],
            "dateamm": m["date_amm"], "majrcp": m["maj_rcp"], "voies": dbm.voies_of(conn, mid),
            "compo": [{"d": r["denomination"], "r": r["role"], "q": r["quantite"], "u": r["unite"]}
                      for r in dbm.substances_of(conn, mid)],
            "pres": pres, "gtin": gtin, "ta": ta, "atc": atc,
            "perm": m["perm_id"], "prod": m["prod_id"], "lien": m["lien_rcp"], "rcp": rcp,
        }
    meta = {
        "date": dbm.date_extraction(conn),
        "n": len(index),
        "classes": families_for_menu(),
        "build": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    return meta, index, details


def _render(template: str, index_json: str, details_json: str) -> str:
    return template.replace("__INDEX__", index_json).replace("__DETAILS__", details_json)


def build_site(meta, index, details) -> None:
    if DIST.exists():
        shutil.rmtree(DIST)
    (DIST / "data").mkdir(parents=True)
    for num, det in details.items():
        (DIST / "data" / f"{num}.json").write_text(
            json.dumps(det, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    index_json = json.dumps(
        {"date": meta["date"], "n": meta["n"], "build": meta["build"],
         "classes": meta["classes"], "i": index},
        ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    html = _render(TEMPLATE.read_text(encoding="utf-8"), index_json, "{}")
    (DIST / "index.html").write_text(html, encoding="utf-8")
    (DIST / "LISEZ-MOI.txt").write_text(
        "Site « Médicaments vétérinaires ANMV » (version site, chargement à la demande).\n\n"
        "Déposez ce dossier ENTIER (index.html + le dossier data/) sur un hébergeur statique :\n"
        "  • https://app.netlify.com/drop — glissez-déposez le dossier, un lien public est créé.\n"
        "  • ou GitHub Pages / Cloudflare Pages / Vercel.\n\n"
        "NE PAS ouvrir index.html en double-clic (file://) : les fiches se chargent en réseau.\n"
        "Pour un test local : dans ce dossier, lancez « python3 -m http.server » puis ouvrez\n"
        "http://localhost:8000\n\n"
        "Besoin d'un fichier qui marche partout, même en double-clic ? Utilisez la version\n"
        "« fichier unique » (dossier dist-unique/).\n", encoding="utf-8")
    total = sum(f.stat().st_size for f in (DIST / "data").glob("*.json"))
    print(f"[site] {DIST}")
    print(f"  index.html : {(DIST/'index.html').stat().st_size/1e6:.2f} Mo | "
          f"data/ : {meta['n']} fiches, {total/1e6:.1f} Mo")


def build_single(meta, index, details) -> None:
    if DIST_SINGLE.exists():
        shutil.rmtree(DIST_SINGLE)
    DIST_SINGLE.mkdir(parents=True)
    index_json = json.dumps(
        {"date": meta["date"], "n": meta["n"], "build": meta["build"],
         "classes": meta["classes"], "i": index},
        ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    details_json = json.dumps(
        details, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    html = _render(TEMPLATE.read_text(encoding="utf-8"), index_json, details_json)
    out = DIST_SINGLE / SINGLE_NAME
    out.write_text(html, encoding="utf-8")
    mo = out.stat().st_size / 1e6
    print(f"[fichier unique] {out}")
    print(f"  {mo:.1f} Mo, tout embarqué ({meta['n']} fiches, aucun chargement externe)")


def build(mode: str = "site") -> None:
    meta, index, details = _collect()
    if mode in ("site", "both"):
        build_site(meta, index, details)
    if mode in ("single", "both"):
        build_single(meta, index, details)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Génère le site ANMV (site et/ou fichier unique).")
    ap.add_argument("--single", action="store_true", help="produire le fichier unique tout-en-un")
    ap.add_argument("--both", action="store_true", help="produire les deux formats")
    a = ap.parse_args()
    build("both" if a.both else "single" if a.single else "site")
