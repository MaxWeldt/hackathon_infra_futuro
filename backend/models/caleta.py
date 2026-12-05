from sqlmodel import Field, SQLModel


class Caleta(SQLModel, table=True):
    __tablename__ = "caleta"

    id: int | None = Field(default=None, primary_key=True)
    nombre: str
    lat: float
    lon: float
    capitania: str | None = None
