# Vigía — Hack Infra Futuro 2026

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

## Ramas
Todo va a `dev` (ramas `feat/…`, `fix/…`, `docs/…`); `main` solo la versión final.
