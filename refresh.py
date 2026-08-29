"""Rafraîchit tout : récupère les données ANMV puis régénère le site statique.

Enchaîne l'ingestion (téléchargement data.gouv → base SQLite) et la génération du site
(``site/dist/``). C'est la commande unique utilisée aussi bien en local que par l'automate
hebdomadaire (GitHub Actions).

Usage :
    python refresh.py            # réingère si la source distante est plus récente, régénère le site
    python refresh.py --force    # réingère systématiquement (utilisé en CI, base repartie de zéro)
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

# Rendre importable le générateur de site (site/build_site.py n'est pas un paquet installé).
sys.path.insert(0, str(Path(__file__).parent / "site"))

logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(name)s: %(message)s")
log = logging.getLogger("anmv.refresh")


def main() -> int:
    ap = argparse.ArgumentParser(description="Rafraîchit la base ANMV et régénère le site.")
    ap.add_argument("--force", action="store_true", help="réingérer même si rien de plus récent")
    args = ap.parse_args()

    from anmv_mcp.ingest import rebuild  # import tardif (réseau)

    log.info("1/2 — Ingestion des données ANMV…")
    result = rebuild(force=args.force)
    if result.get("action") == "aucune":
        log.info("Données déjà à jour (%s). Régénération du site quand même.",
                 result.get("resource_last_modified"))
    else:
        diff = result.get("diff", {})
        log.info(
            "Base reconstruite : %s médicaments, données du %s "
            "(+%s nouvelles, -%s retirées, %s RCP modifiés).",
            result.get("nb_medicaments"),
            result.get("date_extraction_donnees"),
            diff.get("nouvelles_amm", "?"),
            diff.get("amm_retirees", "?"),
            diff.get("rcp_modifies", "?"),
        )

    log.info("2/2 — Génération du site statique…")
    import build_site  # noqa: E402 — dépend du sys.path ajouté ci-dessus
    build_site.build()

    log.info("Terminé. Site prêt dans site/dist/.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
