# PLAN DE DESARROLLO — PIRIGÜÍN
### Hack Infra Futuro 2026 · Sáb 5 dic 18:15 → Dom 6 dic 13:00 (entrega)

> Va en el repo como `docs/PLAN.md`, junto a `docs/context.md`.
> **context.md** = QUÉ construimos y los contratos. **PLAN.md** = QUIÉN hace QUÉ, CUÁNDO y en qué orden.
> Cada tarea tiene un **"Listo cuando"**: si no se cumple, la tarea no está lista.

## Equipo

| Persona | Herramienta | Rol | Foco |
|---|---|---|---|
| **Lucas** | Claude Code | **Backend núcleo** + presentador del pitch | Orquestación: WhatsApp → parser → máquina de estados → API |
| **Rafa** | Claude Code | **Riesgo, deriva y dashboard** | Matemática (semáforo y Monte Carlo) + mapa web |
| **Max** | Copilot | **Voz y telefonía** | Twilio, ElevenLabs (transcripción, voz y llamadas), notificaciones |
| **Benja** | Copilot | **Producto, datos, QA y pitch** | Textos del bot, datos de prueba, pruebas de punta a punta, slides y video |

**Criterio del reparto:** Lucas y Rafa (Claude Code) se llevan los módulos con más código y lógica. Max y Benja (Copilot) se llevan las integraciones guiadas por documentación, la configuración de servicios, los contenidos y las pruebas: tareas donde el código es más corto y lo que cuesta es configurar bien y probar.

---

## 0. Cómo usar este plan con tu IA

**Lucas y Rafa (Claude Code):**
```
Lee docs/context.md y docs/PLAN.md. Soy [NOMBRE]. Implementa la tarea [T#.#] exactamente como está
descrita. Respeta los contratos de la sección 8 de context.md y la tabla de "dueños de archivos"
de PLAN.md (no edites archivos de otro). Usa reloj.ahora() en vez de datetime.now().
Cuando termines, dame los comandos para probar el "Listo cuando".
```

**Max y Benja (Copilot Chat en VS Code):** abran los dos documentos en pestañas y referéncienlos con `#file`:
```
#file:docs/context.md #file:docs/PLAN.md Soy [NOMBRE]. Ayúdame con la tarea [T#.#], paso [n].
Respeta las firmas de la sección 3 de PLAN.md.
```
Consejo para Copilot: pidan **un paso a la vez** (una función por vez), no la tarea completa. Para Twilio y ElevenLabs, peguen en el chat el ejemplo de la documentación oficial y pídanle que lo adapte.

---

## 1. Hitos (no negociables)

| Hora | Hito | Qué tiene que funcionar |
|---|---|---|
| **19:30** | **I0: hello worlds** | WhatsApp hace eco · **suena una llamada saliente** · Open-Meteo devuelve datos · dashboard con datos mock |
| **21:30** | **I1: primeras integraciones** | `/api/riesgo` real · dashboard leyendo `/api/viajes` real · transcripción y voz funcionando sueltas |
| **00:00** | **M1: happy path** | Audio de zarpe → viaje → semáforo en nota de voz → bote en el mapa → check-in "ok" → "llegué" → REGRESADO |
| **03:00** | **M2: camino de emergencia** | Silencio → recordatorio → **llamada** → alerta a familia → **zona de búsqueda en el mapa** → Paquete SAR |
| 03:00–10:00 | Robustez | Reset de demo confiable; la demo completa se repite 5 veces sin fallar |
| **10:00** | **FREEZE** | Nada nuevo. Video de respaldo grabado. |
| **12:30** | Release | Lucas hace merge de `dev` a `main` |
| **13:00** | **ENTREGA** | |

---

## 2. Git y dueños de archivos

### Flujo de ramas
- **`dev`** = rama de integración. **Todo se sube a `dev`**, nunca directo a `main`.
- **`main`** = solo la versión final. Lucas hace el merge `dev → main` a las 12:30.
- Prefijos de rama:
  - `feat/<descripcion>` para funcionalidades, por ejemplo `feat/core-maquina-estados`, `feat/voz-llamadas`, `feat/deriva`, `feat/dashboard-mapa`.
  - `fix/<descripcion>` para arreglos, por ejemplo `fix/voz-auth-twilio`.
  - `docs/<descripcion>` para documentos, por ejemplo `docs/pitch`, `docs/readme`.
- Ramas **cortas**: una por tarea. Se integran a `dev` cada 1 o 2 horas como máximo.

### Cómo integrar a `dev` (siempre igual)
```bash
git checkout dev && git pull origin dev
git checkout feat/mi-tarea && git rebase dev        # o: git merge dev
# probar que corre localmente
git checkout dev && git merge feat/mi-tarea && git push origin dev
# avisar en el chat: "subí X a dev"
```
(Si prefieren PR en GitHub: PR hacia `dev` y que lo apruebe cualquiera en menos de 5 minutos. No esperar revisiones largas.)

### Reglas
- `dev` siempre tiene que correr. Quien lo rompe, lo arregla primero con una rama `fix/...`.
- ¿Dependencia nueva de Python? Se le pide a Lucas (dueño de `requirements.txt`). El `package.json` es de Rafa.
- ¿Cambio de contrato (context.md, sección 8)? Se avisa en el chat **antes** de codear.
- `.env` **jamás** al repo. Las credenciales van por mensaje privado. En el repo solo va `.env.example`.
- Commits chicos: `feat(core): máquina de estados` · `fix(voz): auth descarga audio`.

### Dueños de archivos
| Persona | Dueño de |
|---|---|
| **Lucas** | `backend/main.py`, `config.py`, `reloj.py`, `db.py`, `models.py`, `webhooks/whatsapp.py`, `servicios/viajes.py`, `servicios/scheduler.py`, `servicios/parser_llm.py`, `routers/api.py`, `routers/demo.py`, `requirements.txt`, `README.md` |
| **Rafa** | `servicios/riesgo.py`, `servicios/deriva.py`, `routers/riesgo.py`, `routers/deriva.py`, `tests/test_riesgo.py`, `tests/test_deriva.py`, `notebooks/`, `backend/fixtures/`, **`dashboard/**`** |
| **Max** | `servicios/stt_tts.py`, `servicios/notificaciones.py`, `webhooks/llamadas.py`, `scripts/test_*.py` (de voz), configuración de Twilio y de los agentes de ElevenLabs |
| **Benja** | `servicios/mensajes.py`, `seed.py`, `docs/pitch/**`, `docs/qa.md`, `scripts/demo_*.py` |

**Servidor de integración:** desde M1, el backend "oficial" de la demo corre en el **PC de Lucas**, con su ngrok. Los demás prueban en su PC con su propio backend local y suben a `dev`; Lucas hace pull y reinicia.

---

## 3. Interfaces internas (para trabajar en paralelo con mocks)

Cada dueño sube **primero la firma con un mock** que devuelve datos falsos válidos. Así nadie se bloquea. Después reemplaza el mock por la implementación real **sin cambiar la firma**.

```python
# servicios/riesgo.py  (Rafa)
def evaluar(lat: float, lon: float, desde: datetime, hasta: datetime) -> dict
    # → {"semaforo","razon","max_ola_m","max_rafaga_kn","hora_peor","serie":[...]}  (contrato 8.3)

# servicios/deriva.py  (Rafa)
def simular(lat: float, lon: float, t0: datetime, horas: list[int] = [1,3,6],
            objeto: str = "bote_volcado", n: int = 2000) -> dict
    # → {"t0", "resultados":[{"horas","centro","poligono_50","poligono_90"}]}  (contrato 8.4)

# servicios/stt_tts.py  (Max)
def transcribir(media_url: str, content_type: str) -> str
def sintetizar(texto: str) -> str          # → URL pública del audio (PUBLIC_BASE_URL/static/audio/<uuid>.mp3)

# servicios/notificaciones.py  (Max)
def enviar_whatsapp(to_e164: str, texto: str, audio_url: str | None = None) -> None
def llamar(to_e164: str, modo: str, variables: dict) -> str   # modo: "pescador" | "familia" → id de llamada
def avisar_contactos(viaje_id: int, texto: str, llamar_tambien: bool = False) -> None

# servicios/parser_llm.py  (Lucas)
def parsear(texto: str, caleta: dict) -> dict     # → contrato 8.2

# servicios/mensajes.py  (Benja): textos cortos, en chileno, aptos para voz
def zarpe_confirmado(viaje, riesgo) -> str
def pedir_dato_faltante(campo: str) -> str
def pedir_checkin(viaje) -> str
def recordatorio(viaje) -> str
def emergencia_instrucciones() -> str
def alerta_familia(viaje) -> str
def alerta_sindicato(viaje, sar_url: str) -> str
def bienvenida_regreso(viaje) -> str

# servicios/viajes.py  (Lucas)
def registrar_resultado_llamada(viaje_id: int, contesto: bool, estado: str, detalle: str) -> None
```

---

## 4. Motor de tiempo (diseño fijo, lo implementa Lucas)

**Reloj simulado** (`reloj.py`):
```
ahora() = INICIO_SIM + (time.time() - INICIO_REAL) * DEMO_SPEED
DEMO_SPEED = 60  → 1 minuto real = 1 hora simulada (en demo)
reset(inicio_sim) → reinicia ambos inicios
```
**Escalamiento con un "tick" cada 2 segundos reales** (no con jobs programados por viaje): `scheduler.tick()` recorre los viajes activos y decide según `reloj.ahora()`.

| Estado actual | Condición (tiempo simulado) | Acción | Nuevo estado |
|---|---|---|---|
| EN_MAR | pasó `intervalo_checkin` desde el último pedido | `pedir_checkin` (WhatsApp) | EN_MAR (marca `checkin_pedido_ts`) |
| EN_MAR | check-in pedido sin respuesta tras `GRACIA_CHECKIN=20 min`, **o** `eta + 30 min` vencida | `recordatorio` | ATRASADO |
| ATRASADO | `15 min` sin respuesta | `notificaciones.llamar(pescador)` | LLAMANDO |
| LLAMANDO | resultado "ok" | — | EN_MAR |
| LLAMANDO | resultado "emergencia", no contestó, o `10 min` sin resultado | avisar a contactos + `deriva.simular` + guardar | ALERTA_CALETA |
| ALERTA_CALETA | `30 min` o botón "escalar" | Paquete SAR + link al sindicato | ALERTA_SAR |
| cualquiera | mensaje con `es_emergencia=true` | `emergencia_instrucciones` + contactos + deriva | ALERTA_CALETA |
| cualquiera activo | intención "regreso" | `bienvenida_regreso` | REGRESADO |

Con DEMO_SPEED=60, el camino completo desde el silencio hasta ALERTA_CALETA dura **unos 45 segundos reales**. Todos los tiempos van en `config.py`. Cada transición escribe un `Evento`, que el dashboard muestra en el timeline.

---

## 5. FASE 0 — Kickoff (18:15–18:45, TODOS)

| # | Quién | Paso |
|---|---|---|
| 0.1 | Todos (10 min) | Leer `context.md` secciones 0, 5, 6 y 8 completas. Dudas en voz alta **ahora**. |
| 0.2 | Lucas | Push del esqueleto (T-L1) a **`dev`** **antes de las 18:40**. Los demás clonan después. |
| 0.3 | Max | Crea la cuenta de **Twilio** y la de **ElevenLabs** (créditos del evento) y comparte las keys por privado. |
| 0.4 | Benja | Averigua con la organización **cómo se usan los tokens de Velum** (endpoint, modelo y key) y los comparte. |
| 0.5 | Todos | Mandan su **celular** (+569...) al chat. Max los verifica en Twilio. |
| 0.6 | Rafa | Parte con T-R1 de inmediato: no necesita cuentas. |
| 0.7 | Todos | Canal de coordinación y regla: "bloqueado más de 20 min → aviso inmediato". |

---

## 6. TAREAS POR PERSONA

### LUCAS — Backend núcleo y orquestación (Claude Code)

**T-L1 · Esqueleto del repo (18:15–18:40)** · rama `feat/core-esqueleto` → `dev`
1. Crear la estructura de `context.md`, sección 9, más `backend/static/audio/`, `backend/routers/` y `scripts/`.
2. `requirements.txt`: `fastapi uvicorn[standard] sqlmodel httpx python-dotenv python-multipart apscheduler twilio elevenlabs numpy scipy shapely pytest`
3. `.env.example` (context.md, 7.2) y `.gitignore` (`.env`, `*.db`, `__pycache__`, `node_modules`, `backend/static/audio/*`).
4. `backend/main.py`: `GET /health`, montaje de `/static`, CORS abierto e inclusión de los routers de todos (`api`, `demo`, `riesgo`, `deriva`, `llamadas`).
5. **Stubs con las firmas de la sección 3** para todos los servicios (con mocks que devuelven datos válidos), para que todos importen sin errores.
6. `README.md` con las instrucciones de setup y ejecución: `uvicorn backend.main:app --reload --port 8000`.
7. Crear la rama `dev` desde `main`, subir y proteger `main` si se puede.
- **Listo cuando:** los 4 clonan `dev` y `curl localhost:8000/health` devuelve `{"ok":true}`.

**T-L2 · Webhook de WhatsApp (18:40–19:30) → I0** · `feat/core-whatsapp`
1. Esperar a que Max tenga el sandbox (T-M1). Mientras, escribir `webhooks/whatsapp.py`: recibir el form (`From`, `Body`, `NumMedia`, `MediaUrl0`, `MediaContentType0`, `Latitude`, `Longitude`, `MessageSid`), loguearlo y responder "Recibido: {Body}".
2. `ngrok http 8000` en el PC de Lucas, pasarle la URL a Max para que la configure en Twilio y compartir `PUBLIC_BASE_URL` (usar un dominio estático de ngrok si se puede, para que no cambie).
- **Listo cuando:** cualquiera escribe al sandbox y recibe "Recibido: …". Con un audio, el log muestra `MediaUrl0`.

**T-L3 · DB y API de lectura (19:30–20:30, cenar en medio)** · `feat/core-db`
1. `models.py` según context.md 8.1, más `checkin_pedido_ts`, `llamada_id` y `deriva_json` en Viaje.
2. Conectar con `seed.py` (de Benja; mientras tanto, un seed mínimo propio).
3. `routers/api.py`: `GET /api/viajes`, `GET /api/viajes/{id}` (con eventos), `GET /api/reloj`.
- **Listo cuando:** `curl localhost:8000/api/viajes` devuelve el formato del contrato. **Avisar a Rafa** para que el dashboard deje los mocks.

**T-L4 · Reloj + máquina de estados + tick (20:30–21:45)** · `feat/core-maquina-estados`
1. `reloj.py` (sección 4) y `config.py` con todos los tiempos, los umbrales y la lista blanca de teléfonos.
2. `viajes.py`: `crear_viaje`, `registrar_checkin`, `registrar_regreso`, `marcar_emergencia`, `transicionar(viaje, estado, motivo)` (siempre escribe un Evento) y `registrar_resultado_llamada`.
3. `scheduler.py`: `tick()` según la tabla de la sección 4, ejecutado cada 2 s como tarea de fondo al iniciar la app.
4. `routers/demo.py`: `POST /api/demo/reset`, `POST /api/demo/simular_silencio/{id}`, `POST /api/demo/escalar/{id}`.
5. `tests/test_viajes.py` con un reloj falso, cubriendo cada transición.
- **Listo cuando:** los tests pasan y `simular_silencio` lleva el viaje solo a ATRASADO → LLAMANDO → ALERTA_CALETA (con las notificaciones en mock) en menos de 60 s reales.

**T-L5 · Parser LLM + enrutamiento (21:45–23:00)** · `feat/core-parser`
1. `parser_llm.py`: Velum con el prompt de context.md 8.2, salida JSON validada con pydantic. **Fallback con regex** (hora, número de tripulantes y palabras de emergencia) si el LLM falla.
2. Millas y rumbo a lat/lon **en código** (1 mn = 1,852 km).
3. Enrutamiento en el webhook: audio → `transcribir` → `parsear` → según la intención:
   - `zarpe` (con datos faltantes → `pedir_dato_faltante`, guardando un borrador por teléfono): `crear_viaje` → `riesgo.evaluar` → `mensajes.zarpe_confirmado` → `sintetizar` → `enviar_whatsapp` → `avisar_contactos(plan)`.
   - `checkin` → `registrar_checkin`; `regreso` → `registrar_regreso`; `emergencia` → `marcar_emergencia`.
4. Responder a Twilio en **menos de 10 s** y procesar en background. Idempotencia por `MessageSid`.
- **Listo cuando:** un texto "salgo de Tumbes a la jibia 12 millas al oeste, vamos 4, vuelvo a las 6" crea el viaje y responde con el semáforo.

**T-L6 · Integración M1 (23:00–00:00).** Hacer pull de `dev` con lo de Max, Rafa y Benja y probar con **audio real**.
- **Listo cuando:** M1 completo (sección 7).

**T-L7 · Integración M2 (00:00–03:00)** · `feat/core-escalamiento`
1. Al entrar a LLAMANDO → `notificaciones.llamar(pescador, "pescador", {...})` y guardar `llamada_id`.
2. Al entrar a ALERTA_CALETA → `deriva.simular(...)`, guardar `deriva_json` y luego `avisar_contactos(alerta_familia, llamar_tambien=True)`.
3. `GET /api/viajes/{id}/sar` (JSON y texto, context.md 6.4). Al entrar a ALERTA_SAR, enviar el link al sindicato.
- **Listo cuando:** M2 completo y suenan de verdad los celulares del "pescador" y la "familia".

**T-L8 · Robustez (03:00–07:45):** errores de servicios externos, `reset` 100% confiable y apoyo a quien esté atrasado.
**Pitch:** Lucas es el **presentador**. Duerme de 07:45 a 10:00 y después ensaya con Benja.

---

### RAFA — Riesgo, deriva y dashboard (Claude Code)

**T-R1 · Exploración de datos (18:15–19:00) → I0** · `feat/riesgo-datos`
1. Notebook o script: Marine API y Forecast API de Open-Meteo (context.md 7.1) para 3 o 4 puntos frente a Talcahuano (por ejemplo, 12 mn al oeste de Punta Tumbes).
2. Revisar **nulls** cerca de la costa (probar `models=best_match` o puntos más mar adentro) y **confirmar las convenciones de dirección** (viento: desde dónde viene; corriente: hacia dónde va).
3. Guardar fixtures JSON en `backend/fixtures/` (respaldo offline).
- **Listo cuando:** hay datos reales de la zona de demo guardados.

**T-R2 · `riesgo.py` + router (19:00–20:15) → I1** · `feat/riesgo`
1. Primero, push del mock a `dev`.
2. `evaluar(...)`: pedir ambas APIs, filtrar a la ventana, calcular la ola máxima, la ráfaga máxima y la hora peor, y aplicar los umbrales de `config.py` (context.md 8.3). La `razon` va corta y apta para leer en voz alta.
3. Cache de 30 minutos y fallback a fixtures. `routers/riesgo.py` → `GET /api/riesgo`. Tests de verde, amarillo y rojo.
- **Listo cuando:** `curl "localhost:8000/api/riesgo?lat=-36.62&lon=-73.33&desde=...&hasta=..."` devuelve el contrato con datos reales.

**T-R3 · Dashboard (20:15–22:30) → I1** · `feat/dashboard-mapa`
1. `npm create vite@latest dashboard -- --template react-ts`, luego `npm i leaflet react-leaflet`.
2. Primero con `src/mock.ts` (contrato 8.5) y después con polling cada 2 s a `/api/viajes` y `/api/reloj`.
3. Mapa centrado en Talcahuano y marcadores por estado: EN_MAR verde · ATRASADO o LLAMANDO amarillo, con pulso · ALERTA rojo, parpadeando · REGRESADO gris.
4. Panel del viaje: embarcación, tripulantes, zona, hora de regreso, semáforo con su razón y **timeline de eventos**. Hora simulada visible arriba.
5. Botones de demo (se muestran con la tecla "D"): Reset, Simular silencio y Escalar.
- **Listo cuando:** un viaje creado por WhatsApp aparece solo en el mapa en menos de 3 s.

**T-R4 · `deriva.py` (22:30–00:45)** · `feat/deriva`
1. Primero, push del mock (polígonos falsos alrededor del punto).
2. Grilla de viento y corriente de la zona (unos 3×3 puntos para [t0, t0+6h]) con interpolación simple.
3. Monte Carlo (context.md 8.4): N=2000, dt=10 min, `v = corriente + α·viento + ε`, con α por objeto en `config.py` y ruido inicial proporcional al tiempo desde el último contacto.
4. Polígonos con shapely: 50% y 90% de las partículas más cercanas al centroide → convex hull → [lat, lon].
5. Tests de sanity (sin forzantes queda centrada; con corriente norte se mueve al norte; más horas, más área). Debe tardar menos de 2 s.
6. `routers/deriva.py` → `POST /api/deriva`.
- **Listo cuando:** pasan los tests y los polígonos se ven razonables en geojson.io.

**T-R5 · Visual de emergencia en el dashboard (00:45–02:45) → M2** · `feat/dashboard-emergencia`
1. Polígonos de deriva: el 90% rojo transparente y el 50% rojo más fuerte, animados de 1 h → 3 h → 6 h. **Es el momento wow de la demo.**
2. Marcador de "última posición conocida" con la hora y banner rojo: "ALERTA: Doña Rosa sin contacto desde las 14:20".
3. Vista "Paquete SAR" (`/sar/:id`) limpia, lista para leerla por teléfono.
- **Listo cuando:** al apretar "Simular silencio", en menos de 60 s se ve toda la secuencia y la zona de búsqueda.

**T-R6 (mañana):** ajustar `config.py` con los umbrales y el α que valide Benja con los mentores, y dejar 3 bullets de "supuestos del modelo" para las slides.

---

### MAX — Voz y telefonía (Copilot)

**T-M1 · Cuentas y WhatsApp Sandbox (18:15–18:50) → I0**
1. Crear la cuenta de Twilio y compartir `ACCOUNT_SID` y `AUTH_TOKEN` por privado.
2. Twilio Console → Messaging → Try it out → **WhatsApp Sandbox**. Compartir el código `join xxx-yyy`. **Los 4** lo mandan desde su WhatsApp.
3. Twilio → **Verified Caller IDs**: verificar los 4 celulares.
4. Twilio → Voice → **Geo Permissions → habilitar Chile**.
5. Cuando Lucas pase su URL de ngrok: Sandbox → "When a message comes in" = `https://<ngrok>/webhooks/whatsapp` (POST).
6. Crear o activar ElevenLabs (créditos del evento) y compartir `ELEVENLABS_API_KEY`.
- **Listo cuando:** los 4 están en el sandbox y verificados, y el eco de Lucas responde.

**T-M2 · Llamada saliente funcionando (18:50–19:45) → I0, LA TAREA MÁS CRÍTICA DE LA TARDE**
1. Obtener un número de Twilio (el de trial sirve).
2. ElevenLabs → Agents: crear **"Pirigüín – pescador"** con el prompt de context.md 8.6 (se puede copiar y pegar), idioma español, una voz latina cálida y variables `{{nombre}}`, `{{embarcacion}}`, `{{caleta}}` y `{{viaje_id}}`.
3. ElevenLabs → Phone Numbers → importar el número de Twilio. Anotar `ELEVENLABS_AGENT_ID` y `ELEVENLABS_PHONE_NUMBER_ID`.
4. `scripts/test_llamada.py`: `POST https://api.elevenlabs.io/v1/convai/twilio/outbound-call` con `agent_id`, `agent_phone_number_id`, `to_number` y `conversation_initiation_client_data.dynamic_variables`.
- **Listo cuando:** **suena tu celular**, el agente te saluda por tu nombre y se puede conversar. **Si a las 19:45 no funciona, avisar al tiro.** Lucas o Rafa ayudan con Claude Code.

**T-M3 · `stt_tts.py` (19:45–21:15)** · `feat/voz-stt-tts`
1. Probar sueltos: `scripts/test_tts.py` (genera un mp3) y `scripts/test_stt.py` (transcribe una nota de voz de WhatsApp descargada).
2. `transcribir(media_url, content_type)`: descargar desde Twilio con **autenticación básica** (SID y token), mandar a ElevenLabs Speech-to-Text con idioma "es" y devolver el texto.
3. `sintetizar(texto)`: TTS a mp3 en `backend/static/audio/<uuid>.mp3` y devolver `f"{PUBLIC_BASE_URL}/static/audio/<uuid>.mp3"`. Cache: el mismo texto devuelve el mismo archivo.
- **Listo cuando:** con un `MediaUrl0` real devuelve el texto, y la URL de `sintetizar("hola")` suena en el navegador.

**T-M4 · `notificaciones.py` (21:15–22:30)** · `feat/voz-notificaciones`
1. `enviar_whatsapp(to, texto, audio_url)`: si hay audio, mandar primero el audio y después el texto.
2. `llamar(to, modo, variables)`: elegir el agente según `modo` y devolver el id.
3. `avisar_contactos(viaje_id, texto, llamar_tambien)`: WhatsApp a cada contacto y, si corresponde, llamada con `modo="familia"`.
4. **Lista blanca** de números en `config.py` (pedirle a Lucas que la agregue). Fuera de la lista no se envía nada.
- **Listo cuando:** desde una consola de Python, cada función manda o llama de verdad a un celular del equipo.

**T-M5 · Resultado de la llamada (22:30–00:00)** · `feat/voz-resultado`
1. En el agente de ElevenLabs, crear la **herramienta webhook** `resultado_llamada` → `POST {PUBLIC_BASE_URL}/webhooks/llamada_resultado` con el esquema `{"viaje_id": int, "contesto": bool, "estado": "ok|emergencia|no_claro", "detalle": str}`.
2. `webhooks/llamadas.py`: recibir, validar y llamar a `viajes.registrar_resultado_llamada(...)` (función de Lucas).
- **Listo cuando:** al contestar "estamos bien" el viaje vuelve a EN_MAR, y con "nos volcamos" pasa a ALERTA_CALETA.

**T-M6 · Agente "familia" (00:00–02:30) → M2**
Segundo agente: "Le llamo de Pirigüín, de la caleta {caleta}. No hemos podido contactar a {nombre} de la embarcación {embarcacion} desde las {hora}. Ya avisamos a la caleta. ¿Usted ha sabido algo de él?". Tono calmado y **nunca** afirmar que hubo un accidente.
- **Listo cuando:** en M2 suena el celular del contacto "familia" con ese mensaje.

**T-M7 (mañana, solo si M2 está estable):** grabar el **video de respaldo** con Benja antes de las 10:00.

---

### BENJA — Producto, datos, QA y pitch (Copilot)

**T-B1 · Gestiones (18:15–18:45)**
1. Conseguir el acceso a **Velum** (endpoint, modelo y key) y compartirlo.
2. Pedir a mentores u organizadores contacto con algún **sindicato o caleta** para un testimonio. Preguntar también en la sala si alguien tiene familia pescadora.

**T-B2 · `seed.py`: datos realistas (18:45–19:45)** · `feat/seed`
1. Caleta Tumbes (Talcahuano): buscar las coordenadas reales en el mapa.
2. 4 pescadores con **nombres chilenos realistas** y los **celulares del equipo**. Cada uno con un contacto de emergencia (el celular de otro integrante).
3. 4 embarcaciones con nombres típicos ("Doña Rosa", "San Pedro", etc.), matrícula ficticia, eslora y color.
4. 2 o 3 viajes "fantasma" EN_MAR en posiciones **mar adentro** (verificar en el mapa que no caigan en tierra).
- **Listo cuando:** Lucas lo conecta y `/api/viajes` muestra los datos.

**T-B3 · `mensajes.py`: la voz del producto (19:45–21:00)** · `feat/mensajes`
Las 8 funciones de la sección 3. Reglas: menos de 30 palabras, chileno simple, trato de "usted", sin jerga técnica y que se entiendan **escuchados**. El de emergencia: calmado, con 3 instrucciones (chaleco puesto, mantenerse juntos y junto al bote, mandar ubicación).
- **Listo cuando:** las 8 funciones devuelven textos leídos en voz alta por otra persona y que suenan naturales.

**T-B4 · QA y scripts de demo (21:00–23:00)** · `docs/qa`
1. `docs/qa.md`: los checklists de M1 y M2 (sección 7), con columna de resultado y responsable.
2. `scripts/demo_reset.sh` y `scripts/demo_silencio.sh` (curl a los endpoints de demo).
3. Probar cada pieza que llegue a `dev` y reportar bugs en el chat con pasos para reproducirlos.
4. **23:00: taller de pitch.** Va Benja y toma notas para Lucas.

**T-B5 · Corre M1 y M2 (00:00 y 03:00)**
Ejecuta los checklists de `qa.md` con el equipo y anota qué falla.

**T-B6 · Pitch y validación (después de dormir, 03:00–12:30)** · `docs/pitch`
1. Validar con los mentores los **umbrales de oleaje y viento** y el coeficiente de deriva; pasarlos a Rafa.
2. Verificar para el pitch el dato de los sistemas de posicionamiento en embarcaciones artesanales (context.md, sección 12).
3. Slides (máximo 7): gancho → problema con números → solución → **demo en vivo** → impacto y escala → modelo de negocio → próximos pasos.
4. Guion exacto de la demo (context.md, sección 11): quién dice qué, quién aprieta qué y qué celular suena.
5. **Video de respaldo** grabado con Max **antes de las 10:00**.
6. 5 ensayos con Lucas (presentador), incluidas las preguntas difíciles (context.md, sección 12).

---

## 7. Pruebas de integración (Benja las coordina)

**I0 (19:30)**
- [ ] Eco de WhatsApp (Lucas + Max)
- [ ] Suena la llamada saliente (Max)
- [ ] Datos reales de Open-Meteo (Rafa)
- [ ] Seed listo (Benja)

**M1 (00:00)**: con DEMO_SPEED=60
1. `POST /api/demo/reset`
2. Audio por WhatsApp: "Salgo de Tumbes a la jibia, doce millas al oeste, vamos cuatro, vuelvo a las seis".
3. ✅ Nota de voz con el semáforo y la razón · ✅ el bote aparece en el mapa · ✅ el contacto recibe el plan.
4. Pedido de check-in → responder "ok" → ✅ evento en el timeline.
5. "Llegamos" → ✅ REGRESADO.

**M2 (03:00)**
1. Reset y zarpe.
2. Dashboard → "Simular silencio".
3. ✅ Recordatorio → ✅ **suena el celular del pescador** (no contestar) → ✅ **suena el celular de la familia** → ✅ banner rojo y zona de búsqueda → ✅ "Escalar" muestra el Paquete SAR.
4. Repetir **contestando** "estamos bien" → ✅ vuelve a EN_MAR.
5. Repetir con el audio "¡nos volcamos!" → ✅ directo a ALERTA_CALETA con instrucciones.

---

## 8. Syncs y sueño

**Syncs de 5 minutos, de pie:** 20:00 · 22:00 · 00:00 (M1) · 03:00 (M2) · 07:00 · 10:00 (freeze).
Formato: qué funciona, en qué estoy bloqueado y qué cortamos.

**Turnos de sueño (nunca dos personas durmiendo a la vez; ajustable):**

| Quién | Duerme | Antes de dormir debe dejar |
|---|---|---|
| Benja | 00:30–03:00 | Checklist de QA listo y M1 probado (despierta para correr M2) |
| Max | 03:15–05:45 | Llamadas estables y M2 probado 3 veces |
| Rafa | 05:45–07:45 | Deriva y dashboard estables en `dev` |
| Lucas | 07:45–10:00 | `dev` estable y reset confiable (llega fresco para presentar) |

---

## 9. Si vamos atrasados: qué cortar (en este orden)

1. ❌ Estado de puertos con Firecrawl
2. ❌ Aviso proactivo de empeoramiento del pronóstico
3. ❌ Agente "familia" con llamada (queda solo WhatsApp a la familia)
4. ❌ Vista imprimible del SAR (queda el panel en el dashboard)
5. ❌ Transcripción de audios (se acepta texto; la respuesta en voz se mantiene)

**NUNCA se corta:** zarpe → semáforo · silencio → **llamada** → alerta → **zona de búsqueda en el mapa**.

---

## 10. Checklist de entrega (12:00–13:00)
- [ ] `dev` corre limpio desde un clon nuevo siguiendo el README
- [ ] 12:30: Lucas hace merge `dev → main`
- [ ] `docs/context.md`, `docs/PLAN.md` y README con capturas
- [ ] Video de respaldo subido
- [ ] Entrega en la plataforma antes de las 13:00 (no a las 12:59)
- [ ] Celulares cargados, hotspot listo y demo reseteada para las 13:45
