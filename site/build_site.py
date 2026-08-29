"""Génère le site statique autonome à partir de la base SQLite ingérée.

Sortie dans ``site/dist/`` :
  - ``index.html``      : application (recherche + fiches) avec l'index embarqué ;
  - ``data/<num>.json`` : détail complet + RCP intégral d'une spécialité, chargé à la demande.

Le site est purement statique : déposable tel quel sur n'importe quel hébergeur (Netlify, GitHub
Pages, Cloudflare Pages…) ou servi localement. Aucun serveur applicatif requis.

Usage :  python site/build_site.py
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from anmv_mcp import db as dbm
from anmv_mcp.paths import db_path

ROOT = Path(__file__).parent
TEMPLATE = ROOT / "template.html"
DIST = ROOT / "dist"


def clean(t: str) -> str:
    """Convertit les séquences d'échappement littérales de la source en vraie mise en forme."""
    return (
        t.replace("\\r\\n", "\n")
        .replace("\\n", "\n")
        .replace("\\r", "\n")
        .replace("\\t", " ")
        .strip()
    )


def build() -> None:
    conn = dbm.connect(db_path())
    date = dbm.date_extraction(conn)

    if DIST.exists():
        shutil.rmtree(DIST)
    (DIST / "data").mkdir(parents=True)

    index = []
    n = 0
    for m in conn.execute("SELECT * FROM medicament ORDER BY nom"):
        mid = m["id"]
        num = m["num"]
        subs = [r["denomination"] for r in dbm.substances_of(conn, mid)]
        esp = dbm.especes_of(conn, mid)

        index.append(
            {
                "n": num,
                "m": m["nom"],
                "s": subs,
                "e": esp,
                "st": m["statut_libelle"],
                "v": int(m["en_vigueur"]),
                "f": m["forme"],
            }
        )

        rcp: dict[str, str] = {}
        for r in conn.execute(
            "SELECT titre, contenu FROM rcp_paragraphe WHERE medicament_id=? "
            "AND trim(contenu)<>'' ORDER BY ordre",
            (mid,),
        ):
            titre = r["titre"] or ""
            if titre and titre not in rcp:
                rcp[titre] = clean(r["contenu"])

        pres = [
            {
                "lib_mod": p["lib_mod"],
                "nb_unit": p["nb_unit"],
                "presentation": p["presentation"],
                "condition_delivrance": p["condition_delivrance"],
                "lib_condp": p["lib_condp"],
            }
            for p in conn.execute(
                "SELECT lib_mod, nb_unit, presentation, condition_delivrance, lib_condp "
                "FROM presentation WHERE medicament_id=?",
                (mid,),
            )
        ]
        gtin = [
            {"lib_mod": g["lib_mod"], "code_gtin": g["code_gtin"], "pack_id": g["pack_id"]}
            for g in conn.execute(
                "SELECT lib_mod, code_gtin, pack_id FROM gtin WHERE medicament_id=?", (mid,)
            )
        ]
        ta = [
            {
                "esp": r["esp"],
                "denree": r["denree"],
                "valeur": r["valeur"],
                "unite": r["unite"],
                "voie": r["voie"],
            }
            for r in conn.execute(
                "SELECT e.libelle esp, t.denree, t.valeur, t.unite, v.libelle voie "
                "FROM temps_attente t LEFT JOIN espece e ON e.id=t.espece_id "
                "LEFT JOIN voie v ON v.id=t.voie_id WHERE t.medicament_id=?",
                (mid,),
            )
        ]
        atc = [x["code"] for x in conn.execute(
            "SELECT code FROM atcvet WHERE medicament_id=?", (mid,)
        )]

        detail = {
            "tit": m["titulaire"],
            "nat": m["nature"],
            "proc": m["type_proc"],
            "dateamm": m["date_amm"],
            "majrcp": m["maj_rcp"],
            "voies": dbm.voies_of(conn, mid),
            "compo": [
                {"d": r["denomination"], "r": r["role"], "q": r["quantite"], "u": r["unite"]}
                for r in dbm.substances_of(conn, mid)
            ],
            "pres": pres,
            "gtin": gtin,
            "ta": ta,
            "atc": atc,
            "perm": m["perm_id"],
            "prod": m["prod_id"],
            "lien": m["lien_rcp"],
            "rcp": rcp,
        }
        (DIST / "data" / f"{num}.json").write_text(
            json.dumps(detail, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
        )
        n += 1

    index_json = json.dumps(
        {"date": date, "n": n, "i": index}, ensure_ascii=False, separators=(",", ":")
    ).replace("<", "\\u003c")

    html = TEMPLATE.read_text(encoding="utf-8").replace("__INDEX__", index_json)
    (DIST / "index.html").write_text(html, encoding="utf-8")

    # Petit README d'hébergement dans le dossier de sortie.
    (DIST / "LISEZ-MOI.txt").write_text(
        "Site « Médicaments vétérinaires ANMV » — site statique autonome.\n\n"
        "Pour le mettre en ligne : déposez ce dossier entier (index.html + le dossier data/)\n"
        "sur un hébergeur de sites statiques. Le plus simple, sans compte technique :\n"
        "  • https://app.netlify.com/drop — glissez-déposez ce dossier, un lien public est créé.\n"
        "Autres options : GitHub Pages, Cloudflare Pages, Vercel, un simple serveur web.\n\n"
        "IMPORTANT : le fichier index.html a besoin du dossier data/ à côté de lui.\n"
        "Ouvrir index.html par double-clic (file://) ne fonctionne pas : les fiches se chargent\n"
        "par le réseau. Passez par un hébergeur, ou servez localement :\n"
        "  python3 -m http.server  (puis ouvrez http://localhost:8000)\n",
        encoding="utf-8",
    )

    total = sum(f.stat().st_size for f in (DIST / "data").glob("*.json"))
    print(f"Site généré dans {DIST}")
    print(f"  index.html         : {(DIST/'index.html').stat().st_size/1e6:.2f} Mo")
    print(f"  data/ ({n} fiches) : {total/1e6:.2f} Mo au total (~{total/max(n,1)/1024:.1f} Ko/fiche)")


if __name__ == "__main__":
    build()
