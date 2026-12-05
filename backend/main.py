import asyncio
import contextlib
import sys
from contextlib import asynccontextmanager
from pathlib import Path

# Logs en UTF-8 también cuando la salida va a un archivo o pipe (en Windows sería cp1252: "embarcaci�n")
for _stream in (sys.stdout, sys.stderr):
    with contextlib.suppress(AttributeError, ValueError):
        _stream.reconfigure(encoding="utf-8", errors="replace")

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from backend import config, db
from backend.routers import api, demo, deriva, riesgo
from backend.seed import seed
from backend.servicios import scheduler
from backend.webhooks import llamadas, whatsapp


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()  # crea las tablas si no existen
    seed(reset=False)  # siembra datos de demo solo si la DB está vacía
    tarea = asyncio.create_task(scheduler.loop()) if config.SCHEDULER_ACTIVO else None
    print(f"[{config.NOMBRE_PRODUCTO}] backend listo (DEMO_SPEED={config.DEMO_SPEED}, scheduler={config.SCHEDULER_ACTIVO})")
    yield
    if tarea:
        tarea.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await tarea


class JSONUTF8(JSONResponse):
    media_type = "application/json; charset=utf-8"  # tildes y "ü" sin escapar, con charset explícito


app = FastAPI(
    title=config.NOMBRE_PRODUCTO,
    description=f"{config.NOMBRE_PRODUCTO}: seguridad para pescadores artesanales por WhatsApp y voz.",
    lifespan=lifespan,
    default_response_class=JSONUTF8,
)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

STATIC_DIR = Path(__file__).parent / "static"
(STATIC_DIR / "audio").mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

for r in (api.router, demo.router, riesgo.router, deriva.router, whatsapp.router, llamadas.router):
    app.include_router(r)


@app.get("/health")
def health():
    return {"ok": True}
