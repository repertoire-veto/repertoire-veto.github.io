"""Tests des requêtes servant les outils cœur + garde-fous de sécurité clinique."""

from __future__ import annotations

from datetime import date

from anmv_mcp import db as dbm
from anmv_mcp.models import STATUTS_EN_VIGUEUR, envelope, freshness_warning
from anmv_mcp.norm import normalize_substance, species_variants
from anmv_mcp.rcp import rubrique_from_db


# ---- Recherche par substance / espèce (test d'acceptation « méloxicam chat ») -------------------
def test_meloxicam_chat_ne_retient_que_les_autorises(db):
    ids = dbm.search_ids(db, substance="méloxicam", espece="chat")
    noms = sorted(
        db.execute("SELECT nom FROM medicament WHERE id=?", (i,)).fetchone()["nom"] for i in ids
    )
    # MELOTEST chat oui ; MELOTEST chien non ; VIEUXCAM chat mais suspendu → exclu par défaut.
    assert noms == ["MELOTEST 0,5 MG/ML SUSPENSION BUVABLE POUR CHATS"]


def test_meloxicam_sans_espece_liste_les_deux_en_vigueur(db):
    ids = dbm.search_ids(db, substance="meloxicam")  # sans accent
    assert set(ids) == {1000001, 1000002}  # 1000004 suspendu exclu


def test_inclure_non_en_vigueur(db):
    ids = dbm.search_ids(db, substance="méloxicam", espece="chat", inclure_non_en_vigueur=True)
    assert set(ids) == {1000001, 1000004}


def test_recherche_par_nom_fts_insensible_accents(db):
    ids = dbm.search_ids(db, nom="melotest")
    assert set(ids) == {1000001, 1000002}


def test_synonymes_espece_chien(db):
    # « canin » doit ramener les chiens
    ids = dbm.espece_med_ids(db, "canin")
    assert 1000002 in ids and 1000003 in ids


def test_normalisation_substance_retire_sel():
    assert normalize_substance("Amoxicilline trihydratée") == "amoxicilline"
    assert normalize_substance("chlorhydrate de méloxicam") == "meloxicam"


def test_species_variants_couvre_chatte():
    v = species_variants("chat")
    assert "chatte" in v and "felin" in v


# ---- Résolution d'un médicament ------------------------------------------------------------------
def test_medicament_row_par_num_et_nom(db):
    assert dbm.medicament_row(db, "1000001")["nom"].startswith("MELOTEST")
    nom = "AMOXITEST 500 MG COMPRIMES POUR CHIENS ET BOVINS"
    assert dbm.medicament_row(db, nom)["id"] == 1000003
    assert dbm.medicament_row(db, "FR/V/1000001 0/2015")["id"] == 1000001
    assert dbm.medicament_row(db, "inexistant") is None


# ---- RCP : extraction littérale, vide, absente ---------------------------------------------------
def test_rcp_posologie_litterale(db):
    r = rubrique_from_db(db, 1000001, "posologie")
    assert r["etat"] == "trouvee"
    assert "0,1 mg/kg" in r["rubriques"][0]["contenu"]


def test_rcp_rubrique_vide_signale_pour_repli(db):
    # produit 1000002 a la rubrique posologie présente mais vide
    r = rubrique_from_db(db, 1000002, "posologie")
    assert r["etat"] == "vide"


def test_rcp_rubrique_absente_ne_renvoie_pas_voisine(db):
    r = rubrique_from_db(db, 1000001, "interactions")  # non présente dans la fixture
    assert r["etat"] == "absente"
    assert "rubriques" not in r


# ---- Garde-fous transverses ----------------------------------------------------------------------
def test_envelope_contient_source_et_licence(db):
    env = envelope({"x": 1}, dbm.date_extraction(db), url_rcp="http://exemple/rcp")
    assert env["source"]["source"].startswith("ANMV-Anses")
    assert "Creative Commons" in env["source"]["licence"]
    assert env["source"]["url_rcp"] == "http://exemple/rcp"


def test_avertissement_fraicheur_au_dela_30j(db):
    d = dbm.date_extraction(db)
    warn = freshness_warning(d, today=date(2026, 8, 29))  # ~86 j après 2026-06-04
    assert warn is not None
    assert warn["age_jours"] > 30


def test_pas_avertissement_si_recent(db):
    d = dbm.date_extraction(db)
    assert freshness_warning(d, today=date(2026, 6, 10)) is None


def test_statuts_en_vigueur_constante():
    assert STATUTS_EN_VIGUEUR == {1, 3, 4, 21}


# ---- Classification ATCvet → familles thérapeutiques ---------------------------------------------
def test_classify_familles():
    from anmv_mcp.classes import classify, families_for_menu

    assert "antibiotiques" in classify(["QJ01AA06"])  # doxycycline systémique
    assert "ains" in classify(["QM01AC06"])  # méloxicam
    assert "apar_externes" in classify(["QP53AX15"])  # ectoparasiticide
    assert "vaccins" in classify(["QI06AA"])
    assert classify(["ZZ99"]) == []  # code hors familles connues
    assert classify(None) == []
    assert [k for k, _ in families_for_menu()][0] == "antibiotiques"
