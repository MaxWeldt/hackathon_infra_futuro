// Contrato 8.5 (y modelo 8.1). Los campos extra (embarcacion, pescador, deriva...) vienen de backend/routers/api.py.
import * as mock from './mock'

export type Estado = 'PLANIFICADO' | 'EN_MAR' | 'ATRASADO' | 'LLAMANDO' | 'ALERTA_CALETA' | 'ALERTA_SAR' | 'REGRESADO'
export const ESTADOS: Estado[] = ['PLANIFICADO', 'EN_MAR', 'ATRASADO', 'LLAMANDO', 'ALERTA_CALETA', 'ALERTA_SAR', 'REGRESADO']

export type LatLon = [number, number]
export interface Deriva {
  t0: string
  resultados: { horas: number; centro: LatLon; poligono_50: LatLon[]; poligono_90: LatLon[] }[]
}

export interface Embarcacion { id: number; nombre: string; matricula: string; eslora_m: number; color: string; armador_id: number }
export interface Pescador { id: number; nombre: string; telefono_e164: string; caleta_id: number; contactos_emergencia: { nombre: string; telefono: string; relacion: string }[] }
/** Última resolución (backend: viajes.resolver_alerta). motivo ya viene redactado: "José respondió OK por Telegram 01:25" */
export interface AlertaResuelta { ts: string | null; motivo: string | null; origen: 'mensaje' | 'llamada' | 'caleta' | null; desde: string | null; avisos: unknown[] }
export interface Evento { id: number; viaje_id: number; ts: string; tipo: string; detalle_json: Record<string, unknown> }

export interface Viaje {
  id: number
  embarcacion_id: number
  pescador_id: number
  tripulantes: number
  zona_desc: string
  zona_lat: number
  zona_lon: number
  salida_ts: string
  eta_ts: string
  intervalo_checkin_min: number
  estado: Estado
  ultima_lat: number | null
  ultima_lon: number | null
  ultima_pos_ts: string | null
  ultimo_contacto_ts: string | null
  semaforo: 'verde' | 'amarillo' | 'rojo' | null
  semaforo_razon: string | null
  // extras del backend
  checkin_pedido_ts: string | null
  llamada_id: string | null
  estado_desde_ts: string | null
  fantasma: boolean
  alerta_resuelta?: AlertaResuelta | null
  deriva: Deriva | null
  embarcacion: Embarcacion | null
  pescador: Pescador | null
}
export interface ViajeDetalle extends Viaje {
  eventos: Evento[]
  riesgo: { semaforo: string | null; razon: string | null }
}
// modo: 'demo' | 'piloto' (backend config.MODO, en /api/reloj)
export interface Reloj { ahora: string; demo_speed: number; modo?: string; piloto?: boolean }

// GET /api/riesgo (contrato 8.3). La serie trae horas locales sin zona.
export interface Riesgo {
  semaforo: string
  razon: string
  max_ola_m: number | null
  max_rafaga_kn: number | null
  hora_peor: string | null
  serie: { ts: string; ola_m: number | null; viento_kn: number | null; rafaga_kn: number | null }[]
}

// GET /api/viajes/{id}/sar (backend/servicios/sar.py). Horas en ISO con zona de Chile.
export interface Sar {
  producto: string
  viaje_id: number
  estado: Estado
  generado: string
  embarcacion: { nombre: string | null; matricula: string | null; eslora_m: number | null; color: string | null }
  tripulantes: number
  patron: { nombre: string; telefono: string } | null
  caleta: { nombre: string; capitania: string; lat: number; lon: number } | null
  zarpe: string
  eta: string
  zona_declarada: { descripcion: string; lat: number; lon: number }
  ultima_posicion: { lat: number; lon: number; ts: string | null; fuente: string }
  ultimo_contacto: string | null
  checkins: { ts: string; lat: number | null; lon: number | null; texto: string }[]
  riesgo: { semaforo: string | null; razon: string | null }
  deriva: Deriva | null
  contactos: { nombre: string; telefono: string; relacion: string }[]
  texto: string
}

// VITE_API_BASE (nombre que usa Lucas) o VITE_API_URL; sin '/' final. Sin definir: en `npm run dev`, el backend en
// localhost:8000; en el build, el MISMO origen que la página (el backend sirve el dashboard: localhost o el link de
// ngrok). Antes el build caía a localhost:8000 y, por ngrok, el navegador del visitante buscaba la API en su propio PC.
const BASE = (import.meta.env.VITE_API_BASE ?? import.meta.env.VITE_API_URL ?? (import.meta.env.DEV ? 'http://localhost:8000' : '')).replace(/\/$/, '')
// Plan B en vivo: abrir /?mock=1 pasa al mock sin reiniciar nada
export const USE_MOCK = import.meta.env.VITE_USE_MOCK === 'true' || new URLSearchParams(location.search).has('mock')

async function req<T>(method: 'GET' | 'POST', path: string): Promise<T> {
  // Sin este header, ngrok gratis responde una página HTML de advertencia en vez del JSON
  // timeout: si ngrok se cuelga, la consulta falla y aparece 'sin conexión' en vez de esperar para siempre
  const r = await fetch(BASE + path, { method, headers: { 'ngrok-skip-browser-warning': 'true' }, signal: AbortSignal.timeout(4000) })
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`)
  return r.json()
}

export const getViajes = () => (USE_MOCK ? mock.getViajes() : req<Viaje[]>('GET', '/api/viajes'))
export const getViaje = (id: number) => (USE_MOCK ? mock.getViaje(id) : req<ViajeDetalle>('GET', `/api/viajes/${id}`))
export const getSar = (id: number) => (USE_MOCK ? mock.getSar(id) : req<Sar>('GET', `/api/viajes/${id}/sar`))
export const getRiesgo = (lat: number, lon: number, desde: string, hasta: string) =>
  USE_MOCK ? mock.getRiesgo() : req<Riesgo>('GET', `/api/riesgo?lat=${lat}&lon=${lon}&desde=${encodeURIComponent(desde)}&hasta=${encodeURIComponent(hasta)}`)
export const getReloj = () => (USE_MOCK ? mock.getReloj() : req<Reloj>('GET', '/api/reloj'))
export const esPiloto = (x: { modo?: string; piloto?: boolean } | null | undefined) =>
  !!x && (x.piloto === true || x.modo?.toLowerCase() === 'piloto') || new URLSearchParams(location.search).has('piloto')
export const postReset = () => (USE_MOCK ? mock.reset() : req('POST', '/api/demo/reset'))
export const postSimularSilencio = (id: number) => (USE_MOCK ? mock.setEstado(id, 'ATRASADO') : req('POST', `/api/demo/simular_silencio/${id}`))
export const postEscalar = (id: number) => (USE_MOCK ? mock.setEstado(id, 'ALERTA_SAR') : req('POST', `/api/demo/escalar/${id}`))
export const postResolver = (id: number, motivo: string) =>
  USE_MOCK ? mock.resolver(id, motivo) : req('POST', `/api/viajes/${id}/resolver?motivo=${encodeURIComponent(motivo)}`)

// SQLite devuelve datetimes sin zona: son UTC.
export const parseTs = (s: string) => new Date(/[zZ]|[+-]\d\d:\d\d$/.test(s) ? s : s + 'Z')
export const hora = (s: string | null | undefined, seg = false) =>
  s ? parseTs(s).toLocaleTimeString('es-CL', { timeZone: 'America/Santiago', hourCycle: 'h23', hour: '2-digit', minute: '2-digit', second: seg ? '2-digit' : undefined }) : '—'
