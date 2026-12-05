from datetime import datetime
from typing import Any

from sqlalchemy import Column, JSON
from sqlmodel import Field, SQLModel

from backend import reloj


class Evento(SQLModel, table=True):
    __tablename__ = "evento"

    id: int | None = Field(default=None, primary_key=True)
    viaje_id: int = Field(foreign_key="viaje.id")
    ts: datetime = Field(default_factory=lambda: reloj.ahora())
    tipo: str
    detalle_json: dict[str, Any] = Field(
        default_factory=dict,
        sa_column=Column(JSON, nullable=False, default=dict),
    )
