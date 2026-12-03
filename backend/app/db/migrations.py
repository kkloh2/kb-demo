"""Run the Alembic migrations (backend/migrations) from the app.

At start-up the app either brings the database up to date (PORTAL_AUTO_MIGRATE=true, the default)
or, in production with PORTAL_AUTO_MIGRATE=false, refuses to start until someone has run
`alembic upgrade head` as a deployment step.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Connection, Engine

BACKEND_DIR = Path(__file__).resolve().parents[2]


def alembic_config() -> Config:
    """alembic.ini, wherever the app was started from."""
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    config.attributes["embedded"] = True  # keep the app's logging
    return config


def head_revision() -> str | None:
    return ScriptDirectory.from_config(alembic_config()).get_current_head()


def current_revision(engine: Engine) -> str | None:
    with engine.connect() as connection:
        return MigrationContext.configure(connection).get_current_revision()


def upgrade_to_head(engine: Engine) -> None:
    config = alembic_config()
    with engine.connect() as connection, foreign_keys_off(connection):
        with connection.begin():
            before = broken_foreign_keys(connection)
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
            check_foreign_keys(connection, before)


@contextmanager
def foreign_keys_off(connection: Connection) -> Iterator[None]:
    """SQLite: turn foreign keys off while migrating. Batch mode rebuilds a table by copying it and
    dropping the old one, and with foreign keys on, dropping it would delete (ON DELETE CASCADE)
    every row that points at it. The pragma only works outside a transaction, hence the commit."""
    sqlite = connection.dialect.name == "sqlite"
    if sqlite:
        connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
        connection.commit()
    try:
        yield
    finally:
        if sqlite:
            connection.exec_driver_sql("PRAGMA foreign_keys=ON")
            connection.commit()


def broken_foreign_keys(connection: Connection) -> set[tuple]:
    """SQLite: every row that points at nothing, as (table, rowid, parent table). (Not the key's
    index: it changes when a migration rebuilds the table.)"""
    if connection.dialect.name != "sqlite":
        return set()
    return {tuple(r[:3]) for r in connection.exec_driver_sql("PRAGMA foreign_key_check").fetchall()}


def check_foreign_keys(connection: Connection, before: set[tuple]) -> None:
    """Before committing a migration: refuse it if it left a row pointing at nothing that wasn't
    already broken before it ran (`before`)."""
    new = broken_foreign_keys(connection) - before
    if new:
        raise RuntimeError(f"The migration left {len(new)} broken foreign key(s), e.g. {sorted(new)[0]}; rolled back.")


class DatabaseNotMigrated(RuntimeError):
    pass


def require_head(engine: Engine) -> None:
    """Fail start-up clearly when the database isn't at the latest migration."""
    current, head = current_revision(engine), head_revision()
    if current != head:
        raise DatabaseNotMigrated(
            f"The database is at migration {current or '(none)'}, but this version of Enterprise Data & Knowledge Portal needs {head}. "
            "Run `alembic upgrade head` from backend/ (back up the database first), "
            "or set PORTAL_AUTO_MIGRATE=true."
        )
