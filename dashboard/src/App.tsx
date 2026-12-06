import { useCallback, useEffect, useState } from 'react'
import { Circle, CircleMarker, MapContainer, TileLayer, Tooltip, ZoomControl, useMap } from 'react-leaflet'
import 'leaflet/dist/leaflet.css'
import * as api from './api'
import type { Deriva, Estado, Evento, Reloj, Viaje, ViajeDetalle } from './api'
import ZonaBusqueda, { PASO_MS, indicePaso } from './ZonaBusqueda'
import iconoMarca from './assets/piriguin-icono-oscuro.svg'
import Icono from './components/Icono'
import { CALETA } from './geo'
import CapaParticulas, { LIMITES, ZOOM_MIN, type TipoCapa } from './CapaParticulas'
import Piloto from './Piloto'

// Leaflet pinta SVG con atributos (no acepta var()): se leen las variables de index.css una vez.
const css = (v: string) => getComputedStyle(document.documentElement).getPropertyValue(v).trim()
const C = { verde: css('--verde'), amarillo: css('--amarillo'), rojo: css('--rojo'), gris: css('--gris'), azul: css('--azul'), texto: css('--texto'), naranjo: css('--naranjo') }

const ESTILO: Record<Estado, { color: string; clase?: string; label: string }> = {
  PLANIFICADO: { color: C.azul, label: 'Planificado' },
  EN_MAR: { color: C.verde, label: 'En mar' },
  ATRASADO: { color: C.amarillo, clase: 'pulso', label: 'Atrasado' },
  LLAMANDO: { color: C.amarillo, clase: 'pulso', label: 'Llamando' },
  ALERTA_CALETA: { color: C.rojo, clase: 'parpadeo', label: 'Alerta caleta' },
  ALERTA_SAR: { color: C.rojo, clase: 'parpadeo', label: 'Alerta SAR' },
  REGRESADO: { color: C.gris, label: 'Regresó' },
}
const SEMAFORO = { verde: C.verde, amarillo: C.amarillo, rojo: C.rojo }
const enAlerta = (v: Viaje) => v.estado === 'ALERTA_CALETA' || v.estado === 'ALERTA_SAR'
// Controles que cambian datos (demo, "Resolver alerta"): solo con la página abierta en el propio PC. Por el link
// público (ngrok) se ocultan; el backend igual los rechaza con 403 (backend/seguridad.py).
const LOCAL = ['localhost', '127.0.0.1', '[::1]'].includes(location.hostname)
// estados en que el viaje está "en problemas": muestran "Resolver alerta" (solo en el PC local)
const PENDIENTE: Estado[] = ['ATRASADO', 'LLAMANDO', 'ALERTA_CALETA', 'ALERTA_SAR']

/** Más nuevos primero; con una alerta recién resuelta, ese evento va arriba de todo */
function eventosOrden(v: ViajeDetalle, fijarResuelta: boolean) {
  const evs = [...v.eventos].reverse()
  const i = fijarResuelta ? evs.findIndex((e) => e.tipo === 'alerta_resuelta') : -1
  return i > 0 ? [evs[i], ...evs.slice(0, i), ...evs.slice(i + 1)] : evs
}
/** "2 h 10 min" / "25 min" */
function duracion(ms: number) {
  const m = Math.max(0, Math.round(ms / 60_000))
  return m >= 60 ? `${Math.floor(m / 60)} h ${m % 60} min` : `${m} min`
}
// Orden de la pizarra: primero lo que necesita atención
const ORDEN: Record<Estado, number> = { ALERTA_SAR: 0, ALERTA_CALETA: 1, LLAMANDO: 2, ATRASADO: 3, EN_MAR: 4, PLANIFICADO: 5, REGRESADO: 6 }

/** Aviso a botes cercanos (backend: viajes.avisar_botes_cercanos) */
type AvisoBotes = { radio_mn: number; origen?: { lat: number; lon: number }; cercanos: { viaje_id: number; lat: number; lon: number; distancia_mn: number; avisado: boolean; embarcacion?: string }[]; avisados: unknown[] }
const avisoBotes = (v: ViajeDetalle): AvisoBotes | null => {
  const e = [...v.eventos].reverse().find((x) => x.tipo === 'aviso_botes_cercanos')
  return e ? (e.detalle_json as unknown as AvisoBotes) : null
}
const textoAvisados = (a: AvisoBotes) => {
  const n = a.avisados?.length ?? 0
  return n === 1 ? '1 embarcación cercana alertada' : `${n} embarcaciones cercanas alertadas`
}
const RECIENTE_MS = 30 * 60_000 // aviso verde: resoluciones de los últimos 30 min (hora simulada)
const nombre = (v: Viaje) => v.embarcacion?.nombre ?? `Viaje ${v.id}`

// Nombre legible de cada tipo de evento del backend (si llega uno nuevo, se muestra con espacios)
const TIPO_EVENTO: Record<string, string> = {
  zarpe: 'Zarpe', checkin: 'Check-in', recordatorio: 'Recordatorio', llamada: 'Llamada',
  resultado_llamada: 'Resultado de llamada', cambio_estado: 'Cambio de estado', alerta_contactos: 'Aviso a contactos',
  emergencia: 'Emergencia', deriva: 'Zona de búsqueda calculada', alerta_resuelta: 'Alerta resuelta',
  aviso_botes_cercanos: 'Aviso a botes cercanos',
}
const tipoEvento = (t: string) => TIPO_EVENTO[t] ?? t.replaceAll('_', ' ')
const etiquetaEstado = (s: string) => ESTILO[s as Estado]?.label ?? s

function resumen(e: Evento) {
  const d = e.detalle_json as Record<string, string>
  if (e.tipo === 'cambio_estado') return `${etiquetaEstado(d.de)} → ${etiquetaEstado(d.a)}${d.motivo ? ` · ${d.motivo}` : ''}`
  if (e.tipo === 'alerta_resuelta') return d.motivo ?? ''
  if (e.tipo === 'aviso_botes_cercanos') return textoAvisados(e.detalle_json as unknown as AvisoBotes)
  if (e.tipo === 'resultado_llamada') {
    const quien = d.modo === 'familia' ? 'Familia' : 'Pescador'
    return `${quien} ${d.contesto ? 'contestó' : 'no contestó'}${d.detalle ? `: ${d.detalle}` : ''}`
  }
  return d.texto ?? d.zona_desc ?? d.detalle ?? ''
}

// Tras la intro del globo: vuelo suave hasta la caleta
function Vuelo({ activo }: { activo: boolean }) {
  const map = useMap()
  useEffect(() => {
    if (activo) map.flyTo(VISTA.centro, VISTA.zoom, { duration: 2 })
  }, [activo, map])
  return null
}

// El mapa cambia de alto cuando aparece o se va la franja de alertas: Leaflet solo escucha la ventana
function Redimensionar() {
  const map = useMap()
  useEffect(() => {
    const o = new ResizeObserver(() => map.invalidateSize())
    o.observe(map.getContainer())
    return () => o.disconnect()
  }, [map])
  return null
}

type Inicio = { centro: [number, number]; zoom: number }
// Bahía de Tongoy y ~15 mn mar adentro hacia el oeste/noroeste
const VISTA: Inicio = { centro: [-30.2, -71.66], zoom: 11 }
const INICIO = VISTA

export default function App({ inicio = INICIO, volar = false }: { inicio?: Inicio; volar?: boolean }) {
  const [viajes, setViajes] = useState<Viaje[]>([])
  const [reloj, setReloj] = useState<Reloj | null>(null)
  const [selId, setSelId] = useState<number | null>(null)
  const [detalle, setDetalle] = useState<ViajeDetalle | null>(null)
  const [offline, setOffline] = useState(false)
  const [demo, setDemo] = useState(false)
  const [cerradas, setCerradas] = useState<string[]>([]) // franjas verdes cerradas con ✕ ("id|ts")
  const [derivas, setDerivas] = useState<Record<number, Deriva>>({}) // última zona vista en alerta (para desvanecerla al resolver)
  const [msg, setMsg] = useState('')
  const [todosEventos, setTodosEventos] = useState(false)
  const [capa, setCapa] = useState<TipoCapa>('viento')
  // Menú de capas (abajo a la derecha): qué se dibuja sobre el mapa
  const [verNombres, setVerNombres] = useState(true)
  const [verLeyenda, setVerLeyenda] = useState(false) // apagada por defecto: al prenderla, la pizarra se achica
  const [verHoras, setVerHoras] = useState(true)
  const [verPizarra, setVerPizarra] = useState(true)
  const [menuEtiquetas, setMenuEtiquetas] = useState(true) // menú lateral con nombres bajo los íconos
  const [ajustes, setAjustes] = useState(false)
  const [verPiloto, setVerPiloto] = useState(false) // overlay del piloto real (pitch): botón o tecla P
  const [avisos, setAvisos] = useState<Record<number, AvisoBotes>>({}) // aviso a botes cercanos de cada alerta
  const [tick, setTick] = useState(0) // paso de la animación de deriva (compartido con la leyenda)

  useEffect(() => {
    const t = setInterval(() => setTick((x) => x + 1), PASO_MS)
    return () => clearInterval(t)
  }, [])

  const refrescar = useCallback(async () => {
    try {
      const [v, r] = await Promise.all([api.getViajes(), api.getReloj()])
      setViajes(v)
      setReloj(r)
      const vistas = v.filter((x) => enAlerta(x) && x.deriva?.resultados.length)
      if (vistas.length) setDerivas((d) => ({ ...d, ...Object.fromEntries(vistas.map((x) => [x.id, x.deriva!])) }))
      // ponytail: un GET de detalle por alerta activa para el aviso a botes cercanos (pocas alertas a la vez)
      Promise.all(v.filter(enAlerta).map((x) => api.getViaje(x.id).then((d) => [x.id, avisoBotes(d)] as const).catch(() => null)))
        .then((rs) => setAvisos(Object.fromEntries(rs.filter((r): r is readonly [number, AvisoBotes] => !!r?.[1]))))
      setOffline(false)
    } catch {
      setOffline(true) // se mantienen los últimos datos
      return
    }
    // El detalle va aparte: si falla, no congela el mapa
    if (selId == null) return setDetalle(null)
    try {
      setDetalle(await api.getViaje(selId))
    } catch (e) {
      if (e instanceof Error && e.message.startsWith('404')) setSelId(null) // el viaje ya no existe (p. ej. tras Reset)
    }
  }, [selId])

  // Polling cada 2 s sin encimar consultas: la siguiente parte cuando termina la anterior
  useEffect(() => {
    let vivo = true
    let t: ReturnType<typeof setTimeout>
    const ciclo = async () => {
      await refrescar()
      if (vivo) t = setTimeout(ciclo, 2000)
    }
    ciclo()
    return () => {
      vivo = false
      clearTimeout(t)
    }
  }, [refrescar])

  useEffect(() => {
    const k = (e: KeyboardEvent) => LOCAL && e.key.toLowerCase() === 'd' && !e.ctrlKey && !e.metaKey && setDemo((x) => !x)
    window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  }, [])

  const accion = async (f: () => Promise<unknown>) => {
    try {
      await f()
      setMsg('')
    } catch (e) {
      setMsg(String(e instanceof Error ? e.message : e))
    }
    refrescar()
  }

  const resolver = (v: Viaje) => {
    const motivo = prompt(`¿Por qué ${nombre(v)} está a salvo? (p. ej. "lo vieron por radio")`)?.trim()
    if (!motivo) return
    accion(async () => {
      try {
        await api.postResolver(v.id, motivo)
      } catch (e) {
        if (e instanceof Error && e.message.startsWith('409')) throw new Error('Esa alerta ya estaba resuelta')
        throw e
      }
    })
  }

  const sel = detalle?.id === selId ? detalle : null
  const alertas = viajes.filter(enAlerta)
  // piloto en vivo: sin botones de demo y con la hora real
  const piloto = api.esPiloto(reloj)
  // ponytail: etiquetas arriba/abajo alternadas por longitud para que botes vecinos no se tapen; colisión real si hay >10 botes juntos
  const lado = new Map([...viajes].sort((a, b) => (a.ultima_lon ?? a.zona_lon) - (b.ultima_lon ?? b.zona_lon)).map((v, i) => [v.id, i % 2 === 0]))
  const resueltas = viajes.filter((v) => {
    const r = v.alerta_resuelta
    return reloj && r?.ts && !PENDIENTE.includes(v.estado) && !cerradas.includes(`${v.id}|${r.ts}`)
      && api.parseTs(reloj.ahora).getTime() - api.parseTs(r.ts).getTime() < RECIENTE_MS
  })
  const esResuelta = new Set(resueltas.map((v) => v.id))
  const derivaLeyenda = alertas.find((v) => v.deriva?.resultados.length)?.deriva

  const ahora = reloj ? api.parseTs(reloj.ahora).getTime() : null
  const enMar = viajes.filter((v) => v.estado !== 'PLANIFICADO' && v.estado !== 'REGRESADO').length
  const pizarra = [...viajes].sort((a, b) => ORDEN[a.estado] - ORDEN[b.estado])
  const fecha = reloj ? api.parseTs(reloj.ahora).toLocaleDateString('es-CL', { timeZone: 'America/Santiago', weekday: 'long', day: 'numeric', month: 'long' }) : ''
  const horaReal = piloto || reloj?.demo_speed === 1
  const cercanosIds = new Set(Object.values(avisos).flatMap((a) => a.cercanos.map((c) => c.viaje_id)))

  /** Línea de estado de la pizarra: qué pasa con el bote, en palabras */
  const lineaEstado = (v: Viaje): { texto: string; tono: 'rojo' | 'amarillo' | 'suave' } => {
    const desde = (ts: string | null | undefined) => (ahora && ts ? duracion(ahora - api.parseTs(ts).getTime()) : '—')
    switch (v.estado) {
      case 'ALERTA_SAR': case 'ALERTA_CALETA': return { texto: `Sin contacto hace ${desde(v.ultimo_contacto_ts ?? v.ultima_pos_ts)}`, tono: 'rojo' }
      case 'LLAMANDO': return { texto: 'Llamando al patrón', tono: 'amarillo' }
      case 'ATRASADO': return { texto: `Atrasado · sin respuesta desde ${api.hora(v.ultimo_contacto_ts)}`, tono: 'amarillo' }
      case 'REGRESADO': return { texto: `En tierra desde ${api.hora(v.estado_desde_ts)}`, tono: 'suave' }
      case 'PLANIFICADO': return { texto: `Zarpa ${api.hora(v.salida_ts)}`, tono: 'suave' }
      default: return { texto: v.ultimo_contacto_ts ? `Respondió ${api.hora(v.ultimo_contacto_ts)}` : 'En el mar', tono: 'suave' }
    }
  }
  const vuelta = (v: Viaje) => (v.estado === 'REGRESADO' || !v.eta_ts ? '' : `${ahora && api.parseTs(v.eta_ts).getTime() < ahora ? 'Volvía' : 'Vuelve'} ${api.hora(v.eta_ts)}`)

  return (
    <div className={`app ${menuEtiquetas ? '' : 'menu-compacto'}`}>
      <nav className="riel" aria-label="Menú principal">
        <img className="riel-marca" src={iconoMarca} alt="Pirigüín" width={40} height={40} />
        <button className={`riel-item ${selId == null ? 'activo' : ''}`} onClick={() => { setSelId(null); setVerPizarra(true) }}>
          <Icono nombre="mar" size={22} /><span>Mar</span>
        </button>
        <button className="riel-item" disabled={!alertas.length} onClick={() => alertas[0] && setSelId(alertas[0].id)}>
          <Icono nombre="alerta" size={22} /><span>Alertas</span>
          {alertas.length > 0 && <b className="riel-insignia" aria-label={`${alertas.length} alertas`}>{alertas.length}</b>}
        </button>
        <div className="riel-ajustes">
          <button className={`riel-item ${ajustes ? 'activo' : ''}`} aria-expanded={ajustes} onClick={() => setAjustes((x) => !x)}>
            <Icono nombre="ajustes" size={22} /><span>Ajustes</span>
          </button>
          {ajustes && (
            <div className="ajustes-panel" role="dialog" aria-label="Ajustes">
              <b>Paneles</b>
              <label><input type="checkbox" checked={verPizarra} onChange={(e) => setVerPizarra(e.target.checked)} />Pizarra de zarpe</label>
              <label><input type="checkbox" checked={menuEtiquetas} onChange={(e) => setMenuEtiquetas(e.target.checked)} />Nombres en el menú</label>
              <b>Mapa</b>
              <label><input type="checkbox" checked={verNombres} onChange={(e) => setVerNombres(e.target.checked)} />Nombres de los botes</label>
              <label><input type="checkbox" checked={verLeyenda} onChange={(e) => setVerLeyenda(e.target.checked)} />Leyenda de la zona de búsqueda</label>
              <label><input type="checkbox" checked={verHoras} onChange={(e) => setVerHoras(e.target.checked)} />Horas sobre la zona</label>
            </div>
          )}
        </div>
        <button className={`riel-item ${verPiloto ? 'activo' : ''}`} aria-keyshortcuts="P" title="Piloto real en Caleta Tongoy (P)"
          onClick={() => { setAjustes(false); setVerPiloto(true) }}>
          <Icono nombre="camara" size={22} /><span>Piloto</span>
        </button>
      </nav>
      <Piloto abierto={verPiloto} onCambiar={setVerPiloto} />

      <main className="mapa-wrap">
        <MapContainer center={inicio.centro} zoom={inicio.zoom} minZoom={ZOOM_MIN} maxBounds={LIMITES} maxBoundsViscosity={1} zoomControl={false} className="mapa">
          <Vuelo activo={volar} />
          <Redimensionar />
          <ZoomControl position="bottomleft" />
          <CapaParticulas tipo={capa} />
          {/* ponytail: OSM sin key, oscurecido con CSS (.tiles-oscuras); Carto ahora pide API key */}
          <TileLayer
            url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
            attribution="&copy; OpenStreetMap · Datos: Open-Meteo"
            className="tiles-oscuras"
          />
          {/* aviso a botes cercanos: radio alrededor de la última posición */}
          {alertas.map((v) => {
            const a = avisos[v.id]
            const c = a?.origen ?? (v.ultima_lat != null ? { lat: v.ultima_lat, lon: v.ultima_lon! } : null)
            return a && c && <Circle key={`r${v.id}`} center={[c.lat, c.lon]} radius={a.radio_mn * 1852} interactive={false}
              pathOptions={{ color: C.naranjo, weight: 1.5, dashArray: '6 8', fillColor: C.naranjo, fillOpacity: 0.04 }} />
          })}
          {alertas.map((v) => v.deriva && <ZonaBusqueda key={`z${v.id}`} deriva_json={v.deriva} tick={tick} etiqueta={v.id === selId} horas={verHoras} />)}
          {/* alerta recién resuelta: la zona se desvanece (1,5 s) */}
          {resueltas.map((v) => derivas[v.id] && <ZonaBusqueda key={`zs${v.id}`} deriva_json={derivas[v.id]} tick={0} saliendo />)}
          {/* última posición conocida (alertas): punto blanco fijo con la hora, el bote parpadea encima */}
          {alertas.map((v) => (
            <CircleMarker
              key={`u${v.id}`}
              center={[v.ultima_lat ?? v.zona_lat, v.ultima_lon ?? v.zona_lon]}
              radius={4}
              pathOptions={{ color: '#fff', fillColor: '#fff', fillOpacity: 1, weight: 1 }}
            >
              {v.id === selId && (
                <Tooltip permanent direction="bottom" offset={[0, 14]} className="etiqueta etiqueta-chica">
                  {v.ultima_lat != null ? 'Última posición' : 'Zona declarada'} · {api.hora(v.ultima_pos_ts ?? v.ultimo_contacto_ts)}
                </Tooltip>
              )}
            </CircleMarker>
          ))}
          {/* botes dentro del radio del aviso: anillo naranjo */}
          {viajes.filter((v) => cercanosIds.has(v.id)).map((v) => (
            <CircleMarker key={`c${v.id}`} center={[v.ultima_lat ?? v.zona_lat, v.ultima_lon ?? v.zona_lon]} radius={19} interactive={false}
              pathOptions={{ color: C.naranjo, weight: 2.5, fillOpacity: 0 }} />
          ))}
          {viajes.map((v) => {
            const e = ESTILO[v.estado]
            return (
              <CircleMarker
                key={`${v.id}-${v.estado}-${v.id === selId}-${verNombres}`} // remonta al cambiar estado o capa: className/permanent no se actualizan solos
                center={[v.ultima_lat ?? v.zona_lat, v.ultima_lon ?? v.zona_lon]}
                radius={v.id === selId ? 16 : 12}
                pathOptions={{ color: v.id === selId ? '#fff' : e.color, fillColor: e.color, fillOpacity: 0.9, weight: 3, className: esResuelta.has(v.id) ? 'pulso-ok' : e.clase }}
                eventHandlers={{ click: () => setSelId(v.id) }}
              >
                {/* nombres apagados: el seleccionado sigue rotulado y el resto aparece al pasar el mouse */}
                <Tooltip direction={lado.get(v.id) ? 'top' : 'bottom'} offset={[0, lado.get(v.id) ? -12 : 12]} permanent={verNombres || v.id === selId} className="etiqueta">
                  {nombre(v)}
                </Tooltip>
              </CircleMarker>
            )
          })}
        </MapContainer>

        {/* Título de la caleta (arriba a la izquierda) */}
        <div className="titulo-caleta">
          <h1>Caleta {CALETA.nombre}</h1>
          <p>
            <span className="capitalizar">{fecha}</span>{reloj && <>, <b className="hora">{api.hora(reloj.ahora)}</b></>}
            {reloj && !horaReal && <> (hora simulada)</>} · {enMar === 1 ? '1 bote' : `${enMar} botes`} en el mar
          </p>
          {(piloto || api.USE_MOCK || offline) && (
            <div className="etiquetas">
              {piloto && <span className="tag tag-piloto"><Icono nombre="senal" size={16} />Piloto en vivo · {CALETA.nombre}</span>}
              {api.USE_MOCK && <span className="tag">Datos de prueba</span>}
              {offline && <span className="tag tag-error"><Icono nombre="sinConexion" size={16} />Sin conexión</span>}
            </div>
          )}
        </div>

        <div className="selector-capa" role="group" aria-label="Partículas en el mapa">
          {(['viento', 'corriente'] as const).map((t) => (
            <button key={t} className={capa === t ? 'activo' : ''} aria-pressed={capa === t} onClick={() => setCapa(t)}>
              <Icono nombre={t} size={16} />{t === 'viento' ? 'Viento' : 'Corriente'}
            </button>
          ))}
        </div>

        {/* Columna derecha: avisos arriba, pizarra (se achica si hace falta) y leyenda abajo */}
        <div className="columna-der">
            {/* Avisos: alertas primero (prioridad), resoluciones debajo */}
            {(alertas.length > 0 || resueltas.length > 0) && (
              <div className="avisos" aria-live="polite">
                {alertas.map((v) => (
                  <div key={v.id} className={`aviso aviso-alerta ${v.id === selId ? 'sel' : ''}`} role="alert">
                    <span className="aviso-globo"><Icono nombre="globoAlerta" size={26} /></span>
                    <div className="aviso-texto">
                      <b className="aviso-titulo">{ESTILO[v.estado].label}</b>
                      <span>{nombre(v)} · sin contacto desde {api.hora(v.ultimo_contacto_ts ?? v.ultima_pos_ts)}</span>
                      {avisos[v.id] && <span className="aviso-cercanos">{textoAvisados(avisos[v.id])}</span>}
                    </div>
                    <button className="btn btn-alerta btn-chico" onClick={() => setSelId(v.id)}>Ver detalle</button>
                  </div>
                ))}
                {resueltas.map((v) => (
                  <div key={`r${v.id}`} className="aviso aviso-ok" role="status">
                    <span className="aviso-globo"><Icono nombre="globoOk" size={26} /></span>
                    <div className="aviso-texto">
                      <b className="aviso-titulo">Alerta resuelta</b>
                      <span>{nombre(v)} a salvo · {v.alerta_resuelta!.motivo}</span>
                    </div>
                    <button className="btn btn-sec btn-chico" onClick={() => setSelId(v.id)}>Ver detalle</button>
                    <button className="btn-icono" aria-label="Cerrar aviso" onClick={() => setCerradas((c) => [...c, `${v.id}|${v.alerta_resuelta!.ts}`])}><Icono nombre="cerrar" /></button>
                  </div>
                ))}
              </div>
            )}
          {/* Panel derecho: pizarra de zarpe, o el detalle del viaje elegido */}
          {(verPizarra || selId != null) && (
            <section className="panel">
              {selId == null ? (
                <>
                  <div className="panel-cab">
                    <h2>Pizarra de zarpe</h2>
                    <span>{viajes.length === 1 ? '1 bote hoy' : `${viajes.length} botes hoy`}</span>
                  </div>
                  <ul className="pizarra">
                    {pizarra.map((v) => {
                      const l = lineaEstado(v)
                      return (
                        <li key={v.id}>
                          <button className={`pizarra-fila ${enAlerta(v) ? 'alerta' : ''}`} onClick={() => setSelId(v.id)}>
                            <i className="pizarra-punto" style={{ background: ESTILO[v.estado].color }} />
                            <span className="pizarra-nombre">{nombre(v)}</span>
                            <span className="pizarra-vuelta">{vuelta(v)}</span>
                            <span className={`pizarra-estado tono-${l.tono}`}>{l.texto}</span>
                          </button>
                        </li>
                      )
                    })}
                    {viajes.length === 0 && <li className="pizarra-vacia">No hay botes registrados hoy. Aparecen aquí cuando un pescador manda su zarpe.</li>}
                  </ul>
                  {alertas[0] && (
                    <div className="panel-pie">
                      <a className="btn btn-alerta btn-grande" href={`/sar/${alertas[0].id}${location.search}`} target="_blank" rel="noreferrer">
                        <Icono nombre="documento" />Abrir paquete de búsqueda de {nombre(alertas[0])}
                      </a>
                    </div>
                  )}
                </>
              ) : (
                <div className="detalle">
                  <button className="volver" onClick={() => setSelId(null)}><Icono nombre="atras" size={18} />Pizarra de zarpe</button>
                  {!sel ? (
                    <p className="cargando">Cargando viaje…</p>
                  ) : (
                    <>
                      <div className="detalle-cab">
                        <h2>{nombre(sel)}</h2>
                        <span className="estado" style={{ color: ESTILO[sel.estado].color }}><i style={{ background: ESTILO[sel.estado].color }} />{ESTILO[sel.estado].label}</span>
                      </div>
                      {(enAlerta(sel) || (LOCAL && PENDIENTE.includes(sel.estado))) && (
                        <div className="acciones">
                          {enAlerta(sel) && (
                            <a className="btn btn-alerta" href={`/sar/${sel.id}${location.search}`} target="_blank" rel="noreferrer">
                              <Icono nombre="documento" />Paquete SAR<Icono nombre="externo" size={14} className="btn-extra" />
                            </a>
                          )}
                          {LOCAL && PENDIENTE.includes(sel.estado) && (
                            <button className="btn btn-primario" onClick={() => resolver(sel)}><Icono nombre="escudo" />Resolver alerta</button>
                          )}
                        </div>
                      )}
                      {msg && !demo && <p className="error">{msg}</p>}
                      {enAlerta(sel) && avisos[sel.id] && (
                        <p className="cercanos"><i />{textoAvisados(avisos[sel.id])} · radio {String(avisos[sel.id].radio_mn).replace('.', ',')} mn</p>
                      )}
                      {sel.semaforo && (
                        <div className="semaforo">
                          <span className="luz" style={{ background: SEMAFORO[sel.semaforo] }} />
                          <div><span className="semaforo-titulo">Riesgo al zarpar · <b>{sel.semaforo}</b></span><p>{sel.semaforo_razon}</p></div>
                        </div>
                      )}
                      <dl>
                        <dt>Patrón</dt><dd>{sel.pescador?.nombre ?? '—'}</dd>
                        <dt>Tripulantes</dt><dd>{sel.tripulantes}</dd>
                        <dt>Zona</dt><dd>{sel.zona_desc}</dd>
                        <dt>Zarpe</dt><dd>{api.hora(sel.salida_ts)}</dd>
                        <dt>Regreso</dt><dd>{api.hora(sel.eta_ts)}</dd>
                        <dt>Último contacto</dt><dd>{api.hora(sel.ultimo_contacto_ts)}</dd>
                      </dl>
                      <h3>Línea de tiempo</h3>
                      <ol className="timeline">
                        {eventosOrden(sel, esResuelta.has(sel.id)).slice(0, todosEventos ? undefined : 5).map((e) => (
                          <li key={e.id} className={e.tipo === 'alerta_resuelta' ? 'resuelta' : undefined}>
                            <time>{api.hora(e.ts)}</time>
                            <div><b>{tipoEvento(e.tipo)}</b>{resumen(e) && <p>{resumen(e)}</p>}</div>
                          </li>
                        ))}
                      </ol>
                      {sel.eventos.length > 5 && (
                        <button className="ver-todos" onClick={() => setTodosEventos((x) => !x)}>
                          {todosEventos ? 'Ver menos' : `Ver todos (${sel.eventos.length})`}
                        </button>
                      )}
                    </>
                  )}
                </div>
              )}
            </section>
          )}

          {derivaLeyenda && verLeyenda && (
            <div className="leyenda">
              <b>Zona de búsqueda probable</b>
              <span className="leyenda-nota">Horas desde el último contacto</span>
              <div className="leyenda-horas">
                {derivaLeyenda.resultados.map((r, i) => (
                  <span key={r.horas} className={i === indicePaso(tick, derivaLeyenda.resultados.length) ? 'activa' : ''}>{r.horas} h</span>
                ))}
              </div>
              <div className="leyenda-prob"><span><i className="p50" />50 % de los escenarios</span><span><i className="p90" />90 %</span></div>
            </div>
          )}
        </div>

        {LOCAL && demo && !piloto && (
          <div className="demo" role="toolbar" aria-label="Controles de demo">
            <span className="demo-titulo">Demo <kbd>D</kbd></span>
            <button className="btn btn-sec" onClick={() => accion(api.postReset)}><Icono nombre="reiniciar" />Reiniciar</button>
            <button className="btn btn-sec" disabled={selId == null} title={selId == null ? 'Elige un bote en el mapa' : undefined} onClick={() => accion(() => api.postSimularSilencio(selId!))}><Icono nombre="silencio" />Simular silencio</button>
            <button className="btn btn-sec" disabled={selId == null} title={selId == null ? 'Elige un bote en el mapa' : undefined} onClick={() => accion(() => api.postEscalar(selId!))}><Icono nombre="escalar" />Escalar</button>
            {msg && <span className="error">{msg}</span>}
          </div>
        )}
      </main>
    </div>
  )
}
