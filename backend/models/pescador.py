from sqlalchemy import Column, JSON
from sqlmodel import Field, SQLModel


class Pescador(SQLModel, table=True):
    __tablename__ = "pescador"

    id: int | None = Field(default=None, primary_key=True)
    nombre: str
    telefono_e164: str
    caleta_id: int = Field(foreign_key="caleta.id")
    telegram_chat_id: int | None = Field(default=None, index=True)  # canal Telegram: chat vinculado con /start
    contactos_emergencia: list[dict[str, str]] = Field(
        default_factory=list,
        sa_column=Column(JSON, nullable=False, default=list),
    )
