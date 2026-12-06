# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

- **Sindicato o directiva de la caleta** (usuario de la web): vigila todos los botes de su gente que están en el mar, se entera cuando uno deja de responder y coordina la respuesta: llamar a la familia, avisar a botes cercanos, llamar al 137 de la Armada con el paquete SAR. Piloto: Caleta Tongoy (bahía de Tongoy, Coquimbo), con pescadores reales desde el 6 de diciembre de 2026, 6:00. Lo usa desde un notebook o un PC de la sede, a veces proyectado.
- **Armada (MRCC, emergencias marítimas 137):** recibe el **paquete SAR** (`/sar/:id`) que un humano del sindicato lee por teléfono, imprime o envía. Necesita datos completos, ordenados y dictables.
- **Pescador o armador artesanal** (usuario principal del producto, **no usa la web**): habla con Pirigüín solo por WhatsApp o Telegram y por voz. Nunca escribe; manda audios, un "ok" o su ubicación.
- **Familia:** recibe avisos por mensaje y llamada. No usa la web.

## Product Purpose

Pirigüín es un agente de seguridad para pescadores artesanales que funciona por WhatsApp y voz, sin app ni teclado. Registra el plan de zarpe a partir de un audio, responde con un semáforo de riesgo según oleaje y viento, pide check-ins durante la salida y, si hay silencio, escala solo. Primero llama al pescador; si no contesta, avisa a la familia y al sindicato y genera un paquete de búsqueda con la última posición y una zona de búsqueda probable calculada por deriva.

La web es la **vista del sindicato**: un mapa de la caleta con los botes, su estado, la zona de búsqueda y las alertas. Incluye además el paquete SAR imprimible y una entrada con un globo (`/bienvenida`) para la presentación.

**Éxito:** que un bote que deja de responder se note de inmediato y que el sindicato pueda llamar a la Armada en minutos con todo lo que necesita. A corto plazo: una demo en vivo, de punta a punta, en la Hack Infra Futuro 2026 (Track 04 "Industrias Olvidadas").

## Positioning

**"El silencio es la señal."** No es una app de clima ni un rastreador GPS. El sistema no necesita señal en el momento del accidente: lo detecta porque el bote dejó de responder, escala solo y entrega a la Armada una zona de búsqueda calculada con simulación Monte Carlo de deriva (viento y corriente). El pescador no instala nada: todo es por voz y mensajería.

## Operating Context

- **Piloto en vivo (Tongoy):** cuando el backend informa modo piloto, el dashboard muestra el distintivo "Piloto en vivo · Tongoy", oculta los botones de demo y usa la hora real. Varios botes reales a la vez: los nombres tienen que leerse.
- **Demo de la hackathon.** Se proyecta ante un jurado, en 2 a 3 minutos, con un reloj simulado acelerado (`DEMO_SPEED`: 1 min real ≈ 1 h simulada). Los botones de demo se muestran con la tecla D, y `?mock=1` es el plan B sin backend.
- **Después: uso real.** Un notebook o un PC modesto en la sede del sindicato, con la pestaña abierta durante la jornada. Lo que se diseñe para la demo tiene que seguir sirviendo ahí: nada que dependa del proyector ni de hardware potente.
- **Rutas:**
  - `/`: mapa del sindicato. Abre directo, sin intro.
  - `/bienvenida`: globo de entrada que hace zoom hacia la caleta.
  - `/sar/:id`: paquete SAR imprimible, con un texto preparado para dictar al 137.
- **Datos:** el dashboard consulta el backend cada 2 s. El viento y la corriente para las partículas son archivos estáticos de Open-Meteo.

## Capabilities and Constraints

- **Estados de un viaje:** PLANIFICADO, EN_MAR, ATRASADO, LLAMANDO, ALERTA_CALETA, ALERTA_SAR, REGRESADO.
  - Las alertas se pueden resolver: el pescador responde, contesta la llamada o la caleta lo marca a salvo indicando un motivo.
- **Semáforo de riesgo al zarpar:** verde, amarillo o rojo, siempre con una razón.
- **Zona de búsqueda probable:** áreas del 50% y del 90% a 1, 3 y 6 h desde el último contacto. Son proporciones de escenarios simulados, **no probabilidades calibradas**; no presentarlas como certezas.
- **Stack:** Vite + React + TypeScript, react-leaflet y d3-geo. No hay librería de rutas.
  - Antes de agregar una dependencia, consultar al equipo.
  - Fuentes locales con @fontsource.
  - Mapa base OSM sin API key.
- **Equipo:** cuatro personas. Rafa es dueño de `dashboard/**` y `scripts/`. El backend es de los demás: no se toca desde el trabajo de diseño.
- **Fuera de alcance:** radio VHF, AIS, dispositivos satelitales, conexión oficial con la Armada, hardware propio.

## Brand Commitments

- **Nombre:** Pirigüín, con ü. Lema: "El silencio es la señal". Logo en `dashboard/src/components/Logo.tsx`; recursos en `dashboard/src/assets/piriguin-*.svg` y `docs/pitch/assets/`.
- **Color de marca:** verde agua `#3CC4AE`. El rojo se reserva para las alertas.
- **Paquete SAR:** el diseño de `docs/diseño/PaqueteSAR.dc.html` está aprobado y la ficha se considera **entregable**: no se rediseña.
- **Voz:** sobria y cercana. Español chileno claro, frases cortas, sin tecnicismos ni dramatismo. En una emergencia, directa y calmada, como el guion para el 137.

## Evidence on Hand

- **Caso real:** en mayo de 2026, la lancha "María Elena II" volcó a unas 12 millas náuticas de Punta Tumbes. Murieron 2 pescadores y 2 fueron rescatados con vida.
- **Cifras con fuente** en `docs/context.md` §3:
  - En 2024, los 9 trabajadores embarcados fallecidos eran todos de la pesca artesanal (Directemar).
  - 275 emergencias marítimas en 2025.
  - 467 caletas artesanales reconocidas.
- **Datos de demo:** seed y mock con botes frente a Tongoy. El caso de la María Elena II (Tumbes) sigue siendo la historia del pitch.
- **No hay todavía:** testimonio real, clientes, pilotos ni métricas de uso. No inventarlos.

## Product Principles

1. **El silencio es la señal:** lo primero que debe verse es quién dejó de responder y desde cuándo.
2. **Calma en la emergencia:** la información crítica se muestra clara, ordenada y accionable, sin alarmismo. El rojo significa alerta y nada más.
3. **Que se entienda de lejos:** proyectado o en un PC viejo, el estado de cada bote se lee de un vistazo.
4. **Nada de inventar certezas:** la zona de búsqueda y el riesgo se presentan como estimaciones, con su fuente.
5. **La demo nunca se cae:** `/` siempre abre el mapa, y si falta un dato el resto sigue funcionando.

## Accessibility & Inclusion

- Contraste de texto de al menos 4,5:1 y texto de al menos 14 px: tiene que leerse proyectado.
- El estado nunca se comunica solo con color: siempre va acompañado de una etiqueta de texto.
- El paquete SAR se tiene que poder imprimir y dictar por teléfono.
