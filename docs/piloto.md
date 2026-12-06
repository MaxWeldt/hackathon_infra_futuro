# Piloto real en Tongoy: guía de operación

**Hoy:** a las 6:00, cinco pescadores reales de Caleta Tongoy usan Pirigüín por Telegram (@piriguin_caleta_bot). A las 13:45 se vuelve al modo demo para la presentación.

Comandos para **PowerShell**, desde la carpeta del repo (`hackathon_infra_futuro`). En PowerShell, `curl.exe` (con `.exe`) es el curl de verdad.

## Qué cambia en modo piloto (`MODO_PILOTO=true`)

| | Demo | Piloto |
|---|---|---|
| Reloj | simulado (`DEMO_SPEED`, reset a las 10:00) | **real**, hora de Chile |
| Base de datos | `piriguin.db` | `piriguin_piloto.db` (la demo no se toca) |
| Datos iniciales | 5 pescadores y 2 viajes fantasma | solo las caletas |
| Inscripción | seed | por Telegram: `/start` → «Compartir mi número» → «¿Cómo se llama su embarcación?» |
| Contactos al alertar | familia del seed | **solo `PILOTO_CONTACTOS`** (equipo). El primero es el sindicato |
| Llamadas | `TELEFONOS_PERMITIDOS` | solo `PILOTO_CONTACTOS` (y en la lista blanca) o el propio pescador si `PILOTO_LLAMAR_PESCADOR=true`. **Nunca otro número** |
| Tiempos | check-in 120 min, gracia 20 min, ETA + 30 min | check-in 120 min, gracia **45** min, ETA + **60** min (minutos reales) |
| `/api/demo/reset`, `avanzar`, `velocidad`, `simular_silencio` | funcionan | **409** |

Lo que se mantiene: el botón *escalar*, la resolución desde el dashboard, el preflight y `/api/demo/cuota`.

---

## 1. Pasar a modo piloto (5:30)

1. **Evitar que el PC se duerma** y dejarlo enchufado. Si se suspende, se cae el piloto:
   ```powershell
   powercfg /change standby-timeout-ac 0
   powercfg /change hibernate-timeout-ac 0
   ```
2. **Bajar el código al día:**
   ```powershell
   git checkout dev
   git pull origin dev
   ```
3. **Detener uvicorn** con Ctrl+C en su ventana.
4. **Respaldar la base de la demo** (opcional, por si acaso):
   ```powershell
   .venv\Scripts\python scripts\backup_db.py --demo
   ```
5. **Editar `.env`** (agregar o cambiar estas líneas):
   ```
   MODO_PILOTO=true
   PILOTO_CONTACTOS=+569AAAAAAAA,+569BBBBBBBB
   PILOTO_LLAMAR_PESCADOR=true
   TELEFONOS_PERMITIDOS=+569AAAAAAAA,+569BBBBBBBB
   CANAL=telegram
   LLAMADAS_REALES=true
   ```
   - `PILOTO_CONTACTOS`: **solo celulares del equipo**. El primero recibe el Paquete SAR (hace de sindicato).
   - Todo número de `PILOTO_CONTACTOS` debe estar también en `TELEFONOS_PERMITIDOS`; si falta uno, el preflight marca ❌.
   - `GROQ_API_KEY` tiene que estar (ya está en el `.env`).
   - `TELEFONO_SINDICATO` y `DEMO_SPEED` se ignoran en piloto.
6. **Arrancar sin `--reload`**, para que el servidor no se reinicie si alguien toca un archivo:
   ```powershell
   .venv\Scripts\python -m uvicorn backend.main:app --port 8000
   ```
   El log debe decir: `backend listo · MODO PILOTO · DEMO_SPEED=1 · scheduler=True · base=sqlite:///.../piriguin_piloto.db`.
7. **ngrok** corriendo (`ngrok http 8000`, mismo dominio). Verificar el webhook:
   ```powershell
   .venv\Scripts\python scripts\telegram_set_webhook.py --info
   ```
   Si la URL de ngrok cambió: actualizar `PUBLIC_BASE_URL` en `.env`, reiniciar uvicorn (paso 6) y correr `.venv\Scripts\python scripts\telegram_set_webhook.py`.
8. **Equipo:** cada número de `PILOTO_CONTACTOS` abre el bot, toca `/start` y comparte su número. Respuesta esperada: «Este chat es del equipo del piloto: aquí le llegarán las alertas». Así las alertas llegan por Telegram, además de la llamada.

## 2. Verificar con el preflight

```powershell
Invoke-RestMethod http://localhost:8000/api/demo/preflight | ConvertTo-Json -Depth 4
```

Hay que ver:
- `"modo": "piloto"`, `"listo": true` y `"bloqueantes": []`.
- ✅ **Modo**: «PILOTO (Tongoy) · check-in cada 120 min, gracia 45 min, ETA + 60 min».
- ✅ **Reloj**: «Hora real: 05:3x…». Tiene que coincidir con la hora del celular.
- ✅ **Contactos del piloto**: los números del equipo, «todos en la lista blanca», «sindicato = …».
- ✅ **Transcripción de audio**: «Groq whisper-large-v3-turbo».
- ✅ **Base de datos**: `piriguin_piloto.db` · 8 caletas.
- ✅ **Credenciales ElevenLabs** y ✅ **PUBLIC_BASE_URL**.
- **Canal Telegram**: queda en ⚠️ «falta /start» hasta que se vincule el primer pescador. Es normal.

Pruebas rápidas:
```powershell
curl.exe -s http://localhost:8000/api/reloj                   # "modo":"piloto", hora real
curl.exe -s -X POST http://localhost:8000/api/demo/reset      # debe responder 409 (controles de demo bloqueados)
```

Prueba de punta a punta con el celular de alguien del equipo:
1. Escribir «salgo de Tongoy 3 millas al oeste, vamos 2, vuelvo a las 7».
2. Debe responder el zarpe con el semáforo.
3. Escribir «llegamos» para cerrar el viaje.

### Lo que hace cada pescador (6:00)

1. Abrir **@piriguin_caleta_bot** en Telegram y tocar **Iniciar** (`/start`).
2. Tocar **«📱 Compartir mi número»**. Queda inscrito con su nombre de Telegram en Caleta Tongoy.
3. Responder el nombre de su embarcación. Le llega la bienvenida:
   - avisar el zarpe con un audio o texto;
   - responder «ok» a los check-ins;
   - escribir «llegamos» al volver;
   - «Es una prueba: no reemplaza sus medidas de seguridad habituales».
   Para cambiar el nombre más adelante, incluirlo explícitamente en el mensaje, por ejemplo: «mi bote se llama La Esperanza».

### Durante el piloto

- **Dashboard:** `http://localhost:8000/`. Viajes: `curl.exe -s http://localhost:8000/api/viajes`.
- **Si hay una alerta:** el equipo recibe el aviso por Telegram y una llamada. El aviso dice quién es, qué embarcación, la zona y la última posición.
- **Si el pescador responde «ok»**, la alerta se resuelve sola.
- **Si el equipo confirma por otra vía** (radio, en persona), usar «Marcar a salvo» en el dashboard, que llama a `POST /api/viajes/{id}/resolver?motivo=...`.
- **No reiniciar el servidor sin necesidad.** Si hay que hacerlo, los datos quedan en `piriguin_piloto.db` y el reloj sigue siendo el real.

## 3. Al terminar el piloto: exportar, respaldar y volver a demo (antes de las 13:45)

1. **Confirmar que no quedan viajes abiertos.** Ninguno debe estar en `EN_MAR`, `ATRASADO`, `LLAMANDO` ni `ALERTA_*`:
   ```powershell
   Invoke-RestMethod http://localhost:8000/api/viajes | Select-Object id, estado, zona_desc
   ```
   Al volver a demo, el piloto deja de vigilar. Si queda alguien en el mar, avisarle por teléfono que la prueba terminó.
2. **Exportar.** Solo funciona desde este PC: desde afuera o vía ngrok responde 403, porque son datos de personas reales.
   ```powershell
   curl.exe -s --create-dirs http://localhost:8000/api/piloto/export -o backups\piloto_export.json
   ```
   El JSON trae caletas, pescadores, embarcaciones, viajes y eventos, sin tokens ni claves.
3. **Respaldar la base**, con `MODO_PILOTO=true` todavía en el `.env`:
   ```powershell
   .venv\Scripts\python scripts\backup_db.py
   ```
   Crea `backups\piriguin_piloto_<fecha-hora>.db`. La carpeta `backups/` no se sube a git.
4. **Volver a demo:**
   1. Ctrl+C en uvicorn.
   2. En `.env`, cambiar `MODO_PILOTO=false`. Las líneas `PILOTO_*` pueden quedar.
   3. Arrancar de nuevo:
      ```powershell
      .venv\Scripts\python -m uvicorn backend.main:app --port 8000
      ```
      El log debe decir `MODO DEMO · DEMO_SPEED=60 · ... piriguin.db`.
5. **Dejar la demo lista:**
   ```powershell
   curl.exe -s -X POST http://localhost:8000/api/demo/reset
   Invoke-RestMethod http://localhost:8000/api/demo/preflight | ConvertTo-Json -Depth 4
   ```
   Resultado esperado: `"modo": "demo"`, reloj a las 10:00 y José Contreras en Tongoy con la «Doña Rosa». Los chats de Telegram vinculados en la demo se conservan.
6. **Si un pescador del piloto escribe al bot después:** la demo no lo conoce y le pide `/start`. No se lo inscribe en el piloto ni se llama a nadie.

## Recuperación rápida

- **El preflight marca ❌ «Contactos del piloto»:** agregar esos números a `TELEFONOS_PERMITIDOS` y reiniciar.
- **El preflight marca ❌ «Reloj» en piloto:** reiniciar uvicorn. El reloj vuelve a la hora real.
- **El pescador manda audio y el bot dice «No le entendí el audio, ¿me lo puede escribir?»:** revisar ✅ «Transcripción de audio» (`GROQ_API_KEY`; las notas de voz siempre van a Groq Whisper, en demo y en piloto). Mientras tanto, que escriba.
- **Volver a un respaldo:** detener uvicorn y copiar `backups\piriguin_piloto_<fecha>.db` sobre `piriguin_piloto.db`.
