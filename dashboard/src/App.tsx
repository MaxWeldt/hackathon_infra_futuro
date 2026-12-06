import { useCallback, useEffect, useRef, useState } from 'react'
import { CircleMarker, MapContainer, TileLayer, Tooltip, useMap } from 'react-leaflet'
import 'leaflet/dist/leaflet.css'
import * as api from './api'
import type { Estado, Evento, Reloj, Viaje, ViajeDetalle } from './api'
import ZonaBusqueda, { PASO_MS, indicePaso } from './ZonaBusqueda'
import Logo from './components/Logo'
import CapaParticulas, { LIMITES, ZOOM_MIN, type TipoCapa } from './CapaParticulas'

// Leaflet pinta SVG con atributos (no acepta var()): se leen las variables de index.css una vez.
const css = (v: string) => getComputedStyle(document.documentElement).getPropertyValue(v).trim()
const C = { verde: css('--verde'), amarillo: css('--amarillo'), rojo: css('--rojo'), gris: css('--gris'), azul: css('--azul'), texto: css('--texto') }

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
// ponytail: un solo sindicato en la demo; con varias caletas vendría del backend (Caleta.nombre)
const SINDICATO = 'Sindicato Tumbes'
const enAlerta = (v: Viaje) => v.estado === 'ALERTA_CALETA' || v.estado === 'ALERTA_SAR'
// estados en que el viaje está "en problemas": muestran "Marcar a salvo"
const PENDIENTE: Estado[] = ['ATRASADO', 'LLAMANDO', 'ALERTA_CALETA', 'ALERTA_SAR']

/** "Alerta resuelta: José respondió a las 01:25" desde el último evento alerta_resuelta */
function textoResuelta(v: ViajeDetalle): string {
  const ev = [...v.eventos].reverse().find((e) => e.tipo === 'alerta_resuelta')
  const d = (ev?.detalle_json ?? {}) as { motivo?: string; quien?: string }
  const quien = d.quien ?? v.pescador?.nombre?.split(' ')[0] ?? nombre(v)
  const que = d.motivo && d.motivo !== 'respuesta' ? `${nombre(v)} marcado a salvo (${d.motivo})` : `${quien} respondió`
  return `Alerta resuelta: ${que} a las ${api.hora(ev?.ts ?? new Date().toISOString())}`
}
const nombre = (v: Viaje) => v.embarcacion?.nombre ?? `Viaje ${v.id}`

function resumen(e: Evento) {
  const d = e.detalle_json as Record<string, string>
  if (e.tipo === 'cambio_estado') return `${d.de} → ${d.a}${d.motivo ? ` (${d.motivo})` : ''}`
  return d.texto ?? d.zona_desc ?? d.detalle ?? ''
}

// Tras la intro del globo: vuelo suave hasta Caleta Tumbes
function Vuelo({ activo }: { activo: boolean }) {
  const map = useMap()
  useEffect(() => {
    if (activo) map.flyTo([-36.63, -73.1], 11, { duration: 2 })
  }, [activo, map])
  return null
}

type Inicio = { centro: [number, number]; zoom: number }
const INICIO: Inicio = { centro: [-36.65, -73.25], zoom: 10 }

export default function App({ inicio = INICIO, volar = false }: { inicio?: Inicio; volar?: boolean }) {
  const [viajes, setViajes] = useState<Viaje[]>([])
  const [reloj, setReloj] = useState<Reloj | null>(null)
  const [selId, setSelId] = useState<number | null>(null)
  const [detalle, setDetalle] = useState<ViajeDetalle | null>(null)
  const [offline, setOffline] = useState(false)
  const [demo, setDemo] = useState(false)
  const [msg, setMsg] = useState('')
  const [todosEventos, setTodosEventos] = useState(false)
  const [capa, setCapa] = useState<TipoCapa>('viento')
  const [resueltas, setResueltas] = useState<{ id: number; texto: string }[]>([])
  const previos = useRef(new Map<number, Estado>())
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
      // alerta → EN_MAR/REGRESADO: banner verde 8 s con el último alerta_resuelta
      for (const x of v) {
        const antes = previos.current.get(x.id)
        if (antes && PENDIENTE.includes(antes) && (x.estado === 'EN_MAR' || x.estado === 'REGRESADO')) {
          api.getViaje(x.id).then((d) => {
            const b = { id: x.id, texto: textoResuelta(d) }
            setResueltas((rs) => [...rs.filter((y) => y.id !== x.id), b])
            setTimeout(() => setResueltas((rs) => rs.filter((y) => y !== b)), 8000)
          }).catch(() => {})
        }
        previos.current.set(x.id, x.estado)
      }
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
    const k = (e: KeyboardEvent) => e.key.toLowerCase() === 'd' && !e.ctrlKey && !e.metaKey && setDemo((x) => !x)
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

  const conteo = api.ESTADOS.map((s) => [s, viajes.filter((v) => v.estado === s).length] as const).filter(([, n]) => n > 0)
  const sel = detalle?.id === selId ? detalle : null
  const alertas = viajes.filter(enAlerta)
  const derivaLeyenda = alertas.find((v) => v.deriva?.resultados.length)?.deriva

  return (
    <div className="app">
      <header>
        <div className="marca"><Logo size={34} /><span>{SINDICATO}</span></div>
        <div className="conteo">
          {conteo.map(([s, n]) => (
            <span key={s} className="chip" style={{ color: ESTILO[s].color, background: `color-mix(in srgb, ${ESTILO[s].color} 16%, transparent)` }}>
              <i style={{ background: ESTILO[s].color }} /> <b>{n}</b> {ESTILO[s].label}
            </span>
          ))}
        </div>
        {api.USE_MOCK && <span className="aviso">MOCK</span>}
        {offline && <span className="aviso">sin conexión</span>}
        <div className="reloj">{reloj ? api.hora(reloj.ahora) : '--:--'}<small>hora simulada</small></div>
      </header>

      <main>
        <div className="mapa-wrap">
          <MapContainer center={inicio.centro} zoom={inicio.zoom} minZoom={ZOOM_MIN} maxBounds={LIMITES} maxBoundsViscosity={1} className="mapa">
            <Vuelo activo={volar} />
            <CapaParticulas tipo={capa} />
            {/* ponytail: OSM sin key, oscurecido con CSS (.tiles-oscuras); Carto ahora pide API key */}
            <TileLayer
              url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
              attribution="&copy; OpenStreetMap · Datos: Open-Meteo"
              className="tiles-oscuras"
            />
            {alertas.map((v) => v.deriva && <ZonaBusqueda key={`z${v.id}`} deriva_json={v.deriva} tick={tick} etiqueta={v.id === selId} />)}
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
            {viajes.map((v) => {
              const e = ESTILO[v.estado]
              return (
                <CircleMarker
                  key={`${v.id}-${v.estado}-${v.id === selId}`} // remonta al cambiar estado: className no se actualiza solo
                  center={[v.ultima_lat ?? v.zona_lat, v.ultima_lon ?? v.zona_lon]}
                  radius={v.id === selId ? 16 : 12}
                  pathOptions={{ color: v.id === selId ? '#fff' : e.color, fillColor: e.color, fillOpacity: 0.9, weight: 3, className: e.clase }}
                  eventHandlers={{ click: () => setSelId(v.id) }}
                >
                  <Tooltip direction="top" offset={[0, -12]} permanent className="etiqueta">
                    {nombre(v)}
                  </Tooltip>
                </CircleMarker>
              )
            })}
          </MapContainer>

          <div className="selector-capa" role="group" aria-label="Partículas en el mapa">
          {(['viento', 'corriente'] as const).map((t) => (
            <button key={t} className={capa === t ? 'activo' : ''} aria-pressed={capa === t} onClick={() => setCapa(t)}>
              {t === 'viento' ? 'Viento' : 'Corriente'}
            </button>
          ))}
        </div>

        {(alertas.length > 0 || resueltas.length > 0) && (
            <div className="alertas">
              {resueltas.map((b) => (
                <div key={b.id} className="tarjeta-resuelta" role="status"><b>✓ {b.texto}</b></div>
              ))}
              {alertas.map((v) => (
                <button key={v.id} className={`tarjeta-alerta ${v.id === selId ? 'sel' : ''}`} onClick={() => setSelId(v.id)}>
                  <b>⚠ {nombre(v)}</b>
                  <span>Sin contacto desde {api.hora(v.ultimo_contacto_ts ?? v.ultima_pos_ts)} · {v.tripulantes} a bordo</span>
                  <small>{ESTILO[v.estado].label}</small>
                </button>
              ))}
            </div>
          )}

          {derivaLeyenda && (
            <div className="leyenda">
              <b>Zona de búsqueda probable</b>
              <div className="leyenda-horas">
                {derivaLeyenda.resultados.map((r, i) => (
                  <span key={r.horas} className={i === indicePaso(tick, derivaLeyenda.resultados.length) ? 'activa' : ''}>{r.horas} h</span>
                ))}
              </div>
              <div className="leyenda-prob"><i className="p50" /> 50 % <i className="p90" /> 90 %</div>
            </div>
          )}

        </div>

        {selId != null && (
          <aside>
            <button className="cerrar" onClick={() => setSelId(null)}>✕</button>
            {!sel ? (
              <p>Cargando…</p>
            ) : (
              <>
                <h2>{nombre(sel)}</h2>
                <div className="estado" style={{ background: ESTILO[sel.estado].color }}>{ESTILO[sel.estado].label}</div>
                {enAlerta(sel) && (
                  <a className="boton-sar" href={`/sar/${sel.id}${location.search}`} target="_blank" rel="noreferrer">Ver paquete SAR</a>
                )}
                {PENDIENTE.includes(sel.estado) && (
                  <button className="boton-salvo" onClick={() => confirm(`¿Marcar ${nombre(sel)} a salvo?`) && accion(() => api.postResolver(sel.id))}>
                    Marcar a salvo
                  </button>
                )}
                {msg && !demo && <p className="error">{msg}</p>}
                {sel.semaforo && (
                  <div className="semaforo">
                    <span className="luz" style={{ background: SEMAFORO[sel.semaforo] }} />
                    <div><b>Riesgo al zarpar: {sel.semaforo}</b><div>{sel.semaforo_razon}</div></div>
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
                <h3>Eventos</h3>
                <ol className="timeline">
                  {[...sel.eventos].reverse().slice(0, todosEventos ? undefined : 5).map((e) => (
                    <li key={e.id}>
                      <time>{api.hora(e.ts)}</time> <b>{e.tipo.replaceAll('_', ' ')}</b>
                      <div>{resumen(e)}</div>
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
          </aside>
        )}
      </main>

      {demo && (
        <div className="demo">
          <button onClick={() => accion(api.postReset)}>Reset</button>
          <button disabled={selId == null} onClick={() => accion(() => api.postSimularSilencio(selId!))}>Simular silencio</button>
          <button disabled={selId == null} onClick={() => accion(() => api.postEscalar(selId!))}>Escalar</button>
          {msg && <span className="error">{msg}</span>}
        </div>
      )}
    </div>
  )
}
