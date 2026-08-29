"""Normalisation pour la recherche et synonymes d'espèces.

La dénomination officielle des substances et le libellé officiel des espèces sont **toujours**
conservés et affichés tels quels (contrainte §2 : aucune donnée transformée présentée comme
source). La normalisation ci-dessous ne sert QU'À la recherche (indexation, appariement).
"""

from __future__ import annotations

import unicodedata


def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def normalize(s: str | None) -> str:
    """Minuscules, sans accents, ponctuation réduite à des espaces, espaces compactés."""
    if not s:
        return ""
    s = strip_accents(s).lower()
    out = []
    for ch in s:
        out.append(ch if (ch.isalnum() or ch.isspace()) else " ")
    return " ".join("".join(out).split())


# Mentions de sel / forme fréquemment accolées à une DCI. Retirées uniquement pour l'appariement
# d'une substance, jamais pour l'affichage.
_SALT_TOKENS = {
    "chlorhydrate",
    "bromhydrate",
    "sulfate",
    "phosphate",
    "acetate",
    "citrate",
    "maleate",
    "besilate",
    "besylate",
    "tartrate",
    "fumarate",
    "succinate",
    "mesilate",
    "napsylate",
    "embonate",
    "pamoate",
    "gluconate",
    "lactate",
    "sodique",
    "sodium",
    "potassique",
    "calcique",
    "hydrate",
    "hydratee",
    "monohydrate",
    "monohydratee",
    "dihydrate",
    "dihydratee",
    "trihydrate",
    "trihydratee",
    "hemihydrate",
    "hemihydratee",
    "sesquihydrate",
    "anhydre",
    "base",
    "de",
    "d",
    "du",
    "la",
    "le",
    "l",
}


def normalize_substance(s: str | None) -> str:
    """Forme normalisée d'une substance, sels et mots de liaison retirés, pour la recherche."""
    toks = [t for t in normalize(s).split() if t not in _SALT_TOKENS]
    return " ".join(toks)


# Synonymes d'espèces : clé canonique -> variantes normalisées. Le libellé officiel dans
# ``term-esp`` est très hétérogène (Chat/Chatte, Chien/Chienne, Canin…). L'appariement d'une
# requête « chat » doit couvrir ces variantes. On reste volontairement conservateur : on n'inclut
# PAS les catégories génériques (« Animaux de compagnie », « Carnivores ») dans une espèce précise,
# car elles ne prouvent pas l'autorisation pour cette espèce en particulier.
SPECIES_SYNONYMS: dict[str, set[str]] = {
    "chat": {"chat", "chatte", "chats", "felin", "felins", "feline", "felines"},
    "chien": {"chien", "chienne", "chiens", "chiennes", "canin", "canins", "canine", "canines"},
    "cheval": {
        "cheval",
        "chevaux",
        "jument",
        "juments",
        "poulain",
        "equide",
        "equides",
        "equin",
        "equins",
        "cheval de sport et de course",
    },
    "bovin": {"bovin", "bovins", "vache", "vaches", "veau", "veaux", "genisse", "taureau"},
    "vache": {"vache", "vaches", "bovin", "bovins"},
    "porcin": {"porcin", "porcins", "porc", "porcs", "truie", "truies", "porcelet", "porcelets"},
    "porc": {"porc", "porcs", "porcin", "porcins"},
    "lapin": {"lapin", "lapins", "lapine", "lapin de chair", "lapin reproducteur"},
    "ovin": {"ovin", "ovins", "mouton", "moutons", "brebis", "agneau", "agneaux"},
    "mouton": {"mouton", "moutons", "ovin", "ovins", "brebis"},
    "caprin": {"caprin", "caprins", "chevre", "chevres", "chevreau", "bouc"},
    "chevre": {"chevre", "chevres", "caprin", "caprins", "chevreau"},
    "furet": {"furet", "furets"},
    "poule": {"poule", "poules", "poulet", "poulets", "volaille", "volailles", "poule pondeuse"},
    "abeille": {"abeille", "abeilles"},
}


def species_variants(user_term: str) -> set[str]:
    """Variantes normalisées à apparier pour un terme d'espèce saisi par l'utilisateur.

    Renvoie au minimum le terme normalisé lui-même ; ajoute le groupe de synonymes si le terme
    correspond (par sa clé canonique ou en appartenant à un groupe).
    """
    n = normalize(user_term)
    variants = {n} if n else set()
    if n in SPECIES_SYNONYMS:
        variants |= SPECIES_SYNONYMS[n]
    for key, grp in SPECIES_SYNONYMS.items():
        if n == key or n in grp:
            variants |= grp
    return variants
