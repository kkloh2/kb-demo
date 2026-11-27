"""The Alembic migrations (backend/migrations) and the models must describe the same schema."""

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, event, inspect

from app.db.base import Base
from app.db.migrations import (
    DatabaseNotMigrated,
    alembic_config,
    current_revision,
    head_revision,
    require_head,
    upgrade_to_head,
)
from app.db.session import register_models


@pytest.fixture
def engine(tmp_path):
    """A separate, empty SQLite database (foreign keys on, like the app's)."""
    e = create_engine(f"sqlite:///{tmp_path / 'migrations.db'}")
    event.listen(e, "connect", lambda conn, _: conn.execute("PRAGMA foreign_keys=ON"))
    yield e
    e.dispose()


def _downgrade(engine, target: str) -> None:
    config = alembic_config()
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.downgrade(config, target)


def test_migrations_build_exactly_the_models_schema(engine):
    upgrade_to_head(engine)
    register_models()
    with engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"compare_type": True})
        differences = compare_metadata(context, Base.metadata)
    assert differences == [], (
        "The models and the migrations disagree. Add a migration: "
        "`alembic revision --autogenerate -m '...' --rev-id NNNN`, then review it."
    )
    assert current_revision(engine) == head_revision()


def test_migrations_go_down_and_up_again(engine):
    upgrade_to_head(engine)
    _downgrade(engine, "base")
    assert set(inspect(engine).get_table_names()) == {"alembic_version"}
    upgrade_to_head(engine)
    assert current_revision(engine) == head_revision()


def test_start_up_refuses_a_database_that_is_not_up_to_date(engine):
    with pytest.raises(DatabaseNotMigrated, match="alembic upgrade head"):
        require_head(engine)  # empty: no migration applied
    upgrade_to_head(engine)
    require_head(engine)  # up to date: fine


def test_0002_gives_existing_knowledge_bases_default_paths(tmp_path):
    """A knowledge base made before 0002 gets <first root>/<its id> for staging and storage."""
    import uuid

    from sqlalchemy import text

    from app.knowledge_bases import storage

    e = create_engine(f"sqlite:///{tmp_path / 'backfill.db'}")  # foreign keys off: a bare row is enough here
    config = alembic_config()
    with e.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "0001")
    kb_id = uuid.uuid4()
    with e.begin() as c:
        c.execute(text(
            "INSERT INTO knowledge_base (id, node_id, description, library_url, site_name, library_name, drive_id, "
            "root_item_id, sync_schedule, sync_time, sync_days, max_file_mb, sync_status, created_at, updated_at) "
            "VALUES (:id, 1, '', 'https://x', '', 'Library', 'd', 'root', 'MANUAL', '02:00', '0', 100, 'READY', "
            "'2026-01-01', '2026-01-01')"), {"id": kb_id.hex})
    upgrade_to_head(e)
    with e.connect() as c:
        row = c.execute(text("SELECT staging_path, storage_base FROM knowledge_base")).one()
    assert row == (f"{storage.staging_roots()[0]}/{kb_id}", f"{storage.storage_roots()[0]}/{kb_id}")
    e.dispose()
