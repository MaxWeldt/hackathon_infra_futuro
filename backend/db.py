# DUEÑO: Lucas — conexión SQLite (SQLModel)
import logging
from collections.abc import Iterator

from sqlalchemy import inspect
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from backend import config
from backend import models  # noqa: F401  (registra las tablas en SQLModel.metadata)

log = logging.getLogger(__name__)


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


def _esquema_desactualizado() -> bool:
    insp = inspect(engine)
    for tabla in SQLModel.metadata.sorted_tables:
        if not insp.has_table(tabla.name):
            continue
        existentes = {c["name"] for c in insp.get_columns(tabla.name)}
        if set(tabla.columns.keys()) - existentes:
            return True
    return False


def init_db() -> None:
    """Crea las tablas. Si el esquema cambió (columnas nuevas), recrea la DB: solo hay datos de demo."""
    if _esquema_desactualizado():
        print("[db] esquema cambió: se recrea la DB de demo")
        reset_db()
        return
    SQLModel.metadata.create_all(engine)


def reset_db() -> None:
    """Borra todas las tablas y las vuelve a crear vacías."""
    SQLModel.metadata.drop_all(engine)
    SQLModel.metadata.create_all(engine)


def get_session() -> Iterator[Session]:
    """Dependencia de FastAPI: `session: Session = Depends(get_session)`."""
    with Session(engine) as session:
        yield session
