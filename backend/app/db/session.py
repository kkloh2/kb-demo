from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from fastapi import Depends
from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.db.base import Base


@lru_cache
def get_engine() -> Engine:
    url = get_settings().database_url
    connect_args: dict = {}
    if url.startswith("sqlite"):
        connect_args["check_same_thread"] = False  # FastAPI runs sync endpoints in a threadpool
        if url.startswith("sqlite:///"):
            Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(url, connect_args=connect_args)

    if url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _enable_foreign_keys(dbapi_connection, _record) -> None:  # SQLite has them off by default
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


@lru_cache
def _session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False)


def new_session() -> Session:
    return _session_factory()()


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request."""
    db = new_session()
    try:
        yield db
    finally:
        db.close()


Db = Annotated[Session, Depends(get_db)]


def register_models() -> None:
    """Import every feature's models so Base.metadata knows their tables."""
    import app.approvals.models  # noqa: F401
    import app.audit.models  # noqa: F401
    import app.auth.models  # noqa: F401
    import app.data_products.models  # noqa: F401
    import app.doc_checker.models  # noqa: F401
    import app.knowledge_bases.models  # noqa: F401
    import app.marketplace.models  # noqa: F401
    import app.spaces.models  # noqa: F401
    import app.users.models  # noqa: F401
    import app.workflows.models  # noqa: F401


def _reference_data(db: Session) -> None:
    """Data every database needs, kept in sync with the code at every start-up."""
    from app.users.seed import seed_admins, sync_catalog

    sync_catalog(db)
    seed_admins(db)


def init_db() -> None:
    """Bring the schema up to date (Alembic migrations, backend/migrations) and sync reference data."""
    from app.db.migrations import require_head, upgrade_to_head

    register_models()
    if get_settings().auto_migrate:
        upgrade_to_head(get_engine())
    else:
        require_head(get_engine())
    with new_session() as db:
        _reference_data(db)
        db.commit()


def reset_database() -> None:
    """Drop everything, rebuild it through the migrations, and re-seed. Used by tests and
    `python -m app.db.reset`. Never in production."""
    from app.db.migrations import upgrade_to_head

    register_models()
    engine = get_engine()
    Base.metadata.drop_all(engine)
    with engine.begin() as connection:
        connection.execute(text("DROP TABLE IF EXISTS alembic_version"))
    upgrade_to_head(engine)
    with new_session() as db:
        _reference_data(db)
        db.commit()
