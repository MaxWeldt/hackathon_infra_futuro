from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from backend.routers import api, demo, deriva, riesgo
from backend.webhooks import llamadas, whatsapp

app = FastAPI(title="Vigía")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

STATIC_DIR = Path(__file__).parent / "static"
(STATIC_DIR / "audio").mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

for r in (api.router, demo.router, riesgo.router, deriva.router, whatsapp.router, llamadas.router):
    app.include_router(r)


@app.get("/health")
def health():
    return {"ok": True}
