"""Fixtures pytest : base de test construite depuis les XML miniatures (sans réseau)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from anmv_mcp.db import connect, create_schema
from anmv_mcp.ingest import ingest_files

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def db(tmp_path) -> sqlite3.Connection:
    path = tmp_path / "test.sqlite3"
    conn = connect(path)
    create_schema(conn)
    ingest_files(conn, FIXTURES / "mini-produits.xml", FIXTURES / "mini-reference.xml")
    yield conn
    conn.close()
