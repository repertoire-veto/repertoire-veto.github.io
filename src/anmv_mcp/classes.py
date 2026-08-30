"""Familles thérapeutiques cliniques dérivées du code ATCvet.

Permet de chercher par **type de médicament** (« un antibiotique pour NAC ») sans connaître de nom
ni de molécule. Le classement n'invente rien : il regroupe les codes ATCvet officiels (WHO ATCvet,
préfixe Q) présents dans la source en familles parlantes pour la pratique. Un même médicament peut
appartenir à plusieurs familles (ex. antibiotique dermatologique). Sans code ATCvet exploitable, le
médicament n'est rattaché à aucune famille (« Non classé » côté interface).

Référence : structure ATCvet — 1er niveau = groupe anatomique (Q + lettre), 2e niveau = sous-groupe
thérapeutique (Q + lettre + 2 chiffres).
"""

from __future__ import annotations

# Liste ORDONNÉE (clé, libellé, préfixes ATCvet). L'ordre est celui du menu déroulant.
ATCVET_FAMILIES: list[tuple[str, str, tuple[str, ...]]] = [
    ("antibiotiques", "Antibiotiques (antibactériens)",
     ("QJ01", "QJ51", "QA07A", "QG01A", "QG51", "QS01A", "QD06")),
    ("ains", "Anti-inflammatoires (AINS)",
     ("QM01A",)),
    ("corticoides", "Corticoïdes (anti-inflammatoires stéroïdiens)",
     ("QH02", "QD07", "QS01B", "QS02B", "QS03B")),
    ("antalgiques", "Antalgiques / analgésiques",
     ("QN02",)),
    ("anesthesiques", "Anesthésiques et sédatifs",
     ("QN01", "QN03", "QN04", "QN05")),
    ("apar_externes", "Antiparasitaires externes (puces, tiques…)",
     ("QP53", "QP54")),
    ("vermifuges", "Vermifuges (antiparasitaires internes)",
     ("QP52", "QP54")),
    ("antiprotozoaires", "Antiprotozoaires / anticoccidiens",
     ("QP51",)),
    ("antifongiques", "Antifongiques",
     ("QJ02", "QD01")),
    ("vaccins", "Vaccins et produits immunologiques",
     ("QI",)),
    ("cardiovasculaire", "Cardiovasculaire",
     ("QC",)),
    ("digestif", "Digestif et métabolisme",
     ("QA",)),
    ("hormones", "Hormones et reproduction",
     ("QG", "QH01", "QH03", "QH04")),
    ("dermatologie", "Dermatologie (topiques)",
     ("QD",)),
    ("ophtalmo_oto", "Ophtalmologie / otologie",
     ("QS",)),
    ("respiratoire", "Respiratoire",
     ("QR",)),
    ("onco_immuno", "Anticancéreux / immunomodulateurs",
     ("QL",)),
]

# Index préfixe → clés, trié par longueur de préfixe décroissante (appariement le plus spécifique).
_PREFIXES: list[tuple[str, str]] = sorted(
    ((p, key) for key, _lib, prefs in ATCVET_FAMILIES for p in prefs),
    key=lambda t: len(t[0]),
    reverse=True,
)


def classify(codes: list[str] | None) -> list[str]:
    """Familles (clés) d'un médicament d'après ses codes ATCvet. Liste dédupliquée, ordonnée."""
    keys: set[str] = set()
    for code in codes or []:
        c = (code or "").upper()
        for prefix, key in _PREFIXES:
            if c.startswith(prefix):
                keys.add(key)
    # Conserver l'ordre de déclaration.
    order = {key: i for i, (key, _l, _p) in enumerate(ATCVET_FAMILIES)}
    return sorted(keys, key=lambda k: order[k])


def families_for_menu() -> list[list[str]]:
    """[[clé, libellé], …] dans l'ordre d'affichage, pour alimenter le menu déroulant."""
    return [[key, lib] for key, lib, _p in ATCVET_FAMILIES]
