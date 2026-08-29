"""Objets de sortie et blocs transverses (source, fraîcheur) communs à tous les outils.

Ces helpers matérialisent les contraintes de sécurité clinique du cahier des charges :
- §2.3 traçabilité : chaque réponse embarque un bloc ``source`` ;
- §2.4 fraîcheur : au-delà de 30 jours, un ``avertissement_fraicheur`` est ajouté.
"""

from __future__ import annotations

from datetime import date, datetime

from . import IRCP_URL, SOURCE_ATTRIBUTION

FRESHNESS_MAX_DAYS = 30

# Codes term-stat-auto considérés « AMM en vigueur » (les seuls présents dans le jeu public).
STATUTS_EN_VIGUEUR = {1, 3, 4, 21}

ABSENT = "absent de la source"


def parse_dataset_date(value: str | None) -> date | None:
    """Extrait la date d'un ``date-jeu-de-donnees`` (formats ISO ou ``JJ/MM/AAAA hh:mm:ss``)."""
    if not value:
        return None
    v = value.strip()
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y"):
        try:
            return datetime.strptime(v, fmt).date()
        except ValueError:
            continue
    # Dernier recours : les 10 premiers caractères ISO.
    try:
        return date.fromisoformat(v[:10])
    except ValueError:
        return None


def source_block(date_extraction: str | None, url_rcp: str | None = None) -> dict:
    """Bloc ``source`` à joindre à toute réponse d'outil."""
    return {
        "source": SOURCE_ATTRIBUTION,
        "licence": "Creative Commons Attribution (CC-BY)",
        "date_extraction_donnees": date_extraction or ABSENT,
        "url_rcp": url_rcp,
    }


def freshness_warning(date_extraction: str | None, today: date | None = None) -> dict | None:
    """Avertit si les données locales datent de plus de 30 jours ; sinon ``None``."""
    d = parse_dataset_date(date_extraction)
    if d is None:
        return {
            "message": "Date d'extraction des données inconnue : fraîcheur non vérifiable.",
            "source_faisant_foi": IRCP_URL,
        }
    today = today or date.today()
    age = (today - d).days
    if age > FRESHNESS_MAX_DAYS:
        return {
            "message": (
                f"Données locales datées du {d.isoformat()} ({age} jours). "
                "Au-delà de 30 jours : vérifier la source faisant foi (IRCP) avant toute décision."
            ),
            "date_donnees": d.isoformat(),
            "age_jours": age,
            "source_faisant_foi": IRCP_URL,
        }
    return None


def envelope(payload: dict, date_extraction: str | None, url_rcp: str | None = None) -> dict:
    """Enveloppe standard : contenu métier + bloc source + éventuel avertissement de fraîcheur."""
    out = dict(payload)
    out["source"] = source_block(date_extraction, url_rcp)
    warn = freshness_warning(date_extraction)
    if warn:
        out["avertissement_fraicheur"] = warn
    return out
