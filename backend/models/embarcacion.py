from sqlmodel import Field, SQLModel


class Embarcacion(SQLModel, table=True):
    __tablename__ = "embarcacion"

    id: int | None = Field(default=None, primary_key=True)
    nombre: str
    matricula: str
    eslora_m: float
    color: str
    armador_id: int = Field(foreign_key="pescador.id")
