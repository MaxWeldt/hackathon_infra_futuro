# CONTEXTO DEL PROYECTO — "PIRIGÜÍN" (nombre de trabajo)
### Hack Infra Futuro 2026 · Track 04 "Industrias Olvidadas" · Equipo de 4

> **Para la IA que lea esto (Claude Code, Cursor, etc.):** eres el asistente de desarrollo de un equipo de 4 personas en una hackathon de ~19 horas efectivas. Este archivo es la fuente de verdad del proyecto. Antes de escribir código, lee la sección de tu rol, respeta los **contratos de API** (sección 8) para no romper el trabajo de los demás y prioriza siempre que el **flujo principal funcione de punta a punta** antes de pulir. Responde en español.

---

## 0. TL;DR

**Pirigüín es un agente de seguridad para pescadores artesanales que funciona por WhatsApp y voz, sin app ni teclado.**

1. **Antes de zarpar:** el pescador manda un audio ("salgo de Tumbes a la jibia, vamos 4, vuelvo a las 6"). El agente registra el plan de viaje, revisa oleaje, viento y estado del puerto para esa zona y horario, y responde con un **semáforo** (verde, amarillo o rojo) en una nota de voz.
2. **Durante la salida:** pide check-ins periódicos. Un "ok" o la ubicación basta. Si el pronóstico empeora, avisa proactivamente para que vuelvan.
3. **Si hay silencio:** si falta un check-in o se pasa la hora de regreso, **escala solo**. Primero llama por voz al pescador. Si no contesta, avisa a la familia, al sindicato y a los botes cercanos, y genera un **paquete de búsqueda** con la última posición y una **zona de búsqueda probable calculada por deriva** (viento y corrientes) para entregarla a la Armada.
4. **Dashboard de caleta (web):** un mapa con los botes en el mar, su estado y la zona de búsqueda.

**Idea clave para el pitch: el silencio es la señal.** El sistema no necesita señal en el momento del accidente. Lo detecta porque el bote dejó de responder.

---

## 1. Rúbrica de evaluación (decide TODO)

| Criterio | Peso | Qué significa para nosotros |
|---|---|---|
| **Impacto** | 35% | Vidas. Historia real más números duros. Un usuario concreto: el pescador artesanal y su familia. |
| **Creatividad** | 25% | No es "una app de clima". Es un agente que vigila, detecta el silencio y coordina la respuesta, todo por voz y WhatsApp. |
| **Funcionalidad** | 25% | **Demo en vivo de punta a punta**: audio, semáforo, check-in, silencio, llamada, alerta y mapa de búsqueda. Nada de "esto lo haríamos después". |
| **Complejidad técnica** | 15% | Máquina de estados con escalamiento, STT y TTS, llamadas salientes, datos marinos y simulación de deriva Monte Carlo. |

**Formato:** eliminación por fases, uno contra uno. El pitch tiene que ser muy fuerte.
**Premio:** USD 2.000 por track. Además, "Best use of ElevenLabs": 3 meses del plan Scale para cada integrante. Usamos ElevenLabs de forma central, así que apuntamos a ese premio también.

---

## 2. Cronograma (hora de Santiago)

| Hora | Hito |
|---|---|
| Sáb 18:00–19:30 | Setup: repo, cuentas, "hello world" de cada integración (Twilio WhatsApp, ElevenLabs, Open-Meteo). **Contratos de API acordados.** |
| 19:30 | Cena |
| 20:00–00:00 | Construcción de los flujos principales (ver Milestones) |
| 23:00 | Taller de pitch (va Lucas) |
| **00:00** | **MILESTONE 1: happy path completo en modo demo** (audio, semáforo, check-in, regreso) |
| **03:00** | **MILESTONE 2: camino de emergencia completo** (silencio, llamada, alerta, mapa con zona de búsqueda) |
| 00:00–06:00 | Turnos de sueño (nunca dos personas durmiendo a la vez). Pulido e integración. |
| **Dom 10:00** | **FEATURE FREEZE.** Solo bugs, guion de demo y video de respaldo. |
| 10:00–12:30 | Video de respaldo grabado, slides y 5 ensayos del pitch |
| **13:00** | **ENTREGA (deadline duro)** |
| 13:45–15:45 | Los jueces pasan por la mesa: demo de 2 a 3 minutos |
| 16:15 | Finalistas en el escenario |

---

## 3. El problema (datos para el pitch, con fuentes)

- **Caso real reciente:** en mayo de 2026, la lancha "María Elena II" volcó a 12 millas náuticas al oeste de Punta Tumbes (Talcahuano). Murieron 2 pescadores y otros 2 fueron rescatados con vida. [13.cl] [Meganoticias]
- **Pesca artesanal = donde muere la gente embarcada:** según el análisis de accidentes laborales de Directemar 2024, de los 9 trabajadores embarcados fallecidos, **todos** pertenecían a la pesca artesanal. [Directemar, análisis 2024]
- **Volumen de emergencias:** en 2025 el MRCC Chile (Búsqueda y Salvamento Marítimo de la Armada) registró **275 emergencias marítimas**. [Directemar, Boletín Emergencias Marítimas 2026]
- **Escala:** 6.435 km de costa y **467 caletas artesanales reconocidas**. [The Clinic] [Ministerio de Economía, 2026]
- **El contexto humano:** los pescadores salen muchas veces con condiciones climáticas desfavorables porque necesitan el sustento (dicho por el alcalde de Talcahuano tras el naufragio). [Meganoticias]

Fuentes:
- https://www.13.cl/programas/la-tarde-es-nuestra/momentos/informan-estado-de-salud-de-pescadores-que-sobrevivieron
- https://www.meganoticias.cl/nacional/522909-naufragio-lancha-maria-elena-ii-talcahuano-un-fallecido-tres-sobrevivientes-video-25-05-2026.html
- https://www.directemar.cl/directemar/site/docs/20180607/20180607151404/6_analisis_2024.doc
- https://www.directemar.cl/directemar/site/docs/20250626/20250626115101/beem2026_alta.pdf
- https://www.theclinic.cl/2024/05/18/por-que-es-tan-caro-comer-pescado-en-un-pais-con-una-costa-de-6-435-km-la-larga-cadena-que-encarece-el-precio-de-los-productos-del-mar-en-chile/
- https://www.economia.gob.cl/wp-content/uploads/2026/03/09-03-26-pesca-artesanal-en-chile-1.pdf

> **Pendiente para Lucas:** conseguir **un testimonio real** (sindicato, caleta, mentor, conocido) de alguien que haya vivido una búsqueda. Un audio o una cita textual en el pitch suben mucho el puntaje de impacto.

---

## 4. Usuarios

| Usuario | Qué necesita | Canal |
|---|---|---|
| **Pescador o armador artesanal** (usuario principal) | Saber si salir es seguro y que alguien lo esté vigilando sin tener que hacer nada extra | WhatsApp: audios, un botón "OK", compartir ubicación |
| **Familia** | Saber dónde está y enterarse **rápido** si algo anda mal | WhatsApp y llamada |
| **Sindicato o directiva de la caleta** | Ver todos los botes en el mar y coordinar la respuesta | Dashboard web |
| **Armada (MRCC, emergencias marítimas 137)** | Datos completos y ordenados para buscar rápido | "Paquete SAR" (texto, PDF o link) que **un humano** envía o lee al llamar |

**Principio de diseño:** el pescador **nunca escribe**. Todo es por voz, con un botón o compartiendo la ubicación. Mensajes cortos, en chileno simple y con notas de voz.

---

## 5. Alcance

### MVP (lo que DEBE funcionar en la demo)
1. **Plan de zarpe por audio de WhatsApp:** transcripción, extracción estructurada (quién, cuántos, zona, hora de regreso) y confirmación.
2. **Semáforo de riesgo** para la zona y la ventana del viaje, con oleaje y viento de Open-Meteo y umbrales configurables. Respuesta en nota de voz con la razón.
3. **Check-ins periódicos** por WhatsApp. Se responde con "ok", un audio o la ubicación.
4. **Escalamiento automático** ante silencio. Una **máquina de estados** con temporizadores:
   1. Recordatorio por WhatsApp.
   2. **Llamada de voz saliente** al pescador (agente de ElevenLabs).
   3. Si no contesta: alerta a familia y sindicato (WhatsApp y llamada).
   4. Paquete SAR más zona de búsqueda.
5. **Zona de búsqueda probable** con simulación Monte Carlo de deriva desde la última posición conocida (viento + corriente).
6. **Dashboard web:** mapa con los botes, su estado y la zona de búsqueda que crece en el tiempo.
7. **MODO DEMO:** reloj acelerado, por ejemplo **1 minuto real = 1 hora simulada**, para mostrar todo el flujo en 2 minutos.

### Nice to have (solo si el MVP está listo)
- Aviso proactivo de empeoramiento del pronóstico durante la salida.
- Estado oficial de puertos (cierres de Capitanía) vía Firecrawl.
- Aviso a botes cercanos (implementado, apagado por defecto: `AVISO_BOTES_CERCANOS`). Ver abajo.
- Paquete SAR en PDF.
- Múltiples caletas o multi-tenant.

**Aviso a botes cercanos.** Al entrar a ALERTA_CALETA (por silencio o por una emergencia declarada por
mensaje), UNA vez por episodio de alerta (hasta que se resuelva), si `AVISO_BOTES_CERCANOS=true`, se manda un MENSAJE
(nunca una llamada) por el canal activo (Telegram o WhatsApp) a los pescadores con viaje activo (EN_MAR,
ATRASADO o LLAMANDO) a ≤ `RADIO_AVISO_BOTES_MN` millas náuticas (10 por defecto) de la última posición de la
embarcación en alerta (o de su zona declarada si nunca mandó ubicación), y solo si su número está en
`TELEFONOS_PERMITIDOS`. Los viajes fantasma aparecen en la lista (para el mapa) pero nunca reciben mensajes.
Con `MODO_PILOTO=true` queda SIEMPRE desactivado: nunca se alerta a pescadores reales. Cada aviso deja el
evento `aviso_botes_cercanos` (`cercanos`: cada bote dentro del radio con distancia, posición, si es fantasma,
si se le avisó y por qué no; `avisados`: a quién se le mandó), también cuando no hay nadie cerca.

### Fuera de alcance (decirlo en el pitch como "próximos pasos")
- Integración con radio VHF, AIS o dispositivos satelitales.
- Conexión oficial con la Armada.
- Hardware propio.

---

## 6. Flujos detallados

### 6.1 Zarpe
```
Pescador → [audio WhatsApp] "Salgo de caleta Tumbes a la jibia, unas 12 millas al oeste, vamos 4, vuelvo a las 6"
  → Twilio webhook → descargar audio → ElevenLabs STT (Scribe) → texto
  → LLM (extracción JSON estructurada) → {caleta, zona_desc, lat/lon aprox, tripulantes, eta}
     (si falta un dato crítico → preguntar SOLO eso, en 1 frase)
  → Riesgo: Open-Meteo (marine + viento) en la zona, ventana [ahora, eta]
  → Semáforo + razón → TTS ElevenLabs → nota de voz + texto corto
  → Viaje creado en estado EN_MAR → se envía resumen del plan a contacto(s) de emergencia (opt-in)
```
Respuesta ejemplo (amarillo): *"Anotado, Juan: salen 4 a la jibia, vuelven a las 6. Ojo: a las 3 de la tarde sube el viento a 25 nudos en esa zona. Si pueden, vuelvan antes de las 3. Le voy a escribir cada 2 horas; contésteme con un ok."*

### 6.2 Check-in
- Cada `intervalo_checkin` (por defecto 2 h simuladas) el bot escribe: "¿Todo bien? Responda ok o mande su ubicación."
- **Respuesta válida:** cualquier mensaje del número del pescador (texto, audio, ubicación). Si trae ubicación, se actualiza `ultima_posicion`.
- **Período de gracia:** 20 minutos simulados antes de escalar.

### 6.3 Escalamiento (máquina de estados del Viaje)
```
PLANIFICADO → EN_MAR ──(check-in ok)──> EN_MAR
                 │
                 ├─(regresa / "llegué")──> REGRESADO ✅
                 │
                 └─(sin respuesta tras gracia o ETA+gracia vencida)
                        ↓
                 ATRASADO: recordatorio WhatsApp
                        ↓ (gracia)
                 LLAMANDO: llamada saliente ElevenLabs al pescador
                        ├─(contesta y está bien)──> EN_MAR
                        ↓ (no contesta / reporta emergencia)
                 ALERTA_CALETA: WhatsApp + llamada a familia y sindicato,
                                dashboard en rojo, se calcula zona de búsqueda
                        ↓ (sin novedades en X min o confirmación humana)
                 ALERTA_SAR: se genera el "Paquete SAR"; el sindicato o familia
                             llama al 137 con los datos (humano en el loop)
```
**Regla de seguridad:** el sistema **NUNCA llama automáticamente a números reales de emergencia** (137, 133, etc.), ni en la demo ni en el código. En la demo, el rol "Armada" es el teléfono de un integrante del equipo.

**Si el pescador declara emergencia** (palabras como "nos volcamos", "hombre al agua", "auxilio", "nos hundimos"), se salta directo a ALERTA_CALETA y se le responde con instrucciones breves y calmadas: chaleco puesto, mantenerse juntos y con la embarcación, compartir ubicación.

### 6.4 Paquete SAR (contenido)
- Embarcación (nombre, matrícula, eslora y color si se conocen), número de tripulantes y nombres.
- Caleta de salida, hora de zarpe, zona declarada y hora estimada de regreso.
- **Última posición conocida y su hora**, más el historial de check-ins.
- Condiciones actuales y pronosticadas en la zona (viento, oleaje).
- **Zona de búsqueda probable** (polígonos del 50% y 90%) para T+1h, T+3h y T+6h.
- Contactos (armador, familia, sindicato).

---

## 7. Arquitectura y stack

```
          WhatsApp (Twilio Sandbox)                 Llamadas (Twilio número + ElevenLabs Agent)
                   │  webhook                                  ▲  outbound-call API
                   ▼                                           │
┌──────────────────────────────── BACKEND (Python · FastAPI) ─────────────────────────────┐
│  /webhooks/whatsapp   →  ingest → STT → LLM parser → servicios                           │
│  servicios: viajes (state machine) · scheduler (APScheduler, reloj demo) · riesgo        │
│             · deriva (Monte Carlo) · notificaciones (WA texto/voz, llamadas)             │
│  DB: SQLite (archivo) — o Supabase si alguien ya lo domina                               │
│  API REST para el dashboard (sección 8)                                                  │
└─────────────────────────────────────────────────────────────────────────────────────────┘
                   ▲ polling cada 2–3 s
                   │
        DASHBOARD (React + Vite + Leaflet)  — mapa de botes, estados, zona de búsqueda
```

| Pieza | Elección | Notas |
|---|---|---|
| Backend | **Python 3.11 + FastAPI** | Python porque la deriva y la parte numérica van con NumPy |
| Scheduler | **APScheduler** + `reloj.py` (reloj simulado) | Todo el código usa `reloj.ahora()`, nunca `datetime.now()` directo |
| DB | **SQLite** (SQLModel o SQLAlchemy) | Simple, sin infraestructura |
| LLM | **Tokens de Velum Labs** (ilimitados por 24 h, confirmar endpoint y modelo en la charla o el dashboard) | Solo para extracción estructurada, detección de emergencia y redacción de mensajes. **Las decisiones críticas son reglas deterministas, no el LLM.** |
| WhatsApp | **Twilio WhatsApp Sandbox** | Sin aprobación de Meta. Cada teléfono de demo debe unirse al sandbox con el código "join". Plan B: Telegram Bot API. |
| STT | **ElevenLabs Speech-to-Text (Scribe)** | Los audios de WhatsApp llegan en OGG/Opus |
| TTS (notas de voz) | **ElevenLabs TTS**, voz en español latino | Se envía como media en WhatsApp (URL pública del archivo, servido por el backend o ngrok) |
| Llamadas salientes | **ElevenLabs Agents + Twilio** | `POST https://api.elevenlabs.io/v1/convai/twilio/outbound-call` con `agent_id`, `agent_phone_number_id`, `to_number` |
| Clima marino | **Open-Meteo Marine API** (gratis, sin key) | Oleaje y corrientes |
| Viento | **Open-Meteo Forecast API** | `wind_speed_10m`, `wind_direction_10m`, `wind_gusts_10m` en nudos |
| Estado de puertos | Firecrawl sobre el sitio de Directemar (nice to have) | No hay API pública conocida. Si no alcanza, se usan los umbrales propios. |
| Exponer local | **ngrok** o cloudflared | Twilio necesita una URL pública para el webhook |

### 7.1 Endpoints externos (verificados)
```
# Oleaje y corrientes
GET https://marine-api.open-meteo.com/v1/marine
    ?latitude=-36.6&longitude=-73.3
    &hourly=wave_height,wave_period,swell_wave_height,ocean_current_velocity,ocean_current_direction
    &timezone=America/Santiago&forecast_days=2
# Si devuelve nulls cerca de la costa: probar &models=best_match o mover el punto un poco mar adentro.

# Viento
GET https://api.open-meteo.com/v1/forecast
    ?latitude=-36.6&longitude=-73.3
    &hourly=wind_speed_10m,wind_direction_10m,wind_gusts_10m
    &wind_speed_unit=kn&timezone=America/Santiago&forecast_days=2

# Llamada saliente (ElevenLabs Agent conectado a número Twilio)
POST https://api.elevenlabs.io/v1/convai/twilio/outbound-call
Headers: xi-api-key: $ELEVENLABS_API_KEY
Body: {"agent_id": "...", "agent_phone_number_id": "...", "to_number": "+569...",
       "conversation_initiation_client_data": {"dynamic_variables": {"nombre": "Juan", "embarcacion": "Doña Rosa"}}}
```
⚠️ **Convenciones de dirección (verificar con la documentación):** el viento meteorológico indica **desde dónde viene**. La dirección de la corriente oceánica normalmente indica **hacia dónde va**. Para la deriva hay que convertir ambos a vectores de desplazamiento con la misma convención.
⚠️ **Twilio en trial** solo llama y escribe a **números verificados**: verifiquen los teléfonos de los 4 integrantes temprano.

### 7.2 Variables de entorno (`.env`, NUNCA subirlo al repo)
```
VELUM_API_KEY=
VELUM_BASE_URL=
LLM_MODEL=
ELEVENLABS_API_KEY=
ELEVENLABS_AGENT_ID=
ELEVENLABS_PHONE_NUMBER_ID=
ELEVENLABS_VOICE_ID=
TWILIO_ACCOUNT_SID=
TWILIO_AUTH_TOKEN=
TWILIO_WHATSAPP_FROM=whatsapp:+14155238886
PUBLIC_BASE_URL=https://xxxx.ngrok-free.app
FIRECRAWL_API_KEY=
DEMO_MODE=true
DEMO_SPEED=60          # 1 s real = 60 s simulados (1 min real = 1 h simulada)
```

---

## 8. CONTRATOS (no cambiar sin avisar al equipo)

### 8.1 Modelo de datos
```python
Caleta(id, nombre, lat, lon, capitania)
Pescador(id, nombre, telefono_e164, caleta_id, contactos_emergencia: list[{nombre, telefono, relacion}])
Embarcacion(id, nombre, matricula, eslora_m, color, armador_id)
Viaje(id, embarcacion_id, pescador_id, tripulantes:int, zona_desc:str, zona_lat, zona_lon,
      salida_ts, eta_ts, intervalo_checkin_min:int=120, estado: Estado,
      ultima_lat, ultima_lon, ultima_pos_ts, ultimo_contacto_ts, semaforo, semaforo_razon)
Estado = PLANIFICADO|EN_MAR|ATRASADO|LLAMANDO|ALERTA_CALETA|ALERTA_SAR|REGRESADO
Evento(id, viaje_id, ts, tipo, detalle_json)   # log de todo: checkin, llamada, alerta, cambio_estado
```
Seed: 1 caleta (Tumbes, Talcahuano), 3 o 4 pescadores con los teléfonos del equipo y 2 o 3 viajes "fantasma" en el mar para que el mapa no se vea vacío.

### 8.2 Parser LLM: salida esperada
```json
{
  "intencion": "zarpe|checkin|regreso|emergencia|otro",
  "zona_desc": "12 millas al oeste de Punta Tumbes",
  "zona_lat": -36.62, "zona_lon": -73.33,
  "tripulantes": 4,
  "eta_local": "18:00",
  "faltantes": [],
  "es_emergencia": false
}
```
Prompt del parser (resumen): *"Extrae del mensaje de un pescador artesanal chileno los campos del JSON. Si menciona millas y una referencia ('12 millas al oeste de X'), estima lat/lon a partir de la caleta de origen {lat, lon}. Si falta la hora de regreso, ponla en 'faltantes'. Marca es_emergencia=true ante cualquier señal de peligro (volcamiento, hombre al agua, hundimiento, auxilio, motor muerto con mal tiempo). Responde SOLO JSON."*
Las millas náuticas se convierten en código, no en el LLM: 1 mn = 1,852 km.

### 8.3 Servicio de riesgo
```
GET /api/riesgo?lat=&lon=&desde=ISO&hasta=ISO
→ {"semaforo":"verde|amarillo|rojo",
   "razon":"Ola máx 2.8 m a las 15:00; ráfagas 28 kn",
   "max_ola_m":2.8, "max_rafaga_kn":28, "hora_peor":"15:00",
   "serie":[{"ts":"...","ola_m":1.2,"viento_kn":12,"rafaga_kn":18}, ...]}
```
**Umbrales iniciales (configurables en `config.py`, son PROVISORIOS y hay que validarlos con mentores o con las circulares de la Capitanía):**
- Rojo: `ola >= 3.0 m` o `rafaga >= 30 kn`, o puerto cerrado para naves menores.
- Amarillo: `ola >= 2.0 m` o `rafaga >= 20 kn`, o empeoramiento fuerte dentro de la ventana.
- Verde: todo lo demás.

En el pitch se dice: "umbrales calibrables por cada Capitanía". **No los presentamos como oficiales.**

### 8.4 Servicio de deriva
```
POST /api/deriva
Body: {"lat":-36.62,"lon":-73.33,"t0":"ISO (última posición)","horas":[1,3,6],
       "objeto":"persona|bote_volcado|bote", "n":2000}
→ {"t0":"...", "resultados":[
     {"horas":1, "centro":[lat,lon], "poligono_50":[[lat,lon],...], "poligono_90":[[lat,lon],...]},
     ...]}
```
**Modelo (Monte Carlo simple, "leeway"):**
- Partículas `i = 1..N` desde la última posición, con ruido inicial (radio de incertidumbre según el tiempo desde el último contacto).
- Paso `dt` de 10 minutos: `v_i = v_corriente(t, x_i) + α_objeto · v_viento10m(t, x_i) + ε_i`.
- `α_objeto`: coeficiente de abatimiento ("leeway") **configurable**, del orden de unidades porcentuales de la velocidad del viento según el objeto. Validar los valores con literatura de búsqueda y rescate (IAMSAR, modelo Leeway de OpenDrift) si hay tiempo; si no, se declaran como supuestos.
- `ε_i`: ruido gaussiano que representa la incertidumbre de los datos.
- Viento y corriente: interpolación simple de Open-Meteo (cachear la grilla de la zona una vez por consulta; la resolución es gruesa pero sirve para la demo).
- Polígonos: envolvente (convex hull o alpha shape) del 50% y 90% de las partículas más cercanas al centroide.
- **Sanity check obligatorio:** sin viento ni corriente, la nube queda centrada; con corriente hacia el norte, la nube se mueve al norte. Hacer tests unitarios de esto.

### 8.5 API para el dashboard
```
GET  /api/viajes                 → lista de Viaje (activos y recientes)
GET  /api/viajes/{id}            → Viaje + eventos + último riesgo + última deriva
GET  /api/viajes/{id}/sar        → Paquete SAR (JSON + texto formateado)
POST /api/demo/simular_silencio/{id}  → fuerza un check-in perdido (botón de demo)
POST /api/demo/reset             → vuelve el estado de demo al inicio
GET  /api/reloj                  → hora simulada actual
```

### 8.6 Agente de voz (ElevenLabs): prompt base
```
Eres "Pirigüín", el asistente de seguridad de la caleta {caleta}. Llamas a {nombre}, de la embarcación
"{embarcacion}", porque no ha respondido el último check-in. Habla en español chileno, simple, cálido y
breve (frases cortas). Objetivo: confirmar si está bien.
1) Saluda y pregunta si están todos bien.
2) Si está bien: pide que mande su ubicación por WhatsApp y despídete.
3) Si hay un problema o emergencia: mantén la calma, pregunta cuántos están, si tienen chaleco,
   y si pueden ver tierra o algún punto de referencia. Dile que ya estás avisando a la caleta.
4) Nunca prometas que viene un rescate en X minutos. Nunca des instrucciones médicas.
Al terminar, reporta el resultado vía la herramienta webhook `resultado_llamada` con
{"contesto": bool, "estado": "ok|emergencia|no_claro", "detalle": "..."}.
```
El webhook `POST /webhooks/llamada_resultado` actualiza el estado del Viaje.

---

## 9. Estructura del repo
```
piriguin/
├── backend/
│   ├── main.py              # FastAPI app + routers
│   ├── config.py            # umbrales, intervalos, DEMO_SPEED
│   ├── reloj.py             # reloj simulado (ÚNICA fuente de "ahora")
│   ├── db.py, models.py, seed.py
│   ├── webhooks/whatsapp.py, webhooks/llamadas.py
│   ├── servicios/
│   │   ├── parser_llm.py
│   │   ├── stt_tts.py        # ElevenLabs STT + TTS
│   │   ├── riesgo.py         # Open-Meteo + semáforo
│   │   ├── deriva.py         # Monte Carlo
│   │   ├── viajes.py         # máquina de estados
│   │   ├── scheduler.py      # check-ins y escalamiento
│   │   └── notificaciones.py # WA texto/voz, llamadas salientes
│   └── tests/
├── dashboard/               # React + Vite + Leaflet
├── docs/context.md          # ESTE archivo
└── .env.example
```
**Git:** `main` protegido. Cada uno trabaja en `feat/<area>` y hace merge seguido (cada 1 o 2 horas). Commits chicos. Quien rompe `main`, lo arregla primero.

---

## 10. Roles y tareas

### Rol 1 — [Software 1]: Backend núcleo y orquestación
- FastAPI, DB, modelos, seed, `reloj.py` con el modo demo.
- Webhook de WhatsApp (Twilio): recibir texto, audio y ubicación y enrutar por `intencion`.
- **Máquina de estados del Viaje** y **scheduler** de check-ins y escalamiento.
- Endpoints de la sección 8.5. Deploy local con ngrok.
- **Meta 19:30:** un mensaje de WhatsApp llega al backend y el bot responde "recibido".

### Rol 2 — [Software 2]: Voz e integraciones
- ElevenLabs STT (audios OGG de WhatsApp) y TTS (notas de voz de respuesta).
- **Agente de voz de ElevenLabs más Twilio** para llamadas salientes, con el webhook de resultado.
- `notificaciones.py`: enviar WhatsApp (texto y audio) y disparar llamadas.
- Nice to have: estado de puertos con Firecrawl.
- **Meta 19:30:** una llamada saliente real suena en el celular de un integrante.

### Rol 3 — [Industrial/Matemático]: Riesgo y deriva
- `riesgo.py`: Open-Meteo (oleaje y viento), semáforo por ventana de tiempo y razón legible.
- `deriva.py`: Monte Carlo, polígonos del 50% y 90% para varios horizontes y tests de sanity.
- Validar los umbrales y supuestos (preguntar a los mentores) y documentarlos para el pitch.
- **Meta 21:00:** `/api/riesgo` responde con datos reales de la zona de Talcahuano.

### Rol 4 — Lucas: Dashboard, producto, demo y pitch
- Dashboard React con Leaflet: botes por estado (verde, amarillo o rojo), panel del viaje, timeline de eventos, **zona de búsqueda animada** y botón "Paquete SAR".
- Guion exacto de la demo y botones de demo (`simular_silencio`, `reset`).
- Pitch: slides, historia, números, testimonio real y video de respaldo.
- Ir al taller de pitch de las 23:00.
- Probar el flujo completo como "usuario" cada vez que se integra algo.

**Si alguien termina antes:** ayuda primero al **camino de emergencia** (escalamiento, llamada y mapa), que es lo que gana la demo.

---

## 11. Guion de la demo (2:30 min)

1. **Gancho (20 s):** "En mayo, la María Elena II volcó a 12 millas de Talcahuano. Murieron dos pescadores. Según Directemar, todos los trabajadores embarcados que murieron en el período analizado eran pescadores artesanales. El problema no es que no existan rescatistas: es que nadie se entera a tiempo."
2. **Zarpe en vivo (40 s):** Lucas manda un audio por WhatsApp como pescador. Llega una nota de voz con el semáforo **amarillo** y la razón. El bote aparece en el mapa.
3. **Silencio (50 s):** se aprieta "simular silencio" (el reloj demo corre). El bot recuerda, nadie responde y **suena el celular del "pescador" en la mesa** (llamada del agente de voz) sin que nadie conteste. Luego **suena el celular de la "familia o sindicato"**. El dashboard se pone rojo y la **zona de búsqueda crece en el mapa**.
4. **Paquete SAR (20 s):** se muestra la ficha lista para dictarle a la Armada.
5. **Cierre (20 s):** "Sin app, sin teclado, sin hardware. 467 caletas, 6.435 km de costa. El silencio es la señal."

**Plan B:** si falla internet o Twilio, se reproduce el video de respaldo **y** se usa el modo demo local con los botones del dashboard.

---

## 12. Preguntas difíciles del jurado (con respuesta preparada)

| Pregunta | Respuesta |
|---|---|
| **"¿Y si no hay señal en el mar?"** | No la necesitamos en el momento del accidente: **el silencio es la señal**. El servidor detecta que el bote dejó de responder y escala con la última posición conocida y el plan declarado. Próximo paso: integrar radio VHF y mensajería satelital. |
| "¿Falsos positivos?" | Escalamiento gradual: recordatorio, luego llamada al pescador, y recién después la familia. Y siempre hay un humano antes de llamar a la Armada. |
| "¿Esto no lo hace ya la Armada?" | La Armada **responde** emergencias; nosotros **aceleramos la detección** y le entregamos mejores datos. Las embarcaciones grandes tienen sistemas de posicionamiento, pero las chicas y sus familias no tienen nada así (dato a verificar antes del pitch). |
| "¿Responsabilidad si falla?" | No reemplaza ninguna obligación ni a la autoridad marítima. Es una capa adicional, con humano en el loop para la alerta oficial. |
| "¿Modelo de negocio?" | Gratis para el pescador. Pagan o financian sindicatos, municipios costeros, fondos públicos de fomento a la pesca artesanal y aseguradoras (menos siniestralidad). |
| "¿Por qué un agente y no una app?" | Porque el usuario no usa apps ni teclado: WhatsApp y voz ya están en su teléfono. |

---

## 13. Riesgos técnicos y mitigación

| Riesgo | Mitigación |
|---|---|
| Twilio Sandbox o WhatsApp falla en la demo | Plan B: Telegram bot, más el video de respaldo |
| Llamada saliente no conecta | Probarla a las 19:30 y no dejarla para el final. Respaldo: TTS reproducido en el dashboard. |
| Open-Meteo devuelve nulls cerca de la costa | `models=best_match` o mover el punto mar adentro. Cachear respuestas para la demo. |
| WiFi colapsado (500 personas) | Hotspot del celular. Pre-cachear los datos de la zona de demo. |
| LLM lento o caído | El parser tiene fallback con regex para hora y número de tripulantes. Las decisiones críticas no dependen del LLM. |
| Integración a última hora | Contratos de la sección 8. Merges cada 1 o 2 horas. Milestones a las 00:00 y 03:00. |

---

## 14. Checklist final antes de las 13:00
- [ ] Flujo de zarpe con audio real funcionando
- [ ] Flujo de silencio, llamada, alerta y mapa funcionando en modo demo
- [ ] `POST /api/demo/reset` deja todo listo para repetir la demo
- [ ] Teléfonos de los 4 integrantes verificados en Twilio y unidos al sandbox
- [ ] Video de respaldo grabado (antes de las 10:00)
- [ ] Slides con números y fuentes
- [ ] Repo con README y entrega subida a la plataforma
- [ ] Pitch ensayado 5 veces, con las respuestas de la sección 12 memorizadas
