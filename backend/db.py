# DUEÑO: Lucas — conexión SQLite (SQLModel)
import logging
import sqlite3
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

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
    """Crea las tablas. Si el esquema cambió (columnas nuevas):
    - demo: recrea la DB (solo hay datos de demo);
    - piloto: NUNCA borra datos reales: agrega las columnas que falten (ALTER TABLE). Si no se puede,
      respalda la base en backups/ y recién entonces la recrea."""
    if _esquema_desactualizado():
        if config.MODO_PILOTO:
            try:
                _agregar_columnas_faltantes()
                print("[db] piloto: esquema actualizado agregando columnas (sin borrar datos)")
            except Exception:  # noqa: BLE001
                copia = respaldar(motivo="esquema")
                log.exception("no pude migrar la base del piloto; respaldada en %s y recreada", copia)
                reset_db()
            SQLModel.metadata.create_all(engine)
            return
        print("[db] esquema cambió: se recrea la DB de demo")
        reset_db()
        return
    SQLModel.metadata.create_all(engine)


def _agregar_columnas_faltantes() -> None:
    insp = inspect(engine)
    with engine.begin() as con:
        for tabla in SQLModel.metadata.sorted_tables:
            if not insp.has_table(tabla.name):
                continue
            existentes = {c["name"] for c in insp.get_columns(tabla.name)}
            for col in tabla.columns:
                if col.name not in existentes:
                    tipo = col.type.compile(dialect=engine.dialect)
                    con.exec_driver_sql(f'ALTER TABLE "{tabla.name}" ADD COLUMN "{col.name}" {tipo}')


def archivo_sqlite() -> Path | None:
    """Ruta del archivo SQLite de la base actual (None si es en memoria u otro motor)."""
    url = engine.url
    if url.get_backend_name() != "sqlite" or not url.database or url.database == ":memory:":
        return None
    return Path(url.database).resolve()


def respaldar(destino: Path | None = None, motivo: str = "") -> Path:
    """Copia consistente de la base (API de backup de SQLite: sirve con el servidor andando) a
    backups/piriguin_<modo>_<AAAAMMDD-HHMMSS>[_<motivo>].db. Devuelve la ruta de la copia."""
    origen = archivo_sqlite()
    if origen is None or not origen.is_file():
        raise FileNotFoundError(f"No hay archivo SQLite que respaldar ({engine.url})")
    carpeta = Path(destino or config.BACKUPS_DIR)
    carpeta.mkdir(parents=True, exist_ok=True)
    marca = datetime.now(ZoneInfo(config.ZONA_HORARIA)).strftime("%Y%m%d-%H%M%S")
    copia = carpeta / f"piriguin_{config.MODO}_{marca}{'_' + motivo if motivo else ''}.db"
    with sqlite3.connect(origen) as src, sqlite3.connect(copia) as dst:
        src.backup(dst)
    return copia


def reset_db() -> None:
    """Borra todas las tablas y las vuelve a crear vacías."""
    SQLModel.metadata.drop_all(engine)
    SQLModel.metadata.create_all(engine)


def get_session() -> Iterator[Session]:
    """Dependencia de FastAPI: `session: Session = Depends(get_session)`."""
    with Session(engine) as session:
        yield session
