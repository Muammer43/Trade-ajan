"""Run Alembic migrations programmatically (startup, install script, tests)."""
from __future__ import annotations

from alembic import command
from alembic.config import Config

from app.core.config import BACKEND_DIR


def alembic_config(database_url: str) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.set_main_option("sqlalchemy.url", database_url)
    return cfg


def upgrade_database(database_url: str) -> None:
    """Upgrade to head. Existing data is preserved (migrations are additive)."""
    command.upgrade(alembic_config(database_url), "head")
