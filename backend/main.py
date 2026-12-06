import asyncio
import contextlib
import sys
from contextlib import asynccontextmanager
from pathlib import Path

# Logs en UTF-8 también cuando la salida va a un archivo o pipe (en Windows sería cp1252: "embarcaci�n")
for _stream in (sys.stdout, sys.stderr):
    with contextlib.suppress(AttributeError, ValueError):
        _stream.reconfigure(encoding="utf-8", errors="replace")

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backend import config, db, reloj
from backend.routers import api, audio, demo, deriva, piloto, riesgo
from backend.seed import seed
from backend.servicios import agentes, scheduler
from backend.webhooks import llamadas, telegram, whatsapp


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()  # crea las tablas si no existen
    seed(reset=False)  # siembra solo si la DB está vacía (piloto: solo caletas)
    if config.MODO_PILOTO:
        reloj.reset()  # reloj real: ahora mismo, DEMO_SPEED=1
    tarea = asyncio.create_task(scheduler.loop()) if config.SCHEDULER_ACTIVO else None
    if config.ELEVENLABS_API_KEY:  # en segundo plano: no demora el arranque si ElevenLabs tarda
        app.state.revision_agentes = asyncio.create_task(asyncio.to_thread(agentes.revisar_al_iniciar))
    if not (config.DASHBOARD_DIST / "index.html").is_file():
        print(f"[{config.NOMBRE_PRODUCTO}] dashboard sin compilar ({config.DASHBOARD_DIST} no existe): "
              f"solo API. Ver README → 'Dashboard compilado'")
    print(f"[{config.NOMBRE_PRODUCTO}] backend listo · MODO {config.MODO.upper()} · DEMO_SPEED={config.DEMO_SPEED:g}"
          f" · scheduler={config.SCHEDULER_ACTIVO} · base={db.engine.url}")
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

for r in (api.router, audio.router, demo.router, piloto.router, riesgo.router, deriva.router, whatsapp.router, telegram.router, llamadas.router):
    app.include_router(r)


@app.get("/health")
def health():
    return {"ok": True}


# ------------------------------------------------------------------ dashboard compilado (SPA de Rafa)
# Va AL FINAL: las rutas de la API, webhooks, /static, /docs y /health se registran antes y tienen prioridad.
RUTAS_BACKEND = ("api", "webhooks", "static", "docs", "redoc", "openapi.json", "health")

_ASSETS: dict[str, StaticFiles] = {}


async def _assets_dashboard(scope, receive, send):
    """/assets desde dashboard/dist/assets, resuelto en cada pedido (un build hecho con el backend andando
    se sirve sin reiniciar). Sin build → 404."""
    carpeta = config.DASHBOARD_DIST / "assets"
    if not carpeta.is_dir():
        await JSONResponse({"detail": "Not Found"}, status_code=404)(scope, receive, send)
        return
    estaticos = _ASSETS.get(str(carpeta)) or _ASSETS.setdefault(str(carpeta), StaticFiles(directory=carpeta))
    await estaticos(scope, receive, send)


app.mount("/assets", _assets_dashboard, name="dashboard-assets")


@app.get("/", include_in_schema=False)
@app.get("/{ruta:path}", include_in_schema=False)
def dashboard(ruta: str = ""):
    """index.html en "/", "/sar/{id}" y cualquier ruta del SPA; los archivos reales de dist (favicon...)
    tal cual. Nunca tapa la API: una ruta desconocida bajo /api, /webhooks... sigue siendo 404 JSON."""
    if ruta.split("/", 1)[0] in RUTAS_BACKEND:
        raise HTTPException(404, "Not Found")
    dist = config.DASHBOARD_DIST.resolve()
    if not (dist / "index.html").is_file():
        raise HTTPException(404, "Dashboard no compilado: ver README (npm run build en dashboard/)")
    archivo = (dist / ruta).resolve()
    if ruta and archivo.is_file() and archivo.is_relative_to(dist):  # assets (si se compiló con el server andando), favicon
        return FileResponse(archivo)
    return FileResponse(dist / "index.html", headers={"Cache-Control": "no-cache"})  # un build nuevo se ve al recargar
