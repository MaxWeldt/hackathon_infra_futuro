# DUEÑO: Lucas — conexión SQLite (SQLModel)
from collections.abc import Iterator

from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from backend import config
from backend import models  # noqa: F401  (registra las tablas en SQLModel.metadata)


def crear_engine(url: str):
    if url.startswith("sqlite"):
        kwargs = {"connect_args": {"check_same_thread": False}}
        if url in ("sqlite://", "sqlite:///:memory:"):
            kwargs["poolclass"] = StaticPool  # una sola conexión: la DB en memoria se comparte
        return create_engine(url, **kwargs)
    return create_engine(url)


engine = crear_engine(config.DATABASE_URL)


def usar_engine(url: str) -> None:
    """Cambia la DB (p. ej. 'sqlite://' en memoria para tests)."""
    global engine
    engine = crear_engine(url)


def init_db() -> None:
    SQLModel.metadata.create_all(engine)


def get_session() -> Iterator[Session]:
    """Dependencia de FastAPI: `session: Session = Depends(get_session)`."""
    with Session(engine) as session:
        yield session
