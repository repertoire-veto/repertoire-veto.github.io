"""Serveur MCP (FastMCP, transport stdio) exposant la base ANMV des médicaments vétérinaires.

Contraintes de sécurité clinique (cahier des charges §2) appliquées ici :
- aucune valeur inventée : un champ absent en base est renvoyé ``null`` ;
- aucune posologie reformulée : les rubriques de RCP sont renvoyées en extraction littérale ;
- traçabilité : chaque réponse embarque un bloc ``source`` ;
- fraîcheur : avertissement au-delà de 30 jours ;
- statut d'AMM affiché ; une spécialité non en vigueur est signalée en tête.

Aucun ``print`` : en transport stdio, stdout est réservé au protocole. Logging sur stderr.
"""

from __future__ import annotations

import logging
import sys

from mcp.server.fastmcp import FastMCP

from . import IRCP_URL
from . import db as dbm
from .db import connect
from .models import ABSENT, envelope
from .norm import normalize_substance
from .paths import db_path

logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(name)s: %(message)s")
log = logging.getLogger("anmv_mcp.server")

mcp = FastMCP("anmv")

DB_ABSENTE = {
    "erreur": "base_absente",
    "message": (
        "La base locale n'est pas encore construite. Lancer l'outil « mettre_a_jour_base » "
        "pour la télécharger et l'ingérer avant toute interrogation."
    ),
}


def _conn():
    """Connexion à la base active, ou None si la base n'est pas construite."""
    if not dbm.is_built(db_path()):
        return None
    return connect(db_path())


def _statut_bandeau(med) -> dict:
    """Bandeau de statut à placer en tête de fiche (contrainte §2.5)."""
    b = {
        "statut_amm": med["statut_libelle"] or ABSENT,
        "en_vigueur": bool(med["en_vigueur"]),
    }
    if not med["en_vigueur"]:
        b["avertissement"] = (
            "⚠️ AMM NON EN VIGUEUR — ne pas prescrire sur cette base ; vérifier l'IRCP."
        )
    return b


def _substances(conn, mid) -> list[dict]:
    out = []
    for r in dbm.substances_of(conn, mid):
        out.append(
            {
                "denomination": r["denomination"],
                "role": "substance active" if r["role"] == "sa" else "fraction de base active",
                "quantite": r["quantite"],
                "unite": r["unite"],
            }
        )
    return out


def _liste_courte(conn, ids: list[int], limite: int) -> dict:
    total = len(ids)
    resultats = []
    for mid in ids[:limite]:
        med = conn.execute("SELECT * FROM medicament WHERE id = ?", (mid,)).fetchone()
        resultats.append(
            {
                "nom": med["nom"],
                "numero": med["num"],
                "numero_amm": med["num_amm"],
                "titulaire": med["titulaire"],
                "forme": med["forme"],
                "substances": [s["denomination"] for s in dbm.substances_of(conn, mid)],
                "especes": dbm.especes_of(conn, mid),
                "statut_amm": med["statut_libelle"],
                "en_vigueur": bool(med["en_vigueur"]),
                "lien_rcp": med["lien_rcp"],
            }
        )
    return {
        "nombre_total_correspondances": total,
        "nombre_retourne": len(resultats),
        "tronque": total > len(resultats),
        "resultats": resultats,
    }


# --------------------------------------------------------------------------------------------------
# Outils cœur
# --------------------------------------------------------------------------------------------------
@mcp.tool()
def chercher_medicament(
    nom: str | None = None,
    substance: str | None = None,
    espece: str | None = None,
    forme: str | None = None,
    voie: str | None = None,
    titulaire: str | None = None,
    inclure_non_en_vigueur: bool = False,
    limite: int = 20,
) -> dict:
    """Recherche multicritère de spécialités vétérinaires (plein texte + filtres structurés).

    À utiliser pour trouver des spécialités par nom, substance active, espèce cible, forme, voie
    d'administration ou titulaire. Renvoie une liste courte (nom, n° AMM, titulaire, substances,
    espèces, statut, lien RCP) plafonnée par ``limite``, avec le nombre total de correspondances.
    Ne renvoie pas les rubriques de RCP (utiliser ``rcp_rubrique``) ni la fiche détaillée
    (utiliser ``fiche_medicament``). Par défaut, seules les AMM en vigueur sont retournées.
    """
    conn = _conn()
    if conn is None:
        return DB_ABSENTE
    try:
        limite = max(1, min(int(limite), 100))
        ids = dbm.search_ids(
            conn,
            nom=nom,
            substance=substance,
            espece=espece,
            forme=forme,
            voie=voie,
            titulaire=titulaire,
            inclure_non_en_vigueur=inclure_non_en_vigueur,
        )
        payload = _liste_courte(conn, ids, limite)
        payload["criteres"] = {
            k: v
            for k, v in {
                "nom": nom,
                "substance": substance,
                "espece": espece,
                "forme": forme,
                "voie": voie,
                "titulaire": titulaire,
                "inclure_non_en_vigueur": inclure_non_en_vigueur,
            }.items()
            if v
        }
        return envelope(payload, dbm.date_extraction(conn))
    finally:
        conn.close()


@mcp.tool()
def fiche_medicament(identifiant: str) -> dict:
    """Fiche complète d'une spécialité vétérinaire.

    ``identifiant`` accepte le numéro (7 chiffres), le numéro d'AMM, l'identifiant interne (src-id)
    ou le nom exact. Renvoie composition quantitative, espèces cibles, voies, présentations avec
    conditions de délivrance, codes GTIN, identifiants UE, statut d'AMM et dates, plus le lien RCP.
    Le statut d'AMM figure en tête ; une AMM non en vigueur est signalée. Aucun champ n'est
    inventé : un champ absent de la source vaut ``null``.
    """
    conn = _conn()
    if conn is None:
        return DB_ABSENTE
    try:
        med = dbm.medicament_row(conn, identifiant)
        if med is None:
            return envelope(
                {
                    "trouve": False,
                    "message": (
                        f"Aucune spécialité « {identifiant} » dans la base des AMM en vigueur. "
                        "Absence ≠ retrait : vérifier l'IRCP, source faisant foi."
                    ),
                    "source_faisant_foi": IRCP_URL,
                },
                dbm.date_extraction(conn),
            )
        mid = med["id"]
        presentations = [
            {
                "libelle": p["lib_mod"],
                "nombre_unites": p["nb_unit"],
                "presentation": p["presentation"],
                "condition_delivrance": p["condition_delivrance"],
                "conditionnement": p["lib_condp"],
            }
            for p in conn.execute(
                "SELECT * FROM presentation WHERE medicament_id = ?", (mid,)
            ).fetchall()
        ]
        gtins = [
            {
                "libelle": g["lib_mod"],
                "package_identifier": g["pack_id"],
                "code_gtin": g["code_gtin"],
            }
            for g in conn.execute(
                "SELECT * FROM gtin WHERE medicament_id = ?", (mid,)
            ).fetchall()
        ]
        atc = [
            r["code"]
            for r in conn.execute(
                "SELECT code FROM atcvet WHERE medicament_id = ?", (mid,)
            ).fetchall()
        ]
        fiche = {
            "trouve": True,
            "statut": _statut_bandeau(med),
            "nom": med["nom"],
            "numero": med["num"],
            "numero_amm": med["num_amm"],
            "titulaire": med["titulaire"],
            "nature": med["nature"],
            "type_procedure": med["type_proc"],
            "forme_pharmaceutique": med["forme"],
            "date_amm": med["date_amm"],
            "composition": _substances(conn, mid),
            "especes_cibles": dbm.especes_of(conn, mid),
            "voies_administration": dbm.voies_of(conn, mid),
            "presentations": presentations,
            "codes_gtin": gtins,
            "codes_atcvet": atc,
            "identifiants_ue": {
                "permanent_identifier": med["perm_id"],
                "product_identifier": med["prod_id"],
            },
            "rcp": {"date_maj": med["maj_rcp"], "lien": med["lien_rcp"]},
        }
        return envelope(fiche, dbm.date_extraction(conn), url_rcp=med["lien_rcp"])
    finally:
        conn.close()


@mcp.tool()
def medicaments_par_substance(
    substance: str, espece: str | None = None, voie: str | None = None
) -> dict:
    """Toutes les spécialités contenant une substance active donnée.

    C'est l'outil du « qu'est-ce que je peux prescrire à la place » : indiquer une molécule
    (ex. « méloxicam ») et, en option, restreindre à une espèce et/ou une voie. Renvoie la liste
    courte des spécialités en vigueur correspondantes. La dénomination officielle de la substance
    trouvée est rappelée. Ne se prononce pas sur la légalité de la prescription (cascade) : il
    constate ce qui est autorisé.
    """
    conn = _conn()
    if conn is None:
        return DB_ABSENTE
    try:
        ids = dbm.search_ids(conn, substance=substance, espece=espece, voie=voie)
        payload = _liste_courte(conn, ids, 100)
        # Dénominations officielles réellement appariées (transparence sur la normalisation).
        sub_norm = normalize_substance(substance)
        denos = conn.execute(
            "SELECT DISTINCT s.denomination FROM substance s "
            "WHERE s.denomination_norm = ? OR s.denomination_norm LIKE ? ORDER BY s.denomination",
            (sub_norm, f"%{sub_norm}%"),
        ).fetchall()
        payload["substance_recherchee"] = substance
        payload["denominations_officielles_appariees"] = [d["denomination"] for d in denos]
        if espece:
            payload["espece"] = espece
        if voie:
            payload["voie"] = voie
        return envelope(payload, dbm.date_extraction(conn))
    finally:
        conn.close()


# --------------------------------------------------------------------------------------------------
# Outils d'état / maintenance
# --------------------------------------------------------------------------------------------------
@mcp.tool()
def etat_base() -> dict:
    """État de la base locale : millésime des données, ressource, volumétrie, date d'ingestion.

    À utiliser pour vérifier la fraîcheur et la disponibilité avant d'interpréter les autres
    réponses. N'effectue aucun accès réseau.
    """
    conn = _conn()
    if conn is None:
        return DB_ABSENTE
    try:
        meta = {r["cle"]: r["valeur"] for r in conn.execute("SELECT cle, valeur FROM meta")}
        nb = conn.execute("SELECT count(*) AS n FROM medicament").fetchone()["n"]
        nb_rcp = conn.execute(
            "SELECT count(DISTINCT medicament_id) AS n FROM rcp_paragraphe "
            "WHERE trim(contenu) <> ''"
        ).fetchone()["n"]
        payload = {
            "nb_medicaments": nb,
            "nb_medicaments_avec_rcp_texte": nb_rcp,
            "date_reference": meta.get("date_reference"),
            "resource_id": meta.get("resource_id"),
            "resource_titre": meta.get("resource_titre"),
            "resource_last_modified": meta.get("resource_last_modified"),
            "date_ingestion": meta.get("date_ingestion"),
        }
        return envelope(payload, meta.get("date_extraction_donnees"))
    finally:
        conn.close()


@mcp.tool()
def mettre_a_jour_base(forcer: bool = False) -> dict:
    """Vérifie la ressource distante et réingère si elle est plus récente (ou si ``forcer``).

    Effectue un accès réseau à data.gouv, télécharge l'archive V2 et reconstruit la base de façon
    atomique. Renvoie un résumé (nouvelles AMM, AMM disparues, RCP modifiés). À lancer si la base
    est absente ou périmée. Peut prendre quelques minutes.
    """
    from .ingest import rebuild  # import tardif : httpx/py7zr non requis pour une simple lecture

    try:
        return rebuild(force=forcer)
    except Exception as exc:  # noqa: BLE001 — on renvoie l'erreur au client, pas de print
        log.exception("Échec de mise à jour")
        return {"erreur": "mise_a_jour_echouee", "message": str(exc)}


def main() -> None:
    """Point d'entrée du script console (transport stdio)."""
    mcp.run()


if __name__ == "__main__":
    main()
