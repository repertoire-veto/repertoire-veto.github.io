"""Résolution des répertoires de données et de cache.

Par défaut sous ``~/.local/share/anmv-mcp/`` (macOS/Linux), surchargeable par la variable
d'environnement ``ANMV_MCP_DATA_DIR`` (utile pour les tests et pour un déploiement isolé).
"""

from __future__ import annotations

import os
from pathlib import Path


def data_dir() -> Path:
    """Répertoire racine des données. Créé s'il n'existe pas."""
    env = os.environ.get("ANMV_MCP_DATA_DIR")
    base = Path(env).expanduser() if env else Path.home() / ".local" / "share" / "anmv-mcp"
    base.mkdir(parents=True, exist_ok=True)
    return base


def db_path() -> Path:
    """Chemin de la base SQLite active."""
    return data_dir() / "anmv.sqlite3"


def rcp_cache_dir() -> Path:
    """Répertoire de cache des PDF de RCP téléchargés à la demande."""
    d = data_dir() / "rcp_cache"
    d.mkdir(parents=True, exist_ok=True)
    return d


def download_dir() -> Path:
    """Répertoire de travail pour les téléchargements d'ingestion."""
    d = data_dir() / "downloads"
    d.mkdir(parents=True, exist_ok=True)
    return d
