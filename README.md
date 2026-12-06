# Pirigüín — Hack Infra Futuro 2026

Documentos: [docs/context.md](docs/context.md) (qué y contratos) · [docs/PLAN.md](docs/PLAN.md) (quién y cuándo).

## Setup

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # completar credenciales (nunca subir .env)
uvicorn backend.main:app --reload --port 8000
curl localhost:8000/health   # {"ok":true}
```

Para WhatsApp: `ngrok http 8000`, poner `PUBLIC_BASE_URL` en `.env` y configurar el webhook
del sandbox de Twilio en `https://<ngrok>/webhooks/whatsapp`.

## Transcripción de audio

Configura `GROQ_API_KEY` en `.env` y envía el archivo como multipart en el campo `audio`:

```bash
curl -F "audio=@/ruta/a/tu/audio.mp3" http://localhost:8000/transcribir
```

Reemplaza `/ruta/a/tu/audio.mp3` por la ruta del archivo local. La respuesta contiene el texto
transcrito en español: `{"texto":"..."}`.

## Ramas
Todo va a `dev` (ramas `feat/…`, `fix/…`, `docs/…`); `main` solo la versión final.

## Setup en Windows (PowerShell)

```powershell
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
uvicorn backend.main:app --reload --port 8000
```

Tests: `pytest backend/tests`

## Flujo de ramas (detalle)

- Partir siempre de `dev`: `git checkout dev && git pull origin dev && git checkout -b feat/<tarea>`.
- Prefijos: `feat/…` (funcionalidades), `fix/…` (arreglos), `docs/…` (documentos). Todas se integran a `dev`:
  `git checkout dev && git pull origin dev && git merge feat/<tarea> && git push origin dev`.
- **Nunca** commit/push directo a `main`. `main` = release final: el merge `dev → main` lo hace Lucas a las 12:30.
- Sin force push. `.env` jamás al repo.

## Mocks

Todos los servicios de `backend/servicios/` tienen la firma final (docs/PLAN.md §3) con un mock que devuelve datos válidos
según los contratos (docs/context.md §8). Cada archivo dice su dueño arriba: reemplazar el mock **sin cambiar la firma**.

Plan completo: [docs/PLAN.md](docs/PLAN.md)
