# Pirigüín

**Seguridad para pescadores artesanales, por chat y voz. El silencio es la señal.**

Pirigüín acompaña cada salida al mar desde el celular que el pescador ya usa (Telegram o WhatsApp). Registra el zarpe
con un mensaje o una nota de voz, le dice cómo está el mar y le pide check-ins. Si deja de responder, escala solo:
lo llama, alerta a su familia y a los botes cercanos, calcula la zona de búsqueda y arma el Paquete SAR.

Hecho en **Hack Infra Futuro 2026**, track **Industrias Olvidadas**.

## El problema

- **Los que mueren embarcados son pescadores artesanales.** De los 9 trabajadores embarcados fallecidos en 2024, todos
  pertenecían a la pesca artesanal. — [Directemar, análisis de accidentes 2024](https://www.directemar.cl/directemar/site/docs/20180607/20180607151404/6_analisis_2024.doc)
- **275 emergencias marítimas** registró en 2025 el MRCC Chile (Búsqueda y Salvamento Marítimo de la Armada).
  — [Directemar, Boletín de Emergencias Marítimas 2026](https://www.directemar.cl/directemar/site/docs/20250626/20250626115101/beem2026_alta.pdf)
- **Una costa enorme para cuidar:** 6.435 km de costa y 467 caletas artesanales reconocidas.
  — [The Clinic](https://www.theclinic.cl/2024/05/18/por-que-es-tan-caro-comer-pescado-en-un-pais-con-una-costa-de-6-435-km-la-larga-cadena-que-encarece-el-precio-de-los-productos-del-mar-en-chile/),
  [Ministerio de Economía, 2026](https://www.economia.gob.cl/wp-content/uploads/2026/03/09-03-26-pesca-artesanal-en-chile-1.pdf)

## Cómo funciona

1. **Zarpe → semáforo.** El pescador escribe o graba: *"salgo de Tongoy 8 millas al oeste, vamos 3, vuelvo a las 2"*.
   Pirigüín transcribe el audio, interpreta el zarpe y responde con un semáforo 🟢🟡🔴 según el oleaje y las ráfagas
   pronosticadas en su zona.
2. **Check-ins.** Cada cierto tiempo le pregunta si están bien. Cualquier respuesta o ubicación cuenta como contacto.
3. **Silencio → llamada de voz.** Si no responde (o pasa su hora de vuelta), recibe un recordatorio y luego una llamada
   de un agente de voz.
4. **Alerta.** Si no contesta o declara una emergencia: aviso a su familia y al sindicato, y mensaje a los botes con
   viaje activo cerca de su última posición.
5. **Zona de búsqueda por deriva.** Simulación Monte Carlo con el viento y la corriente reales desde la última
   posición conocida: dónde estaría el bote a 1, 3 y 6 horas.
6. **Paquete SAR.** Al escalar: ficha de la embarcación, tripulantes, última posición, zona probable y un guion listo
   para llamar a la Armada (137).
7. **Resolución.** Si el pescador confirma (un "ok", su ubicación o por la llamada), la alerta se cierra, el viaje vuelve
   a estar en el mar y se avisa a todos los que se alertó.

Estados del viaje: `EN_MAR → ATRASADO → LLAMANDO → ALERTA_CALETA → ALERTA_SAR`, y `REGRESADO` al volver. Las decisiones
críticas son reglas deterministas; el LLM (opcional) solo ayuda a interpretar el texto.

## Piloto real

**Caleta Tongoy, 6 de diciembre de 2026, 06:49.** Un pescador registró su zarpe con Pirigüín por Telegram desde su bote,
en el primer piloto real (`MODO_PILOTO=true`). Cómo operarlo: [docs/piloto.md](docs/piloto.md).

## Arquitectura

```
  Pescador (Telegram / WhatsApp)            Familia · sindicato · botes cercanos
        │ texto, audio, ubicación                    ▲ mensajes y llamadas
        ▼                                            │
┌──────────────────── Backend · Python 3.11 · FastAPI ────────────────────┐
│ webhooks → transcripción (Groq Whisper) → parser (reglas + LLM opcional) │
│ viajes: máquina de estados · scheduler (tick cada 2 s, reloj simulable) │
│ riesgo y deriva: Open-Meteo + Monte Carlo (NumPy / SciPy)                │
│ envíos: Telegram Bot API · Twilio WhatsApp · ElevenLabs Agents (voz)     │
│ SQLite (SQLModel) · API REST · preflight                                 │
└──────────────────────────────────────────────────────────────────────────┘
        ▲ polling cada 2 s
  Dashboard · React + Vite + Leaflet: mapa, zona de búsqueda, Paquete SAR
```

| Herramienta | Para qué | Dónde |
|---|---|---|
| **ElevenLabs** (Agents) | Llamadas de voz salientes al pescador y a la familia | `backend/servicios/notificaciones.py`, `agentes.py` |
| **Groq** (Whisper) | Transcripción de notas de voz | `backend/servicios/transcripcion.py` |
| **Twilio** | WhatsApp (sandbox) y número de las llamadas | `backend/servicios/notificaciones.py` |
| **Telegram Bot API** | Canal del piloto real | `backend/servicios/telegram.py` |
| **Open-Meteo** | Oleaje, viento y corrientes (semáforo y deriva) | `backend/servicios/riesgo.py`, `deriva.py` |
| **Velum Labs** (opcional) | LLM para interpretar mensajes; sin él, reglas | `backend/servicios/parser_llm.py` |
| **ngrok** | URL pública para los webhooks | — |
| **Leaflet + OpenStreetMap** | Mapa del dashboard | `dashboard/src/App.tsx` |

## Cómo correrlo

Requisitos: Python 3.11, Node 20+ y ngrok.

**1. Backend**

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env                                   # completar credenciales (.env nunca va al repo)
uvicorn backend.main:app --port 8000
```

**2. Dashboard** (el backend lo sirve en `/`). La URL de la API debe quedar vacía para usar rutas relativas:

```bash
cd dashboard
printf 'VITE_API_URL=\nVITE_API_BASE=\nVITE_USE_MOCK=false\n' > .env.production.local
# PowerShell: Set-Content -Encoding ascii .env.production.local "VITE_API_URL=`nVITE_API_BASE=`nVITE_USE_MOCK=false"
npm ci && npm run build
```

Abrir `http://localhost:8000/`. Teclas: **D** muestra los controles de demo, **P** abre la foto del piloto.

**3. URL pública.** `ngrok http 8000` y poner la URL en `PUBLIC_BASE_URL` del `.env`.
- Telegram (`CANAL=telegram`): `python scripts/telegram_set_webhook.py`. El pescador abre el bot, toca `/start` y
  comparte su número.
- WhatsApp (`CANAL=whatsapp`): webhook del sandbox de Twilio en `https://<ngrok>/webhooks/whatsapp`.

**4. Preflight.** `GET /api/demo/preflight` (desde el propio PC) revisa credenciales, canal, agentes de voz, Open-Meteo, cuota y dashboard
sin enviar nada. `"listo": true` = se puede presentar.

**5. Modo demo** (por defecto). Reloj simulado (`DEMO_SPEED=60`: 1 min real = 1 h) y datos de ejemplo. Controles:
`POST /api/demo/reset`, `/avanzar?minutos=N`, `/simular_silencio/{id}` y `/escalar/{id}`. Estos controles y
"Resolver alerta" solo funcionan desde el propio PC (`http://localhost:8000`): por el link público de ngrok responden
403 y el dashboard los oculta. Lo mismo el preflight, `/transcribir` y `/api/deriva`; y por el link público los
teléfonos se ven enmascarados (`+569****5088`). Interruptores del `.env`:

| Variable | Efecto |
|---|---|
| `CANAL` | `telegram` o `whatsapp` para los mensajes al pescador |
| `WHATSAPP_REAL` / `LLAMADAS_REALES` | `false` = solo se imprimen; `true` = envíos reales, solo a `TELEFONOS_PERMITIDOS` |
| `AVISO_BOTES_CERCANOS` / `RADIO_AVISO_BOTES_MN` | Mensaje a botes cercanos al entrar en alerta (apagado por defecto; 10 mn) |

**6. Modo piloto.** `MODO_PILOTO=true` + `CANAL=telegram`: reloj real, pescadores reales inscritos por Telegram, base
propia (`piriguin_piloto.db`), alertas solo a los celulares del equipo (`PILOTO_CONTACTOS`) y aviso a botes cercanos
siempre apagado. Pasos en [docs/piloto.md](docs/piloto.md).

**Tests:** `pytest backend/tests`

Más detalle: [docs/context.md](docs/context.md) (contexto y contratos) · [docs/PLAN.md](docs/PLAN.md) (plan de trabajo).

## Equipo

Lucas, Max, Rafa y Benja. Hecho en Hack Infra Futuro 2026, track Industrias Olvidadas.
