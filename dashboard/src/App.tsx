import { useCallback, useEffect, useState } from 'react'
import { CircleMarker, MapContainer, TileLayer, Tooltip, useMap } from 'react-leaflet'
import 'leaflet/dist/leaflet.css'
import * as api from './api'
import type { Deriva, Estado, Evento, Reloj, Viaje, ViajeDetalle } from './api'
import ZonaBusqueda, { PASO_MS, indicePaso } from './ZonaBusqueda'
import Logo from './components/Logo'
import Icono from './components/Icono'
import { CALETA } from './geo'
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
const SINDICATO = `Sindicato ${CALETA.nombre}`
const enAlerta = (v: Viaje) => v.estado === 'ALERTA_CALETA' || v.estado === 'ALERTA_SAR'
// estados en que el viaje está "en problemas": muestran "Marcar a salvo"
const PENDIENTE: Estado[] = ['ATRASADO', 'LLAMANDO', 'ALERTA_CALETA', 'ALERTA_SAR']

/** Más nuevos primero; con una alerta recién resuelta, ese evento va arriba de todo */
function eventosOrden(v: ViajeDetalle, fijarResuelta: boolean) {
  const evs = [...v.eventos].reverse()
  const i = fijarResuelta ? evs.findIndex((e) => e.tipo === 'alerta_resuelta') : -1
  return i > 0 ? [evs[i], ...evs.slice(0, i), ...evs.slice(i + 1)] : evs
}
const RECIENTE_MS = 30 * 60_000 // aviso verde: resoluciones de los últimos 30 min (hora simulada)
const nombre = (v: Viaje) => v.embarcacion?.nombre ?? `Viaje ${v.id}`

// Nombre legible de cada tipo de evento del backend (si llega uno nuevo, se muestra con espacios)
const TIPO_EVENTO: Record<string, string> = {
  zarpe: 'Zarpe', checkin: 'Check-in', recordatorio: 'Recordatorio', llamada: 'Llamada',
  resultado_llamada: 'Resultado de llamada', cambio_estado: 'Cambio de estado', alerta_contactos: 'Aviso a contactos',
  emergencia: 'Emergencia', deriva: 'Zona de búsqueda calculada', alerta_resuelta: 'Alerta resuelta',
}
const tipoEvento = (t: string) => TIPO_EVENTO[t] ?? t.replaceAll('_', ' ')
const etiquetaEstado = (s: string) => ESTILO[s as Estado]?.label ?? s

function resumen(e: Evento) {
  const d = e.detalle_json as Record<string, string>
  if (e.tipo === 'cambio_estado') return `${etiquetaEstado(d.de)} → ${etiquetaEstado(d.a)}${d.motivo ? ` · ${d.motivo}` : ''}`
  if (e.tipo === 'alerta_resuelta') return d.motivo ?? ''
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
  const [verLeyenda, setVerLeyenda] = useState(true)
  const [verHoras, setVerHoras] = useState(true)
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

  const conteo = api.ESTADOS.map((s) => [s, viajes.filter((v) => v.estado === s).length] as const).filter(([, n]) => n > 0)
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

  return (
    <div className="app">
      <header>
        <div className="marca"><Logo size={34} /><span>{SINDICATO}</span></div>
        <dl className="conteo" aria-label="Botes por estado">
          {conteo.map(([s, n]) => (
            <div key={s} className="conteo-item">
              <dt><i style={{ background: ESTILO[s].color }} />{ESTILO[s].label}</dt>
              <dd>{n}</dd>
            </div>
          ))}
        </dl>
        <div className="etiquetas">
          {piloto && <span className="tag tag-piloto"><Icono nombre="senal" size={16} />Piloto en vivo · {CALETA.nombre}</span>}
          {api.USE_MOCK && <span className="tag">Datos de prueba</span>}
          {offline && <span className="tag tag-error"><Icono nombre="sinConexion" size={16} />Sin conexión</span>}
        </div>
        <div className="reloj">
          <span className="reloj-hora">{reloj ? api.hora(reloj.ahora) : '--:--'}</span>
          <span className="reloj-tipo">{piloto || reloj?.demo_speed === 1 ? 'Hora real' : 'Hora simulada'}</span>
        </div>
      </header>

      <main>
        <div className="mapa-wrap">
          <div className="mapa-area">
          {/* Avisos flotantes sobre el mapa: alertas primero (prioridad), resoluciones debajo */}
          {(alertas.length > 0 || resueltas.length > 0) && (
            <div className="avisos" aria-live="polite">
              {alertas.map((v) => (
                <div key={v.id} className={`aviso aviso-alerta ${v.id === selId ? 'sel' : ''}`} role="alert">
                  <span className="aviso-globo"><Icono nombre="globoAlerta" size={26} /></span>
                  <div className="aviso-texto">
                    <b className="aviso-titulo">{ESTILO[v.estado].label}</b>
                    <span>{nombre(v)} · sin contacto desde {api.hora(v.ultimo_contacto_ts ?? v.ultima_pos_ts)}</span>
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
          <MapContainer center={inicio.centro} zoom={inicio.zoom} minZoom={ZOOM_MIN} maxBounds={LIMITES} maxBoundsViscosity={1} className="mapa">
            <Vuelo activo={volar} />
            <Redimensionar />
            <CapaParticulas tipo={capa} />
            {/* ponytail: OSM sin key, oscurecido con CSS (.tiles-oscuras); Carto ahora pide API key */}
            <TileLayer
              url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
              attribution="&copy; OpenStreetMap · Datos: Open-Meteo"
              className="tiles-oscuras"
            />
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
                  <Tooltip direction={lado.get(v.id) ? 'top' : 'bottom'} offset={[0, lado.get(v.id) ? -12 : 12]} permanent={verNombres || v.id === selId}
                    className="nombre-bote" >
                    <span className="nombre-bote-texto">{nombre(v)}</span>
                    <i className="nombre-bote-linea" style={{ background: e.color }} />
                  </Tooltip>
                </CircleMarker>
              )
            })}
          </MapContainer>

          <div className="selector-capa" role="group" aria-label="Partículas en el mapa">
          {(['viento', 'corriente'] as const).map((t) => (
            <button key={t} className={capa === t ? 'activo' : ''} aria-pressed={capa === t} onClick={() => setCapa(t)}>
              <Icono nombre={t} size={16} />{t === 'viento' ? 'Viento' : 'Corriente'}
            </button>
          ))}
        </div>

          <details className="menu-capas">
            <summary className="btn btn-sec" aria-label="Capas del mapa"><Icono nombre="capas" />Capas</summary>
            <div className="menu-capas-panel">
              <b>Mostrar en el mapa</b>
              <label><input type="checkbox" checked={verNombres} onChange={(e) => setVerNombres(e.target.checked)} />Nombres de los botes</label>
              <label><input type="checkbox" checked={verLeyenda} onChange={(e) => setVerLeyenda(e.target.checked)} />Leyenda de la zona de búsqueda</label>
              <label><input type="checkbox" checked={verHoras} onChange={(e) => setVerHoras(e.target.checked)} />Horas sobre la zona</label>
            </div>
          </details>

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
        </div>

        {selId != null && (
          <aside>
            <button className="btn-icono cerrar" aria-label="Cerrar panel" onClick={() => setSelId(null)}><Icono nombre="cerrar" size={20} /></button>
            {!sel ? (
              <p className="cargando">Cargando viaje…</p>
            ) : (
              <>
                <div className="panel-cab">
                  <h2>{nombre(sel)}</h2>
                  <span className="estado" style={{ color: ESTILO[sel.estado].color }}><i style={{ background: ESTILO[sel.estado].color }} />{ESTILO[sel.estado].label}</span>
                </div>
                {(enAlerta(sel) || PENDIENTE.includes(sel.estado)) && (
                  <div className="acciones">
                    {enAlerta(sel) && (
                      <a className="btn btn-alerta" href={`/sar/${sel.id}${location.search}`} target="_blank" rel="noreferrer">
                        <Icono nombre="documento" />Paquete SAR<Icono nombre="externo" size={14} className="btn-extra" />
                      </a>
                    )}
                    {PENDIENTE.includes(sel.estado) && (
                      <button className="btn btn-primario" onClick={() => resolver(sel)}><Icono nombre="escudo" />Resolver alerta</button>
                    )}
                  </div>
                )}
                {msg && !demo && <p className="error">{msg}</p>}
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
          </aside>
        )}
      </main>

      {demo && !piloto && (
        <div className="demo" role="toolbar" aria-label="Controles de demo">
          <span className="demo-titulo">Demo <kbd>D</kbd></span>
          <button className="btn btn-sec" onClick={() => accion(api.postReset)}><Icono nombre="reiniciar" />Reiniciar</button>
          <button className="btn btn-sec" disabled={selId == null} title={selId == null ? 'Elige un bote en el mapa' : undefined} onClick={() => accion(() => api.postSimularSilencio(selId!))}><Icono nombre="silencio" />Simular silencio</button>
          <button className="btn btn-sec" disabled={selId == null} title={selId == null ? 'Elige un bote en el mapa' : undefined} onClick={() => accion(() => api.postEscalar(selId!))}><Icono nombre="escalar" />Escalar</button>
          {msg && <span className="error">{msg}</span>}
        </div>
      )}
    </div>
  )
}
