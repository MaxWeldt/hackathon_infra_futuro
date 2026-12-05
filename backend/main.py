from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from backend import db
from backend.routers import api, demo, deriva, riesgo
from backend.seed import seed
from backend.webhooks import llamadas, whatsapp


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()  # crea las tablas si no existen
    seed(reset=False)  # siembra datos de demo solo si la DB está vacía
    yield


app = FastAPI(title="Vigía", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

STATIC_DIR = Path(__file__).parent / "static"
(STATIC_DIR / "audio").mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

for r in (api.router, demo.router, riesgo.router, deriva.router, whatsapp.router, llamadas.router):
    app.include_router(r)


@app.get("/health")
def health():
    return {"ok": True}
