"""Fechas: nunca mezclar naive y aware (reloj en UTC, DB en UTC, pantallas en hora de Chile)."""
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from backend import db, reloj
from backend.main import app
from backend.models import Evento, Viaje
from backend.seed import seed
from backend.servicios import scheduler, viajes

BACKEND = Path(__file__).resolve().parent.parent


def test_reloj_siempre_aware():
    assert reloj.ahora().utcoffset() is not None


def test_aware_y_a_local():
    naive = datetime(2026, 12, 5, 8, 0)
    assert reloj.aware(naive).utcoffset() == timedelta(hours=-3)  # sin zona = hora de Chile (verano)
    utc = datetime(2026, 12, 5, 11, 0, tzinfo=timezone.utc)
    assert reloj.a_local(utc).hour == 8 and reloj.a_local(utc).utcoffset() == timedelta(hours=-3)
    assert reloj.aware(None) is None and reloj.a_local(None) is None


def test_ningun_datetime_naive_en_el_codigo():
    """Prohibido datetime.now() sin zona, utcnow() y today() fuera de los tests."""
    prohibido = re.compile(r"datetime\.now\(\s*\)|utcnow\(|datetime\.today\(")
    malos = [
        f"{p.relative_to(BACKEND)}:{i}"
        for p in BACKEND.rglob("*.py")
        if "tests" not in p.parts
        for i, linea in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
        if prohibido.search(linea)
    ]
    assert malos == []


def test_eta_naive_se_normaliza_y_el_scheduler_compara_sin_error(monkeypatch):
    db.usar_engine("sqlite://")
    seed(reset=True)
    t = datetime(2026, 12, 5, 11, 0, tzinfo=timezone.utc)  # reloj en UTC (como lo dejó Benja)
    monkeypatch.setattr(reloj, "ahora", lambda: t)
    v = viajes.crear_viaje(1, 1, 2, "costa", -36.6, -73.2, eta_ts=datetime(2026, 12, 5, 9, 0))  # naive = 09:00 Chile
    with Session(db.engine) as s:
        guardado = s.get(Viaje, v.id)
        assert guardado.eta_ts == datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
    # ETA 09:00 Chile + 30 min de gracia = 12:30 UTC
    monkeypatch.setattr(reloj, "ahora", lambda: datetime(2026, 12, 5, 12, 31, tzinfo=timezone.utc))
    scheduler.tick()  # comparaciones con fechas leídas de la DB (UTC) y reloj UTC: no explota
    monkeypatch.setattr(reloj, "ahora", lambda: datetime(2026, 12, 5, 9, 32, tzinfo=reloj.zona_horaria()))
    scheduler.tick()  # mismo instante expresado en hora de Chile: tampoco
    with Session(db.engine) as s:
        assert s.get(Viaje, v.id).estado.value == "ATRASADO"


def test_todo_lo_que_sale_de_la_db_es_aware():
    db.usar_engine("sqlite://")
    seed(reset=True)
    with Session(db.engine) as s:
        for v in s.exec(select(Viaje)).all():
            for campo, valor in v.model_dump().items():
                if isinstance(valor, datetime):
                    assert valor.utcoffset() is not None, campo
        assert all(e.ts.utcoffset() is not None for e in s.exec(select(Evento)).all())


def _fechas(obj):
    if isinstance(obj, dict):
        for v in obj.values():
            yield from _fechas(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _fechas(v)
    elif isinstance(obj, str) and re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}", obj):
        yield obj


def test_la_api_siempre_entrega_fechas_con_zona():
    db.usar_engine("sqlite://")
    seed(reset=True)
    c = TestClient(app)
    respuestas = [c.get("/api/viajes").json(), c.get("/api/viajes/1").json(), c.get("/api/viajes/1/sar").json(),
                  c.get("/api/reloj").json()]
    fechas = [f for r in respuestas for f in _fechas(r)]
    assert fechas and all(re.search(r"(Z|[+-]\d{2}:\d{2})$", f) for f in fechas), [
        f for f in fechas if not re.search(r"(Z|[+-]\d{2}:\d{2})$", f)
    ]
