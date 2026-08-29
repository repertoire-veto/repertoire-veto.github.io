"""Tests d'ingestion sur la fixture XML."""

from __future__ import annotations

from anmv_mcp import db as dbm
from anmv_mcp.models import parse_dataset_date


def test_nombre_medicaments(db):
    n = db.execute("SELECT count(*) AS n FROM medicament").fetchone()["n"]
    assert n == 4


def test_statut_en_vigueur_calcule(db):
    # statut 4 = en vigueur, statut 11 (suspendue) = non en vigueur
    q = "SELECT en_vigueur, statut_libelle FROM medicament WHERE num=?"
    row = db.execute(q, ("1000001",)).fetchone()
    assert row["en_vigueur"] == 1
    assert row["statut_libelle"] == "AMM illimitée"
    row = db.execute(q, ("1000004",)).fetchone()
    assert row["en_vigueur"] == 0
    assert row["statut_libelle"] == "AMM Suspendue"


def test_composition_resolue(db):
    subs = dbm.substances_of(db, 1000001)
    assert len(subs) == 1
    assert subs[0]["denomination"] == "Méloxicam"
    assert subs[0]["quantite"] == "0,5"
    assert subs[0]["unite"] == "mg"


def test_especes_et_voies(db):
    assert dbm.especes_of(db, 1000001) == ["Chat"]
    assert dbm.especes_of(db, 1000003) == ["Bovins", "Chien"]
    assert "Voie orale" in dbm.voies_of(db, 1000003)


def test_gtin_et_atcvet(db):
    g = db.execute("SELECT code_gtin FROM gtin WHERE medicament_id=1000001").fetchone()
    assert g["code_gtin"] == "03401599999991"
    a = db.execute("SELECT code FROM atcvet WHERE medicament_id=1000001").fetchone()
    assert a["code"] == "QM01AC06"


def test_temps_attente(db):
    row = db.execute(
        "SELECT denree, valeur, unite FROM temps_attente WHERE medicament_id=1000003"
    ).fetchone()
    assert row["denree"] == "muscle"
    assert row["valeur"] == "28"
    assert row["unite"] == "mg"


def test_rcp_paragraphe_litteral(db):
    row = db.execute(
        "SELECT contenu FROM rcp_paragraphe WHERE medicament_id=1000001 AND term_titre=16"
    ).fetchone()
    assert "0,1 mg/kg" in row["contenu"]  # extraction littérale, non reformulée


def test_meta_date(db):
    d = dbm.date_extraction(db)
    assert parse_dataset_date(d).isoformat() == "2026-06-04"


def test_reference_bundlee_est_fraiche(db):
    # La référence de la fixture porte la même date que les produits (2026-06-04).
    assert dbm.get_meta(db, "date_reference").startswith("2026-06-04")
