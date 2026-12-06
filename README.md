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

Las notas de voz de WhatsApp y Telegram se transcriben SIEMPRE con Groq Whisper (`backend/servicios/transcripcion.py`,
demo y piloto). Sin `GROQ_API_KEY` o si Groq falla, el bot responde "No le entendí el audio, ¿me lo puede escribir?".
El mock `stt_tts.transcribir` solo se usa en los tests.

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

## Dashboard compilado (lo sirve el backend)

Si existe `dashboard/dist`, el backend sirve el dashboard en `/`, `/sar/{viaje_id}` y cualquier ruta del SPA,
con la API en el mismo origen (un solo ngrok para todo). Sin `dist`, el backend arranca igual (solo API).
El preflight (`GET /api/demo/preflight`) muestra "Dashboard compilado" con la fecha del build.

La URL de la API tiene que quedar **vacía** al compilar (rutas relativas: `/api/...`). En Windows, `set X=` (cmd) y
`$env:X=""` (PowerShell) **borran** la variable en vez de dejarla vacía, y el build vuelve a `http://localhost:8000`;
por eso se usa el archivo `dashboard/.env.production.local` (git lo ignora). Se definen las dos variables,
`VITE_API_URL` (la que lee hoy `dashboard/src/api.ts`) y `VITE_API_BASE`.

**PowerShell**

```powershell
cd dashboard
Set-Content -Encoding ascii .env.production.local "VITE_API_URL=`nVITE_API_BASE=`nVITE_USE_MOCK=false"
npm ci
npm run build
cd ..
```

**cmd**

```bat
cd dashboard
(echo VITE_API_URL=& echo VITE_API_BASE=& echo VITE_USE_MOCK=false) > .env.production.local
npm ci
npm run build
cd ..
```

Después: `uvicorn backend.main:app --port 8000` y abrir `http://localhost:8000/` (o `https://<ngrok>/sar/1`).
Si se recompila con el backend andando, basta recargar la página (`index.html` va sin caché).

## Canal Telegram (alternativa a WhatsApp)

Con `CANAL=telegram`, los mensajes al pescador (respuestas, pedidos de check-in, recordatorios, bienvenida,
instrucciones de emergencia) van por un bot de Telegram. Las llamadas no cambian. `CANAL=whatsapp` es el default.

1. En Telegram, abrir **@BotFather** → `/newbot` → nombre visible (ej. `Pirigüín`) → usuario terminado en `bot`
   (ej. `piriguin_caleta_bot`). Copiar el token que entrega.
2. En el `.env`: `CANAL=telegram` y `TELEGRAM_BOT_TOKEN=<token>` (`TELEGRAM_WEBHOOK_SECRET` es opcional).
3. Reiniciar uvicorn y, con ngrok corriendo y `PUBLIC_BASE_URL` actualizado: `python scripts/telegram_set_webhook.py`
   (repetirlo si cambia la URL de ngrok). `--info` muestra el estado, `--borrar` lo quita.
4. El pescador abre el bot, toca **/start** y luego **«📱 Compartir mi número»**: queda vinculado a su ficha
   (el reset de la demo conserva el vínculo). Desde ahí escribe, manda notas de voz o su ubicación como en WhatsApp.
5. `GET /api/demo/preflight` → "Canal Telegram" muestra el bot, el webhook y los pescadores vinculados.

## Piloto real en Tongoy (`MODO_PILOTO=true`)

Reloj real, pescadores reales inscritos por Telegram, contactos de emergencia reemplazados por los
celulares del equipo (`PILOTO_CONTACTOS`) y base propia (`piriguin_piloto.db`, la demo no se toca).
Pasos exactos (encender, verificar, exportar, respaldar y volver a demo): **[docs/piloto.md](docs/piloto.md)**.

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
