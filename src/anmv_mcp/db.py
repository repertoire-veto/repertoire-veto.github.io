"""Schéma SQLite, connexion et requêtes de lecture.

Le schéma est dérivé du XSD réel du jeu V2 (voir ``reconnaissance/``). Les dimensions ``term-*``
du XML sont résolues à l'ingestion vers leur libellé de référence et stockées dénormalisées pour
des réponses directes, tout en gardant les tables de liaison pour les recherches croisées.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from .norm import normalize, normalize_substance, species_variants

SCHEMA = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE meta (
    cle    TEXT PRIMARY KEY,
    valeur TEXT
);

CREATE TABLE medicament (
    id             INTEGER PRIMARY KEY,      -- src-id
    num            TEXT,                     -- numéro (7 chiffres)
    nom            TEXT NOT NULL,
    nom_norm       TEXT,                     -- nom normalisé (recherche insensible aux accents)
    num_amm        TEXT,                     -- numéro d'AMM (FR/V/… ou UE), optionnel
    titulaire      TEXT,
    nature         TEXT,
    type_proc      TEXT,
    statut_code    INTEGER,
    statut_libelle TEXT,
    en_vigueur     INTEGER NOT NULL DEFAULT 1,
    date_amm       TEXT,
    forme          TEXT,
    perm_id        TEXT,
    prod_id        TEXT,
    maj_rcp        TEXT,
    lien_rcp       TEXT
);
CREATE INDEX idx_med_num ON medicament(num);
CREATE INDEX idx_med_nom ON medicament(nom);
CREATE INDEX idx_med_nomnorm ON medicament(nom_norm);

CREATE TABLE substance (
    id                INTEGER PRIMARY KEY,   -- term-sa
    denomination      TEXT NOT NULL,
    denomination_norm TEXT
);
CREATE INDEX idx_sub_norm ON substance(denomination_norm);

CREATE TABLE composition (
    medicament_id INTEGER NOT NULL REFERENCES medicament(id),
    substance_id  INTEGER REFERENCES substance(id),
    role          TEXT,                      -- 'sa' (substance active) | 'fraction' (base active)
    quantite      TEXT,
    unite         TEXT
);
CREATE INDEX idx_compo_med ON composition(medicament_id);
CREATE INDEX idx_compo_sub ON composition(substance_id);

CREATE TABLE espece (
    id           INTEGER PRIMARY KEY,        -- term-esp
    libelle      TEXT NOT NULL,
    libelle_norm TEXT
);
CREATE INDEX idx_esp_norm ON espece(libelle_norm);

CREATE TABLE medicament_espece (
    medicament_id INTEGER NOT NULL REFERENCES medicament(id),
    espece_id     INTEGER NOT NULL REFERENCES espece(id),
    PRIMARY KEY (medicament_id, espece_id)
);
CREATE INDEX idx_me_esp ON medicament_espece(espece_id);

CREATE TABLE voie (
    id      INTEGER PRIMARY KEY,             -- term-va
    libelle TEXT NOT NULL
);

CREATE TABLE medicament_voie (
    medicament_id INTEGER NOT NULL REFERENCES medicament(id),
    voie_id       INTEGER NOT NULL REFERENCES voie(id),
    espece_id     INTEGER REFERENCES espece(id)
);
CREATE INDEX idx_mv_med ON medicament_voie(medicament_id);
CREATE INDEX idx_mv_voie ON medicament_voie(voie_id);

CREATE TABLE presentation (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    medicament_id         INTEGER NOT NULL REFERENCES medicament(id),
    lib_mod               TEXT,
    nb_unit               TEXT,
    presentation          TEXT,              -- libellé term-pres
    condition_delivrance  TEXT,              -- libellé term-cd
    lib_condp             TEXT
);
CREATE INDEX idx_pres_med ON presentation(medicament_id);

CREATE TABLE gtin (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    medicament_id INTEGER NOT NULL REFERENCES medicament(id),
    lib_mod       TEXT,
    pack_id       TEXT,
    code_gtin     TEXT
);
CREATE INDEX idx_gtin_med ON gtin(medicament_id);

CREATE TABLE temps_attente (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    medicament_id INTEGER NOT NULL REFERENCES medicament(id),
    espece_id     INTEGER REFERENCES espece(id),
    voie_id       INTEGER REFERENCES voie(id),
    denree        TEXT,
    valeur        TEXT,
    unite         TEXT
);
CREATE INDEX idx_ta_med ON temps_attente(medicament_id);

CREATE TABLE atcvet (
    medicament_id INTEGER NOT NULL REFERENCES medicament(id),
    code          TEXT
);
CREATE INDEX idx_atc_med ON atcvet(medicament_id);

CREATE TABLE rcp_paragraphe (
    medicament_id INTEGER NOT NULL REFERENCES medicament(id),
    term_titre    INTEGER,
    titre         TEXT,
    ordre         INTEGER,
    contenu       TEXT
);
CREATE INDEX idx_rcp_med ON rcp_paragraphe(medicament_id);

-- Recherche plein texte (accents retirés dans les colonnes indexées pour être insensible).
CREATE VIRTUAL TABLE medicament_fts USING fts5(
    nom, titulaire, substances, forme,
    content=''
);
"""

# Codes term-stat-auto en vigueur (repris de models pour éviter un import circulaire à l'ingestion).
STATUTS_EN_VIGUEUR = {1, 3, 4, 21}


def connect(path: str | Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def create_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)


def is_built(path: str | Path) -> bool:
    """La base existe-t-elle et contient-elle au moins la table meta renseignée ?"""
    p = Path(path)
    if not p.exists():
        return False
    try:
        conn = connect(p)
        row = conn.execute(
            "SELECT count(*) FROM sqlite_master WHERE type='table' AND name='medicament'"
        ).fetchone()
        conn.close()
        return bool(row and row[0])
    except sqlite3.DatabaseError:
        return False


def get_meta(conn: sqlite3.Connection, cle: str, default: str | None = None) -> str | None:
    row = conn.execute("SELECT valeur FROM meta WHERE cle = ?", (cle,)).fetchone()
    return row["valeur"] if row else default


def date_extraction(conn: sqlite3.Connection) -> str | None:
    return get_meta(conn, "date_extraction_donnees")


# --------------------------------------------------------------------------------------------------
# Résolution d'espèces (avec synonymes)
# --------------------------------------------------------------------------------------------------
def resolve_espece_ids(conn: sqlite3.Connection, terme: str) -> list[int]:
    """Ids d'espèces correspondant à un terme utilisateur, synonymes inclus."""
    variants = species_variants(terme)
    if not variants:
        return []
    # Appariement exact sur le libellé normalisé OU inclusion du terme comme mot.
    rows = conn.execute("SELECT id, libelle_norm FROM espece").fetchall()
    out = []
    for r in rows:
        ln = r["libelle_norm"] or ""
        toks = set(ln.split())
        if ln in variants or (variants & toks):
            out.append(r["id"])
    return out


# --------------------------------------------------------------------------------------------------
# Chargement d'un médicament complet
# --------------------------------------------------------------------------------------------------
def medicament_row(conn: sqlite3.Connection, identifiant: str) -> sqlite3.Row | None:
    """Retrouve un médicament par numéro (7 chiffres), numéro d'AMM, src-id ou nom exact."""
    ident = identifiant.strip()
    # 1) numéro exact
    row = conn.execute("SELECT * FROM medicament WHERE num = ?", (ident,)).fetchone()
    if row:
        return row
    # 2) src-id numérique
    if ident.isdigit():
        row = conn.execute("SELECT * FROM medicament WHERE id = ?", (int(ident),)).fetchone()
        if row:
            return row
    # 3) numéro d'AMM
    row = conn.execute("SELECT * FROM medicament WHERE num_amm = ?", (ident,)).fetchone()
    if row:
        return row
    # 4) nom exact insensible à la casse
    row = conn.execute("SELECT * FROM medicament WHERE lower(nom) = lower(?)", (ident,)).fetchone()
    if row:
        return row
    # 5) nom exact insensible aux accents (via la forme normalisée)
    n = normalize(ident)
    if n:
        row = conn.execute("SELECT * FROM medicament WHERE nom_norm = ?", (n,)).fetchone()
        if row:
            return row
    return None


def substances_of(conn: sqlite3.Connection, med_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT s.denomination, c.role, c.quantite, c.unite "
        "FROM composition c JOIN substance s ON s.id = c.substance_id "
        "WHERE c.medicament_id = ? ORDER BY c.role DESC, s.denomination",
        (med_id,),
    ).fetchall()


def especes_of(conn: sqlite3.Connection, med_id: int) -> list[str]:
    rows = conn.execute(
        "SELECT e.libelle FROM medicament_espece me JOIN espece e ON e.id = me.espece_id "
        "WHERE me.medicament_id = ? ORDER BY e.libelle",
        (med_id,),
    ).fetchall()
    return [r["libelle"] for r in rows]


def voies_of(conn: sqlite3.Connection, med_id: int) -> list[str]:
    rows = conn.execute(
        "SELECT DISTINCT v.libelle FROM medicament_voie mv JOIN voie v ON v.id = mv.voie_id "
        "WHERE mv.medicament_id = ? ORDER BY v.libelle",
        (med_id,),
    ).fetchall()
    return [r["libelle"] for r in rows]


# --------------------------------------------------------------------------------------------------
# Recherche
# --------------------------------------------------------------------------------------------------
def _fts_query(term: str) -> str:
    """Construit une requête FTS5 sûre : chaque mot normalisé en préfixe, combinés en ET."""
    toks = [t for t in normalize(term).split() if t]
    if not toks:
        return ""
    return " ".join(f'"{t}"*' for t in toks)


def fts_ids(conn: sqlite3.Connection, column: str, term: str) -> set[int] | None:
    """Ids appariés par FTS sur une colonne (nom/titulaire/substances/forme). None si terme vide."""
    q = _fts_query(term)
    if not q:
        return None
    rows = conn.execute(
        "SELECT rowid FROM medicament_fts WHERE medicament_fts MATCH ?",
        (f"{column}:{q}",),
    ).fetchall()
    return {r["rowid"] for r in rows}


def substance_ids(conn: sqlite3.Connection, substance: str) -> set[int]:
    """Ids des médicaments contenant une substance (appariement sur la forme normalisée)."""
    n = normalize_substance(substance)
    if not n:
        return set()
    rows = conn.execute(
        "SELECT DISTINCT c.medicament_id FROM composition c "
        "JOIN substance s ON s.id = c.substance_id "
        "WHERE s.denomination_norm = ? OR s.denomination_norm LIKE ?",
        (n, f"%{n}%"),
    ).fetchall()
    return {r["medicament_id"] for r in rows}


def espece_med_ids(conn: sqlite3.Connection, espece: str) -> set[int]:
    ids = resolve_espece_ids(conn, espece)
    if not ids:
        return set()
    ph = ",".join("?" * len(ids))
    rows = conn.execute(
        f"SELECT DISTINCT medicament_id FROM medicament_espece WHERE espece_id IN ({ph})", ids
    ).fetchall()
    return {r["medicament_id"] for r in rows}


def voie_med_ids(conn: sqlite3.Connection, voie: str) -> set[int]:
    n = normalize(voie)
    if not n:
        return set()
    rows = conn.execute(
        "SELECT DISTINCT mv.medicament_id FROM medicament_voie mv JOIN voie v ON v.id = mv.voie_id "
        "WHERE v.libelle LIKE ? COLLATE NOCASE OR lower(v.libelle) LIKE ?",
        (f"%{voie}%", f"%{n}%"),
    ).fetchall()
    return {r["medicament_id"] for r in rows}


def search_ids(
    conn: sqlite3.Connection,
    *,
    nom: str | None = None,
    substance: str | None = None,
    espece: str | None = None,
    forme: str | None = None,
    voie: str | None = None,
    titulaire: str | None = None,
    inclure_non_en_vigueur: bool = False,
) -> list[int]:
    """Intersection des critères fournis. Renvoie des ids triés par nom."""
    sets: list[set[int]] = []
    if nom:
        s = fts_ids(conn, "nom", nom)
        sets.append(s if s is not None else set())
    if titulaire:
        s = fts_ids(conn, "titulaire", titulaire)
        sets.append(s if s is not None else set())
    if forme:
        s = fts_ids(conn, "forme", forme)
        sets.append(s if s is not None else set())
    if substance:
        sets.append(substance_ids(conn, substance))
    if espece:
        sets.append(espece_med_ids(conn, espece))
    if voie:
        sets.append(voie_med_ids(conn, voie))

    if sets:
        candidate = set.intersection(*sets) if len(sets) > 1 else sets[0]
    else:
        candidate = None  # aucun critère → tout

    where = []
    params: list = []
    if candidate is not None:
        if not candidate:
            return []
        ph = ",".join("?" * len(candidate))
        where.append(f"id IN ({ph})")
        params.extend(candidate)
    if not inclure_non_en_vigueur:
        where.append("en_vigueur = 1")
    sql = "SELECT id FROM medicament"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY nom"
    return [r["id"] for r in conn.execute(sql, params).fetchall()]
