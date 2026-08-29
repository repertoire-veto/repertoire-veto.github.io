"""Ingestion : découverte data.gouv → archive 7z V2 → parsing XML streaming → SQLite.

Reconstruction **idempotente et atomique** : la base est bâtie dans un fichier temporaire puis
basculée sur la base active en une opération. Jamais de base à moitié écrite.

Tout le logging va sur **stderr** (stdout est réservé au protocole MCP en transport stdio).
"""

from __future__ import annotations

import logging
import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import httpx
import py7zr
from lxml import etree

from . import DATASET_PAGE
from .db import STATUTS_EN_VIGUEUR, connect, create_schema, is_built
from .norm import normalize, normalize_substance
from .paths import db_path, download_dir

log = logging.getLogger("anmv_mcp.ingest")

DATASET_SLUG = "base-de-donnees-publique-des-medicaments-veterinaires-autorises-en-france-1"
API_DATASET = f"https://www.data.gouv.fr/api/1/datasets/{DATASET_SLUG}/"
API_RESOURCE = "https://www.data.gouv.fr/api/1/datasets/r/{rid}"
# En-tête HTTP : ASCII strict (pas d'accent).
USER_AGENT = "anmv-mcp/0.1 (usage veterinaire individuel)"

# Dimensions de référence à charger depuis le fichier `-d` (donnees-reference-group).
REF_DIMENSIONS = (
    "term-nat",
    "term-tit",
    "term-typ-proc",
    "term-stat-auto",
    "term-fp",
    "term-esp",
    "term-sa",
    "term-va",
    "term-cd",
    "term-denr",
    "term-pres",
    "term-unite",
    "term-titre",
)


class IngestError(RuntimeError):
    pass


# --------------------------------------------------------------------------------------------------
# Découverte des ressources
# --------------------------------------------------------------------------------------------------
def fetch_dataset_meta(client: httpx.Client) -> dict:
    r = client.get(API_DATASET)
    r.raise_for_status()
    return r.json()


def list_resources(meta: dict) -> list[dict]:
    """Tableau simplifié titre/format/date/id des ressources (pour la note de reconnaissance)."""
    out = []
    for res in meta.get("resources", []):
        out.append(
            {
                "id": res.get("id"),
                "titre": res.get("title"),
                "format": res.get("format"),
                "last_modified": res.get("last_modified"),
                "filesize": res.get("filesize"),
            }
        )
    return out


def find_v2_archive(meta: dict) -> dict:
    """Sélectionne la ressource « Base … (XML V2) » (l'archive 7z des produits).

    On écarte explicitement la ressource de référence séparée (périmée), les descriptions XSD et
    les notices. Choix fondé sur les métadonnées, pas d'URL codée en dur.
    """
    candidates = []
    for res in meta.get("resources", []):
        title = (res.get("title") or "").lower()
        fmt = (res.get("format") or "").lower()
        if "v2" not in title:
            continue
        if any(x in title for x in ("référence", "reference", "description", "notice")):
            continue
        if "excel" in title or fmt in ("xls", "xlsx"):
            continue
        # La ressource principale est publiée en « xml » (archive 7z servie sous ce format).
        if fmt in ("xml", "7z") or "base de données" in title:
            candidates.append(res)
    if not candidates:
        raise IngestError("Ressource « XML V2 » introuvable dans le jeu de données data.gouv.")
    # En cas d'ambiguïté, la plus récemment modifiée.
    candidates.sort(key=lambda r: r.get("last_modified") or "", reverse=True)
    return candidates[0]


# --------------------------------------------------------------------------------------------------
# Téléchargement + extraction de l'archive
# --------------------------------------------------------------------------------------------------
def download_resource(client: httpx.Client, rid: str, dest: Path) -> Path:
    url = API_RESOURCE.format(rid=rid)
    log.info("Téléchargement ressource %s", rid)
    with client.stream("GET", url) as r:
        r.raise_for_status()
        with open(dest, "wb") as f:
            for chunk in r.iter_bytes(chunk_size=1 << 16):
                f.write(chunk)
    return dest


def _root_tag(path: Path) -> str | None:
    """Nom de l'élément racine d'un fichier XML (sans tout charger)."""
    for _, el in etree.iterparse(str(path), events=("start",)):
        return el.tag
    return None


def extract_archive(archive: Path, workdir: Path) -> tuple[Path, Path]:
    """Extrait l'archive 7z et renvoie (fichier_produits, fichier_reference)."""
    with open(archive, "rb") as f:
        magic = f.read(6)
    if magic[:2] != b"7z":
        raise IngestError(
            "La ressource principale n'est pas une archive 7z attendue "
            f"(signature {magic!r}). Vérifier le jeu de données : {DATASET_PAGE}"
        )
    out = workdir / "extract"
    if out.exists():
        for p in out.glob("*"):
            p.unlink()
    out.mkdir(parents=True, exist_ok=True)
    with py7zr.SevenZipFile(archive, "r") as z:
        z.extractall(path=str(out))

    produits = reference = None
    for p in out.glob("*.xml"):
        root = _root_tag(p)
        if root == "medicinal-product-group":
            produits = p
        elif root == "donnees-reference-group":
            reference = p
    if produits is None or reference is None:
        raise IngestError(
            f"Archive inattendue : produits={produits}, reference={reference}. "
            "Fichiers extraits : " + ", ".join(p.name for p in out.glob('*'))
        )
    return produits, reference


# --------------------------------------------------------------------------------------------------
# Parsing de la table de référence
# --------------------------------------------------------------------------------------------------
def parse_reference(path: Path) -> dict[str, dict[int, str]]:
    """Charge chaque dimension ``term-*`` en {code: libellé}."""
    tree = etree.parse(str(path))
    root = tree.getroot()
    refs: dict[str, dict[int, str]] = {}
    for dim in REF_DIMENSIONS:
        grp = root.find(dim)
        table: dict[int, str] = {}
        if grp is not None:
            for entry in grp.findall("entry"):
                code = entry.findtext("source-code")
                desc = entry.findtext("source-desc")
                if code is None or desc is None:
                    continue
                try:
                    table[int(code)] = desc.strip()
                except ValueError:
                    continue
        refs[dim] = table
    return refs


def reference_date(path: Path) -> str | None:
    """Date du jeu de référence, lue dans le commentaire d'en-tête si présent."""
    with open(path, "rb") as f:
        head = f.read(400).decode("utf-8", "replace")
    marker = "Jeu de données du "
    if marker in head:
        return head.split(marker, 1)[1].split("-->", 1)[0].strip()
    return None


# --------------------------------------------------------------------------------------------------
# Remplissage de la base
# --------------------------------------------------------------------------------------------------
def _text(el, tag: str) -> str | None:
    v = el.findtext(tag)
    if v is None:
        return None
    v = v.strip()
    return v or None


def _int(el, tag: str) -> int | None:
    v = _text(el, tag)
    if v is None:
        return None
    try:
        return int(v)
    except ValueError:
        return None


def _load_reference_tables(conn: sqlite3.Connection, refs: dict[str, dict[int, str]]) -> None:
    """Pré-charge substance, espece, voie depuis les listes de référence complètes."""
    conn.executemany(
        "INSERT INTO substance(id, denomination, denomination_norm) VALUES (?,?,?)",
        [(c, d, normalize_substance(d)) for c, d in refs["term-sa"].items()],
    )
    conn.executemany(
        "INSERT INTO espece(id, libelle, libelle_norm) VALUES (?,?,?)",
        [(c, d, normalize(d)) for c, d in refs["term-esp"].items()],
    )
    conn.executemany(
        "INSERT INTO voie(id, libelle) VALUES (?,?)",
        list(refs["term-va"].items()),
    )


def _fill(conn: sqlite3.Connection, produits: Path, refs: dict[str, dict[int, str]]) -> int:
    tit = refs["term-tit"]
    nat = refs["term-nat"]
    proc = refs["term-typ-proc"]
    stat = refs["term-stat-auto"]
    fp = refs["term-fp"]
    esp = refs["term-esp"]
    cd = refs["term-cd"]
    denr = refs["term-denr"]
    pres = refs["term-pres"]
    unite = refs["term-unite"]
    titre = refs["term-titre"]

    _load_reference_tables(conn, refs)
    # Espèces/voies pouvant apparaître dans le XML mais absentes de la référence : on les ajoutera
    # à la volée. On garde en mémoire ce qui est déjà inséré.
    known_esp = set(esp.keys())
    known_voie = set(refs["term-va"].keys())
    known_sub = set(refs["term-sa"].keys())

    n = 0
    ctx = etree.iterparse(str(produits), events=("end",), tag="medicinal-product")
    for _, el in ctx:
        mid = _int(el, "src-id")
        if mid is None:
            el.clear()
            continue
        statut_code = _int(el, "term-stat-auto")
        nom = _text(el, "nom") or ""
        conn.execute(
            "INSERT INTO medicament(id, num, nom, nom_norm, num_amm, titulaire, nature, "
            "type_proc, statut_code, statut_libelle, en_vigueur, date_amm, forme, perm_id, "
            "prod_id, maj_rcp, lien_rcp) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                mid,
                _text(el, "num"),
                nom,
                normalize(nom),
                _text(el, "num-amm"),
                tit.get(_int(el, "term-tit")),
                nat.get(_int(el, "term-nat")),
                proc.get(_int(el, "term-typ-proc")),
                statut_code,
                stat.get(statut_code),
                1 if (statut_code in STATUTS_EN_VIGUEUR) else 0,
                _text(el, "date-amm"),
                fp.get(_int(el, "term-fp")),
                _text(el, "perm-id"),
                _text(el, "prod-id"),
                _text(el, "maj-rcp"),
                _text(el, "lien-rcp"),
            ),
        )

        # Composition (substances actives + fractions de base active)
        comp = el.find("composition")
        if comp is not None:
            for compo in comp.findall("compo"):
                for role, sub in (("sa", compo.find("sa")), ("fraction", compo.find("fraction"))):
                    if sub is None:
                        continue
                    sid = _int(sub, "term-sa")
                    if sid is not None and sid not in known_sub:
                        conn.execute(
                            "INSERT INTO substance(id, denomination, denomination_norm) "
                            "VALUES (?,?,?)",
                            (sid, f"[substance {sid}]", ""),
                        )
                        known_sub.add(sid)
                    conn.execute(
                        "INSERT INTO composition(medicament_id, substance_id, role, quantite, "
                        "unite) VALUES (?,?,?,?,?)",
                        (
                            mid,
                            sid,
                            role,
                            _text(sub, "quantite"),
                            unite.get(_int(sub, "term-unite")),
                        ),
                    )

        # Voies d'administration → espèces cibles, voies, temps d'attente
        especes_med: set[int] = set()
        va = el.find("voie-administration")
        if va is not None:
            for row in va.findall("voie-admin"):
                vid = _int(row, "term-va")
                eid = _int(row, "term-esp")
                if vid is not None and vid not in known_voie:
                    conn.execute(
                        "INSERT INTO voie(id, libelle) VALUES (?,?)", (vid, f"[voie {vid}]")
                    )
                    known_voie.add(vid)
                if eid is not None and eid not in known_esp:
                    conn.execute(
                        "INSERT INTO espece(id, libelle, libelle_norm) VALUES (?,?,?)",
                        (eid, f"[espèce {eid}]", ""),
                    )
                    known_esp.add(eid)
                if eid is not None:
                    especes_med.add(eid)
                if vid is not None:
                    conn.execute(
                        "INSERT INTO medicament_voie(medicament_id, voie_id, espece_id) "
                        "VALUES (?,?,?)",
                        (mid, vid, eid),
                    )
                qte = _text(row, "qte-ta")
                if qte is not None:
                    conn.execute(
                        "INSERT INTO temps_attente(medicament_id, espece_id, voie_id, denree, "
                        "valeur, unite) VALUES (?,?,?,?,?,?)",
                        (
                            mid,
                            eid,
                            vid,
                            denr.get(_int(row, "term-denr")),
                            qte,
                            unite.get(_int(row, "term-unite")),
                        ),
                    )
        for eid in especes_med:
            conn.execute(
                "INSERT OR IGNORE INTO medicament_espece(medicament_id, espece_id) VALUES (?,?)",
                (mid, eid),
            )

        # Présentations commerciales + conditions de délivrance
        mdv = el.find("modele-destine-vente")
        if mdv is not None:
            for m in mdv.findall("mod-vte"):
                conn.execute(
                    "INSERT INTO presentation(medicament_id, lib_mod, nb_unit, presentation, "
                    "condition_delivrance, lib_condp) VALUES (?,?,?,?,?,?)",
                    (
                        mid,
                        _text(m, "lib-mod"),
                        _text(m, "nb-unit"),
                        pres.get(_int(m, "term-pres")),
                        cd.get(_int(m, "term-cd")),
                        _text(m, "lib-condp"),
                    ),
                )

        # GTIN par présentation
        gt = el.find("mdv-codes-gtin")
        if gt is not None:
            for m in gt.findall("mod-vte"):
                conn.execute(
                    "INSERT INTO gtin(medicament_id, lib_mod, pack_id, code_gtin) VALUES (?,?,?,?)",
                    (mid, _text(m, "lib-mod"), _text(m, "pack-id"), _text(m, "code-gtin")),
                )

        # Codes ATCvet
        atc = el.find("atcvet-code")
        if atc is not None:
            for code_el in atc.findall("code-atcvet"):
                if code_el.text and code_el.text.strip():
                    conn.execute(
                        "INSERT INTO atcvet(medicament_id, code) VALUES (?,?)",
                        (mid, code_el.text.strip()),
                    )

        # Paragraphes de RCP structurés (texte littéral embarqué)
        pr = el.find("paragraphes-rcp")
        if pr is not None:
            for p in pr.findall("para-rcp"):
                tcode = _int(p, "term-titre")
                contenu = p.findtext("contenu") or ""
                conn.execute(
                    "INSERT INTO rcp_paragraphe(medicament_id, term_titre, titre, ordre, contenu) "
                    "VALUES (?,?,?,?,?)",
                    (mid, tcode, titre.get(tcode), tcode, contenu),
                )

        n += 1
        el.clear()
        while el.getprevious() is not None:
            del el.getparent()[0]
        if n % 500 == 0:
            conn.commit()
            log.info("… %d médicaments ingérés", n)
    conn.commit()
    return n


def _build_fts(conn: sqlite3.Connection) -> None:
    """Peuple l'index FTS5 (colonnes normalisées, insensibles aux accents)."""
    rows = conn.execute(
        "SELECT m.id, m.nom_norm, m.titulaire, m.forme, "
        "  (SELECT group_concat(s.denomination_norm, ' ') FROM composition c "
        "     JOIN substance s ON s.id = c.substance_id WHERE c.medicament_id = m.id) AS subs "
        "FROM medicament m"
    ).fetchall()
    conn.executemany(
        "INSERT INTO medicament_fts(rowid, nom, titulaire, substances, forme) VALUES (?,?,?,?,?)",
        [
            (
                r["id"],
                r["nom_norm"] or "",
                normalize(r["titulaire"]),
                r["subs"] or "",
                normalize(r["forme"]),
            )
            for r in rows
        ],
    )
    conn.commit()


def _dataset_date(produits: Path) -> str | None:
    for _, el in etree.iterparse(str(produits), events=("end",), tag="date-jeu-de-donnees"):
        return (el.text or "").strip() or None
    return None


# --------------------------------------------------------------------------------------------------
# Orchestration
# --------------------------------------------------------------------------------------------------
def ingest_files(conn: sqlite3.Connection, produits: str | Path, reference: str | Path) -> int:
    """Ingère des fichiers XML déjà extraits dans une connexion au schéma créé (sans réseau).

    Utilisé par les tests et par ``rebuild``. La création du schéma est à la charge de l'appelant.
    """
    refs = parse_reference(Path(reference))
    n = _fill(conn, Path(produits), refs)
    _build_fts(conn)
    conn.executemany(
        "INSERT INTO meta(cle, valeur) VALUES (?,?)",
        [
            ("date_extraction_donnees", _dataset_date(Path(produits))),
            ("date_reference", reference_date(Path(reference))),
            ("nb_medicaments", str(n)),
        ],
    )
    conn.commit()
    return n


def existing_snapshot(path: Path) -> dict[str, str | None]:
    """Empreinte de la base active (num → maj_rcp) pour calculer un diff après réingestion."""
    if not is_built(path):
        return {}
    conn = connect(path)
    try:
        rows = conn.execute("SELECT num, maj_rcp FROM medicament").fetchall()
        return {r["num"]: r["maj_rcp"] for r in rows if r["num"]}
    finally:
        conn.close()


def rebuild(force: bool = False) -> dict:
    """Reconstruit la base depuis data.gouv. Renvoie un résumé (avec diff si base préexistante)."""
    active = db_path()
    work = download_dir()
    before = existing_snapshot(active)

    with httpx.Client(
        headers={"User-Agent": USER_AGENT}, timeout=120.0, follow_redirects=True
    ) as client:
        meta = fetch_dataset_meta(client)
        resource = find_v2_archive(meta)
        remote_date = resource.get("last_modified")

        if not force and before:
            conn = connect(active)
            try:
                cur_res = conn.execute(
                    "SELECT valeur FROM meta WHERE cle='resource_last_modified'"
                ).fetchone()
            finally:
                conn.close()
            if cur_res and cur_res[0] == remote_date:
                return {
                    "action": "aucune",
                    "message": "La ressource distante n'est pas plus récente que la base locale.",
                    "resource_last_modified": remote_date,
                    "nb_medicaments": len(before),
                }

        archive = download_resource(client, resource["id"], work / "xml_v2.7z")

    produits, reference = extract_archive(archive, work)
    refs = parse_reference(reference)
    ds_date = _dataset_date(produits)
    ref_date = reference_date(reference)

    tmp = active.with_suffix(".sqlite3.tmp")
    for suffix in ("", "-wal", "-shm"):
        p = Path(str(tmp) + suffix)
        if p.exists():
            p.unlink()
    conn = connect(tmp)
    try:
        create_schema(conn)
        n = _fill(conn, produits, refs)
        _build_fts(conn)
        now = datetime.now(UTC).isoformat(timespec="seconds")
        conn.executemany(
            "INSERT INTO meta(cle, valeur) VALUES (?,?)",
            [
                ("date_extraction_donnees", ds_date),
                ("date_reference", ref_date),
                ("resource_id", resource["id"]),
                ("resource_titre", resource.get("title")),
                ("resource_last_modified", remote_date),
                ("date_ingestion", now),
                ("nb_medicaments", str(n)),
                ("dataset_page", DATASET_PAGE),
            ],
        )
        conn.commit()
    finally:
        # Fusionne le WAL pour un fichier autonome avant bascule.
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn.close()

    # Bascule atomique.
    for suffix in ("-wal", "-shm"):
        p = Path(str(active) + suffix)
        if p.exists():
            p.unlink()
    os.replace(tmp, active)

    after = existing_snapshot(active)
    diff = _diff(before, after)
    return {
        "action": "reconstruite",
        "date_extraction_donnees": ds_date,
        "date_reference": ref_date,
        "resource_last_modified": remote_date,
        "nb_medicaments": n,
        "diff": diff,
    }


def _diff(before: dict, after: dict) -> dict:
    b, a = set(before), set(after)
    nouvelles = sorted(a - b)
    retirees = sorted(b - a)
    rcp_modifies = sorted(
        num for num in (a & b) if before.get(num) != after.get(num)
    )
    return {
        "nouvelles_amm": len(nouvelles),
        "amm_retirees": len(retirees),
        "rcp_modifies": len(rcp_modifies),
        "exemples_nouvelles": nouvelles[:10],
        "exemples_retirees": retirees[:10],
    }
