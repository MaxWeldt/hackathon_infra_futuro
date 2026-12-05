from pathlib import Path
from typing import Generator

from sqlalchemy import event
from sqlmodel import Session, SQLModel, create_engine

from backend.models.caleta import Caleta  
from backend.models.embarcacion import Embarcacion  
from backend.models.evento import Evento 
from backend.models.pescador import Pescador  
from backend.models.viaje import Viaje 


DB_PATH = Path(__file__).resolve().parent / "vigia.db"
engine = create_engine(
    f"sqlite:///{DB_PATH.as_posix()}",
    connect_args={"check_same_thread": False},
)


@event.listens_for(engine, "connect")
def activar_claves_foraneas(dbapi_connection, _connection_record) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def crear_tablas() -> None:
    SQLModel.metadata.create_all(engine)


def obtener_sesion() -> Generator[Session, None, None]:
    with Session(engine) as session:
        yield session