from datetime import datetime
from enum import Enum

from sqlmodel import Field, SQLModel


class Estado(str, Enum):
    PLANIFICADO = "PLANIFICADO"
    EN_MAR = "EN_MAR"
    ATRASADO = "ATRASADO"
    LLAMANDO = "LLAMANDO"
    ALERTA_CALETA = "ALERTA_CALETA"
    ALERTA_SAR = "ALERTA_SAR"
    REGRESADO = "REGRESADO"


class Viaje(SQLModel, table=True):
    __tablename__ = "viaje"

    id: int | None = Field(default=None, primary_key=True)
    embarcacion_id: int = Field(foreign_key="embarcacion.id")
    pescador_id: int = Field(foreign_key="pescador.id")
    tripulantes: int
    zona_desc: str
    zona_lat: float
    zona_lon: float
    salida_ts: datetime
    eta_ts: datetime
    intervalo_checkin_min: int = 120
    estado: Estado = Estado.PLANIFICADO
    ultima_lat: float | None = None
    ultima_lon: float | None = None
    ultima_pos_ts: datetime | None = None
    ultimo_contacto_ts: datetime | None = None
    semaforo: str | None = None
    semaforo_razon: str | None = None
    # Extras para el motor de escalamiento (T-L3/T-L4)
    checkin_pedido_ts: datetime | None = None
    llamada_id: str | None = None
    deriva_json: str | None = None  # JSON serializado como texto (contrato 8.4)
    estado_desde_ts: datetime | None = None  # cuándo entró al estado actual (scheduler)
    caleta_id: int | None = Field(default=None, foreign_key="caleta.id")  # caleta de salida (None = la del pescador)
    fantasma: bool = False  # viaje de relleno para el mapa: el scheduler lo ignora (no pide check-in ni escala)
