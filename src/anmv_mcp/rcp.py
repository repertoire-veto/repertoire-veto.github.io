"""Accès aux rubriques de RCP — mode hybride (texte structuré XML, PDF en repli).

À ce stade (étapes 2–3), seule la lecture du **texte structuré déjà ingéré** est implémentée.
Le téléchargement + cache + découpage du PDF (pour les ~19 % de produits au contenu structuré
vide) sera ajouté à l'étape 5. La fonction ci-dessous sert les rubriques disponibles en base et
signale proprement quand une rubrique existe mais est vide (→ futur repli PDF).
"""

from __future__ import annotations

import sqlite3

from .norm import normalize

# Rubriques « canoniques » exposées à l'utilisateur → fragments de titre officiel à apparier.
RUBRIQUES = {
    "posologie": "posologie",
    "contre-indications": "contre-indication",
    "effets indésirables": "effets indesirables",
    "precautions": "precautions particulieres d emploi",
    "interactions": "interactions",
    "temps d'attente": "temps d attente",
    "conservation": "duree de conservation",
    "indications": "indications d utilisation",
    "especes cibles": "especes cibles",
    "surdosage": "surdosage",
    "gestation": "gestation",
}


def rubrique_from_db(conn: sqlite3.Connection, med_id: int, rubrique: str) -> dict:
    """Extraction littérale d'une rubrique depuis les paragraphes RCP structurés.

    Renvoie un dict décrivant l'état : ``trouvee`` (texte présent), ``vide`` (rubrique présente
    mais sans contenu — candidate au repli PDF), ou ``absente`` (aucune rubrique de ce titre).
    """
    cible = RUBRIQUES.get(normalize(rubrique), normalize(rubrique))
    rows = conn.execute(
        "SELECT titre, ordre, contenu FROM rcp_paragraphe WHERE medicament_id = ? ORDER BY ordre",
        (med_id,),
    ).fetchall()
    if not rows:
        return {"etat": "aucun_rcp", "rubriques_disponibles": []}

    matched = [r for r in rows if cible in normalize(r["titre"])]
    disponibles = sorted({r["titre"] for r in rows if r["titre"]})
    if not matched:
        return {"etat": "absente", "rubriques_disponibles": disponibles}

    non_vides = [r for r in matched if (r["contenu"] or "").strip()]
    if not non_vides:
        return {
            "etat": "vide",
            "titres_apparies": [r["titre"] for r in matched],
            "rubriques_disponibles": disponibles,
        }
    return {
        "etat": "trouvee",
        "rubriques": [
            {"titre": r["titre"], "contenu": r["contenu"]} for r in non_vides
        ],
    }
