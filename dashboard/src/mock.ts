// Datos falsos con la misma forma que GET /api/viajes y /api/viajes/{id}. Se usa con VITE_USE_MOCK=true.
import type { Deriva, Estado, Evento, LatLon, Reloj, Riesgo, Sar, Viaje, ViajeDetalle } from './api'

// Igual que el backend: datetimes UTC sin zona.
const ts = (minDesdeAhora: number) => new Date(Date.now() + minDesdeAhora * 60_000).toISOString().slice(0, 19)

// Polígono aproximado (elipse) alrededor de un centro; solo para ver ZonaBusqueda.
const elipse = ([lat, lon]: LatLon, r: number): LatLon[] =>
  Array.from({ length: 16 }, (_, i) => [lat + r * Math.sin((i / 16) * 2 * Math.PI), lon + 1.6 * r * Math.cos((i / 16) * 2 * Math.PI)])

const deriva = (lat: number, lon: number): Deriva => ({
  t0: ts(-40),
  resultados: [1, 3, 6].map((h) => {
    const c: LatLon = [lat + 0.012 * h, lon - 0.006 * h]
    return { horas: h, centro: c, poligono_50: elipse(c, 0.008 * h), poligono_90: elipse(c, 0.016 * h) }
  }),
})

const base = (id: number, nombre: string, matricula: string, color: string, pescador: string): Pick<Viaje, 'embarcacion' | 'pescador'> => ({
  embarcacion: { id, nombre, matricula, eslora_m: 9 + id, color, armador_id: id },
  pescador: {
    id, nombre: pescador, telefono_e164: `+5690000000${id}`, caleta_id: 1,
    contactos_emergencia: [{ nombre: 'Familia', telefono: `+5690000010${id}`, relacion: 'esposa' }],
  },
})

function inicial(): ViajeDetalle[] {
  const v1: ViajeDetalle = {
    id: 1, embarcacion_id: 1, pescador_id: 1, tripulantes: 3,
    zona_desc: '4 millas al noroeste de Tongoy', zona_lat: -30.17, zona_lon: -71.57,
    salida_ts: ts(-180), eta_ts: ts(240), intervalo_checkin_min: 120, estado: 'EN_MAR',
    ultima_lat: -30.18, ultima_lon: -71.58, ultima_pos_ts: ts(-30), ultimo_contacto_ts: ts(-30),
    semaforo: 'verde', semaforo_razon: 'Ola máx 1.4 m; ráfagas 15 kn',
    checkin_pedido_ts: null, llamada_id: null, estado_desde_ts: ts(-180), fantasma: true, deriva: null,
    ...base(1, 'San Pedro II', 'TAL-1021', 'azul', 'Juan Pérez'),
    riesgo: { semaforo: 'verde', razon: 'Ola máx 1.4 m; ráfagas 15 kn' },
    eventos: [],
  }
  const v2: ViajeDetalle = {
    id: 2, embarcacion_id: 2, pescador_id: 2, tripulantes: 4,
    zona_desc: '8 millas al oeste de Tongoy', zona_lat: -30.21, zona_lon: -71.64,
    salida_ts: ts(-300), eta_ts: ts(60), intervalo_checkin_min: 120, estado: 'LLAMANDO',
    ultima_lat: null, ultima_lon: null, ultima_pos_ts: null, ultimo_contacto_ts: ts(-150),
    semaforo: 'amarillo', semaforo_razon: 'Ola máx 2.3 m; ráfagas 24 kn',
    checkin_pedido_ts: ts(-30), llamada_id: 'conv_mock_2', estado_desde_ts: ts(-2), fantasma: false, deriva: null,
    ...base(2, 'Doña Rosa', 'TAL-0874', 'blanco y rojo', 'Pedro Soto'),
    riesgo: { semaforo: 'amarillo', razon: 'Ola máx 2.3 m; ráfagas 24 kn' },
    eventos: [],
  }
  const v3: ViajeDetalle = {
    id: 3, embarcacion_id: 3, pescador_id: 3, tripulantes: 2,
    zona_desc: '15 millas al noroeste de Tongoy', zona_lat: -30.13, zona_lon: -71.75,
    salida_ts: ts(-420), eta_ts: ts(-60), intervalo_checkin_min: 120, estado: 'ALERTA_CALETA',
    ultima_lat: -30.14, ultima_lon: -71.73, ultima_pos_ts: ts(-40), ultimo_contacto_ts: ts(-40),
    semaforo: 'rojo', semaforo_razon: 'Ola máx 3.2 m a las 15:00; ráfagas 31 kn',
    checkin_pedido_ts: ts(-60), llamada_id: 'conv_mock_3', estado_desde_ts: ts(-5), fantasma: false,
    deriva: deriva(-30.14, -71.73),
    ...base(3, 'Estrella del Mar', 'TAL-1530', 'amarillo', 'María González'),
    riesgo: { semaforo: 'rojo', razon: 'Ola máx 3.2 m a las 15:00; ráfagas 31 kn' },
    eventos: [],
  }
  let n = 0
  const ev = (v: ViajeDetalle, min: number, tipo: string, detalle_json: Record<string, unknown>) =>
    v.eventos.push({ id: ++n, viaje_id: v.id, ts: ts(min), tipo, detalle_json } satisfies Evento)
  ev(v1, -180, 'zarpe', { zona_desc: v1.zona_desc, tripulantes: 3, eta_ts: v1.eta_ts })
  ev(v1, -30, 'checkin', { lat: -30.18, lon: -71.58, texto: 'todo bien' })
  ev(v2, -300, 'zarpe', { zona_desc: v2.zona_desc, tripulantes: 4, eta_ts: v2.eta_ts })
  ev(v2, -30, 'recordatorio', { texto: '¿Todo bien a bordo? Responde "ok".' })
  ev(v2, -17, 'cambio_estado', { de: 'EN_MAR', a: 'ATRASADO', motivo: 'check-in sin respuesta' })
  ev(v2, -2, 'cambio_estado', { de: 'ATRASADO', a: 'LLAMANDO', motivo: 'sin respuesta al recordatorio' })
  ev(v2, -2, 'llamada', { modo: 'pescador', llamada_id: 'conv_mock_2' })
  ev(v3, -420, 'zarpe', { zona_desc: v3.zona_desc, tripulantes: 2, eta_ts: v3.eta_ts })
  ev(v3, -40, 'checkin', { lat: -30.14, lon: -71.73, texto: 'subiendo la mar' })
  ev(v3, -20, 'cambio_estado', { de: 'EN_MAR', a: 'ATRASADO', motivo: 'check-in sin respuesta' })
  ev(v3, -10, 'cambio_estado', { de: 'ATRASADO', a: 'LLAMANDO', motivo: 'sin respuesta al recordatorio' })
  ev(v3, -5, 'cambio_estado', { de: 'LLAMANDO', a: 'ALERTA_CALETA', motivo: 'no contestó' })
  ev(v3, -5, 'alerta_contactos', { texto: 'Estrella del Mar sin contacto desde las 14:20.' })
  ev(v3, -5, 'deriva', { lat: -30.14, lon: -71.73, t0: ts(-40) })
  ev(v3, -4, 'aviso_botes_cercanos', {
    radio_mn: 10, motivo_alerta: 'silencio', canal: 'telegram', origen: { lat: -30.14, lon: -71.73, posicion: 'checkin' },
    cercanos: [
      { viaje_id: 2, embarcacion: 'Doña Rosa', pescador: 'Juan Soto', distancia_mn: 6.1, lat: -30.21, lon: -71.64, fantasma: false, avisado: true },
      { viaje_id: 1, embarcacion: 'San Pedro II', pescador: 'Pedro Rojas', distancia_mn: 8.2, lat: -30.18, lon: -71.58, fantasma: true, avisado: false, motivo: 'viaje fantasma (solo mapa)' },
    ],
    avisados: [{ viaje_id: 2, pescador: 'Juan Soto', canal: 'telegram', estado: 'simulado' }],
  })
  return [v1, v2, v3]
}

let viajes = inicial()
const sinEventos = ({ eventos: _e, riesgo: _r, ...v }: ViajeDetalle): Viaje => v

export const getViajes = async (): Promise<Viaje[]> => viajes.map(sinEventos)
export const getViaje = async (id: number): Promise<ViajeDetalle> => {
  const v = viajes.find((x) => x.id === id)
  if (!v) throw new Error('404 Viaje no encontrado')
  return structuredClone(v)
}
export const getReloj = async (): Promise<Reloj> => ({ ahora: new Date().toISOString(), demo_speed: 1 })
export const reset = async () => { viajes = inicial(); return { ok: true } }
// ponytail: el mock solo cambia el estado; la máquina de estados real está en el backend.
export const setEstado = async (id: number, estado: Estado) => {
  const v = viajes.find((x) => x.id === id)
  if (v) {
    v.eventos.push({ id: Date.now(), viaje_id: id, ts: ts(0), tipo: 'cambio_estado', detalle_json: { de: v.estado, a: estado, motivo: 'demo (mock)' } })
    v.estado = estado
  }
  return { ok: true }
}
export const resolver = async (id: number, motivo: string) => {
  const v = viajes.find((x) => x.id === id)
  if (!v) return { ok: true }
  const r = { ts: ts(0), motivo: `Resuelta por la caleta: ${motivo}`, origen: 'caleta' as const, desde: v.estado, avisos: [] }
  await setEstado(id, 'EN_MAR')
  v.eventos.push({ id: Date.now() + 1, viaje_id: id, ts: r.ts, tipo: 'alerta_resuelta', detalle_json: r })
  v.alerta_resuelta = r
  return { ok: true, estado: 'EN_MAR', alerta_resuelta: r }
}

export const getSar = async (id: number): Promise<Sar> => {
  const v = await getViaje(id)
  const e = v.embarcacion!
  const u = { lat: v.ultima_lat ?? v.zona_lat, lon: v.ultima_lon ?? v.zona_lon, ts: v.ultima_pos_ts, fuente: v.ultima_lat != null ? 'informada' : 'zona declarada (sin posición informada)' }
  return {
    producto: 'Pirigüín', viaje_id: v.id, estado: v.estado, generado: ts(0),
    embarcacion: { nombre: e.nombre, matricula: e.matricula, eslora_m: e.eslora_m, color: e.color },
    tripulantes: v.tripulantes,
    patron: v.pescador && { nombre: v.pescador.nombre, telefono: v.pescador.telefono_e164 },
    caleta: { nombre: 'Caleta Tongoy', capitania: 'Coquimbo', lat: -30.2563, lon: -71.4993 },
    zarpe: v.salida_ts, eta: v.eta_ts,
    zona_declarada: { descripcion: v.zona_desc, lat: v.zona_lat, lon: v.zona_lon },
    ultima_posicion: u, ultimo_contacto: v.ultimo_contacto_ts,
    checkins: v.eventos.filter((x) => x.tipo === 'checkin').map((x) => ({ ts: x.ts, lat: null, lon: null, texto: String(x.detalle_json.texto ?? '') })),
    riesgo: v.riesgo, deriva: v.deriva, contactos: v.pescador?.contactos_emergencia ?? [],
    texto: `PAQUETE SAR — Pirigüín (MOCK). Viaje ${v.id}, estado ${v.estado}.\nEmbarcación «${e.nombre}», matrícula ${e.matricula}, color ${e.color}.\nA bordo: ${v.tripulantes} personas. Patrón: ${v.pescador?.nombre}.\nZona declarada: ${v.zona_desc}.`,
  }
}

export const getRiesgo = async (): Promise<Riesgo> => ({
  semaforo: 'rojo', razon: 'Ola máx 3.2 m; ráfagas 31 kn', max_ola_m: 3.2, max_rafaga_kn: 31, hora_peor: '15:00',
  serie: [0, 1, 2, 3, 4, 5, 6].map((h) => ({ ts: ts(h * 60), ola_m: 2.4 + h * 0.13, viento_kn: 18 + h, rafaga_kn: 24 + h })),
})
