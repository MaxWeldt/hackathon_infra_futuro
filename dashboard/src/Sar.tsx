// Vista /sar/:id — Paquete de búsqueda y rescate, ordenado para dictarlo por teléfono o imprimirlo.
// Diseño: docs/diseño/PaqueteSAR.dc.html
// Datos: GET /api/viajes/{id}/sar + /api/viajes/{id} (eventos) + /api/reloj + /api/riesgo (condiciones).
import { Fragment, useEffect, useState } from 'react'
import { CircleMarker, MapContainer, Polygon, TileLayer, Tooltip } from 'react-leaflet'
import * as api from './api'
import type { Evento, Reloj, Riesgo, Sar as SarT } from './api'
import Logo from './components/Logo'
import { coordPalabras, kmTexto, latGM, lonGM, radioKm } from './geo'
import './Sar.css'

type LatLon = [number, number]
type Trozo = string | { b: string } // texto con partes en negrita
const ALERTA = new Set(['ALERTA_CALETA', 'ALERTA_SAR'])
const ESTADO_LABEL: Record<string, string> = {
  PLANIFICADO: 'PLANIFICADO', EN_MAR: 'EN EL MAR', ATRASADO: 'ATRASADO', LLAMANDO: 'LLAMANDO',
  ALERTA_CALETA: 'ALERTA CALETA', ALERTA_SAR: 'ALERTA SAR', REGRESADO: 'REGRESADO',
}
const coma = (x: number) => String(x).replace('.', ',')
const personas = (n: number) => `${n} ${n === 1 ? 'persona' : 'personas'}`
const fechaHora = (s: string) =>
  `${api.hora(s)} del ${api.parseTs(s).toLocaleDateString('es-CL', { timeZone: 'America/Santiago', day: 'numeric', month: 'short' }).replace('.', '')}`

const hace = (desde: string | null, ahora: string | undefined) => {
  if (!desde || !ahora) return null
  const min = Math.max(0, Math.round((api.parseTs(ahora).getTime() - api.parseTs(desde).getTime()) / 60000))
  return min >= 60 ? `${Math.floor(min / 60)} h ${min % 60} min` : `${min} min`
}

function evento(e: Evento): { texto: string; alerta: boolean } {
  const d = e.detalle_json as Record<string, string | number | boolean | undefined>
  switch (e.tipo) {
    case 'zarpe': return { texto: `Zarpe declarado${d.zona_desc ? `: ${d.zona_desc}` : ''}`, alerta: false }
    case 'checkin': return { texto: `Check-in${d.texto ? ` (“${d.texto}”)` : ''}`, alerta: false }
    case 'recordatorio': return { texto: 'Check-in sin respuesta: recordatorio por WhatsApp', alerta: false }
    case 'llamada': return { texto: 'Llamada al patrón', alerta: false }
    case 'resultado_llamada': return { texto: d.contesto ? 'Llamada al patrón: contestó' : 'Llamada al patrón: no contesta', alerta: false }
    case 'cambio_estado': {
      const a = String(d.a ?? '')
      return { texto: `Estado ${ESTADO_LABEL[a] ?? a}${d.motivo ? ` · ${d.motivo}` : ''}`, alerta: ALERTA.has(a) }
    }
    case 'alerta_contactos': return { texto: 'Alerta a familia y sindicato', alerta: true }
    case 'emergencia': return { texto: `Emergencia declarada${d.detalle ? `: ${d.detalle}` : ''}`, alerta: true }
    case 'deriva': return { texto: 'Zona de búsqueda calculada', alerta: false }
    case 'aviso_botes_cercanos': {
      const cs = (d.cercanos as unknown as { embarcacion?: string; distancia_mn?: number; avisado?: boolean }[] | undefined) ?? []
      const lista = cs.map((c) => `${c.embarcacion || 'bote'} (${String(c.distancia_mn ?? '?').replace('.', ',')} mn${c.avisado ? ', avisado' : ''})`).join(', ')
      return { texto: cs.length ? `Aviso a botes cercanos (radio ${d.radio_mn} mn): ${lista}` : `Sin botes cercanos en ${d.radio_mn ?? '?'} mn`, alerta: false }
    }
    case 'alerta_resuelta': return { texto: `Alerta resuelta${d.motivo ? `: ${d.motivo}` : ''}`, alerta: false }
    case 'paquete_sar': return { texto: 'Paquete SAR generado', alerta: false }
    case 'demo_silencio': return { texto: 'Silencio simulado (demo)', alerta: false }
    default: return { texto: e.tipo.replaceAll('_', ' '), alerta: false }
  }
}

// Guion para el 137: mismas palabras en pantalla (con negritas) y en el portapapeles (texto plano)
function guion(p: SarT, riesgo: Riesgo | null): Trozo[] {
  const e = p.embarcacion
  const u = p.ultima_posicion
  const casco = [e.color && `casco ${e.color}`, e.eslora_m && `de ${coma(e.eslora_m)} metros`].filter(Boolean).join(' ')
  const t: Trozo[] = ['Llamo por la embarcación artesanal ', { b: e.nombre ?? `del viaje ${p.viaje_id}` }]
  if (e.matricula) t.push(', matrícula ', { b: e.matricula })
  if (casco) t.push(`, ${casco}`)
  t.push(', con ', { b: personas(p.tripulantes) }, ' a bordo')
  if (p.caleta) t.push(`, salida de ${p.caleta.nombre}`)
  t.push('. Último contacto a las ', { b: api.hora(p.ultimo_contacto) }, `. Debía volver a las ${api.hora(p.eta)}. `)
  t.push(u.ts ? 'Última posición conocida: ' : 'Zona declarada: ', { b: coordPalabras(u.lat, u.lon) }, `, ${p.zona_declarada.descripcion}.`)
  const z = p.deriva?.resultados.at(-1)
  if (z) t.push(` Zona probable a ${z.horas} horas del último contacto: centro ${coordPalabras(z.centro[0], z.centro[1])}, radio ${kmTexto(radioKm(z.centro, z.poligono_90))} kilómetros.`)
  const a = riesgo?.serie[0]
  if (a?.viento_kn != null || a?.ola_m != null) {
    t.push(` ${[a.viento_kn != null && `Viento ${coma(a.viento_kn)} nudos`, a.ola_m != null && `ola ${coma(a.ola_m)} metros`].filter(Boolean).join(', ')}.`)
  }
  if (p.patron) t.push(` Patrón: ${p.patron.nombre}, teléfono ${p.patron.telefono}.`)
  return t
}
const plano = (t: Trozo[]) => t.map((x) => (typeof x === 'string' ? x : x.b)).join('')

function MiniMapa({ p, horaRef }: { p: SarT; horaRef: string }) {
  const ref: LatLon = [p.ultima_posicion.lat, p.ultima_posicion.lon]
  const res = p.deriva?.resultados ?? []
  const puntos: LatLon[] = [ref, ...res.flatMap((r) => r.poligono_90)]
  const n = res.length
  return (
    <MapContainer
      className="ps-mapa" bounds={puntos} boundsOptions={{ padding: [28, 28], maxZoom: 12 }}
      zoomControl={false} dragging={false} scrollWheelZoom={false} doubleClickZoom={false} touchZoom={false} boxZoom={false} keyboard={false}
    >
      <TileLayer url="https://tile.openstreetmap.org/{z}/{x}/{y}.png" attribution="&copy; OpenStreetMap" className="ps-tiles" />
      {/* como en el diseño: la zona más cercana (1 h) más opaca, la más lejana (6 h) más tenue */}
      {[...res].reverse().map((r, k) => {
        const i = n - 1 - k
        return (
          <Fragment key={r.horas}>
            <Polygon positions={r.poligono_90} pathOptions={{ color: '#3CC4AE', weight: 1.5, opacity: 0.45 + 0.25 * (n - 1 - i) / Math.max(1, n - 1), fillColor: '#3CC4AE', fillOpacity: 0.1 + 0.06 * (n - 1 - i) }}>
              <Tooltip permanent direction="right" className="ps-etq">+{r.horas} h</Tooltip>
            </Polygon>
            <Polygon positions={r.poligono_50} pathOptions={{ stroke: false, fillColor: '#3CC4AE', fillOpacity: 0.12 + 0.06 * (n - 1 - i) }} />
          </Fragment>
        )
      })}
      <CircleMarker center={ref} radius={7} pathOptions={{ color: '#0E2240', weight: 3, fillColor: '#FFFFFF', fillOpacity: 1 }}>
        <Tooltip permanent direction="right" offset={[10, -8]} className="ps-etq ps-etq-ref">Referencia {horaRef}</Tooltip>
      </CircleMarker>
    </MapContainer>
  )
}

export default function Sar({ id }: { id: number }) {
  const [p, setP] = useState<SarT | null>(null)
  const [eventos, setEventos] = useState<Evento[]>([])
  const [reloj, setReloj] = useState<Reloj | null>(null)
  const [riesgo, setRiesgo] = useState<Riesgo | null>(null)
  const [error, setError] = useState('')
  const [copiado, setCopiado] = useState(false)

  // Polling cada 5 s: el paquete sigue vivo por si llega un contacto
  useEffect(() => {
    let vivo = true
    let t: ReturnType<typeof setTimeout>
    const ciclo = async () => {
      try {
        const [s, v, r] = await Promise.all([api.getSar(id), api.getViaje(id), api.getReloj()])
        setP(s); setEventos(v.eventos); setReloj(r); setError('')
      } catch (e) {
        setError(e instanceof Error ? e.message : String(e))
      }
      if (vivo) t = setTimeout(ciclo, 5000)
    }
    ciclo()
    return () => { vivo = false; clearTimeout(t) }
  }, [id])

  // Condiciones en la zona: próximas 6 h desde la hora simulada (una vez por posición)
  const lat = p?.ultima_posicion.lat
  const lon = p?.ultima_posicion.lon
  const ahora = reloj?.ahora
  useEffect(() => {
    if (lat == null || lon == null || !ahora) return
    const desde = api.parseTs(ahora)
    const hasta = new Date(desde.getTime() + 6 * 3600_000)
    api.getRiesgo(lat, lon, desde.toISOString(), hasta.toISOString()).then(setRiesgo, () => setRiesgo(null))
  }, [lat, lon, ahora != null]) // eslint-disable-line react-hooks/exhaustive-deps

  if (!p) return <div className="ps"><p className="ps-cargando">{error ? `No se pudo cargar el paquete: ${error}` : 'Cargando paquete…'}</p></div>

  const u = p.ultima_posicion
  const haceTxt = hace(p.ultimo_contacto, reloj?.ahora)
  const texto = guion(p, riesgo)
  const estadoClase = ALERTA.has(p.estado) ? 'rojo' : p.estado === 'ATRASADO' || p.estado === 'LLAMANDO' ? 'ambar' : 'verde'
  const actual = riesgo?.serie[0]
  const res = p.deriva?.resultados ?? []
  const copiar = () => navigator.clipboard.writeText(plano(texto)).then(() => { setCopiado(true); setTimeout(() => setCopiado(false), 2000) })

  // Línea de tiempo: eventos + la hora de regreso declarada, en orden
  const linea = [
    ...eventos.map((e) => ({ k: `e${e.id}`, ts: e.ts, ...evento(e) })),
    { k: 'eta', ts: p.eta, texto: 'Hora de regreso declarada', alerta: false },
  ].sort((a, b) => api.parseTs(a.ts).getTime() - api.parseTs(b.ts).getTime())

  return (
    <div className="ps">
      <div className="ps-contenedor">
        <nav className="ps-barra">
          <Logo size={36} />
          <div className="ps-acciones">
            <a className="ps-btn" href={'/' + location.search}>← Volver al mapa</a>
            <button className="ps-btn" onClick={() => window.print()}>Imprimir / PDF</button>
            <button className="ps-btn ps-btn-copiar" onClick={copiar}>{copiado ? 'Copiado ✓' : 'Copiar texto para dictar'}</button>
          </div>
        </nav>

        {(p.estado === 'EN_MAR' || p.estado === 'REGRESADO') && (
          <p className="ps-resuelta" role="status">
            ✅ Búsqueda desactivada · {p.estado === 'REGRESADO' ? 'regresó a puerto' : 'volvió a dar señales'}.
            {(() => { const e = [...eventos].reverse().find((x) => x.tipo === 'alerta_resuelta'); return e ? ` ${(e.detalle_json as { motivo?: string }).motivo ?? ''}` : '' })()}
          </p>
        )}

        <article className="ps-ficha">
          <header className="ps-cab">
            <div className="ps-pila">
              <p className="ps-sobre">Paquete de búsqueda y rescate</p>
              <h1>{p.embarcacion.nombre ?? `Viaje ${p.viaje_id}`} · {personas(p.tripulantes)} a bordo</h1>
              <p className="ps-sec">Viaje {p.viaje_id}{p.caleta ? ` · ${p.caleta.nombre}, ${p.caleta.capitania}` : ''} · generado {fechaHora(p.generado)}</p>
            </div>
            <div className="ps-estado">
              <span className={`ps-etiqueta ${estadoClase}`}>● {ESTADO_LABEL[p.estado] ?? p.estado}</span>
              {haceTxt && <div className="ps-hace"><p className="ps-sec">Sin contacto hace</p><p className="ps-hace-valor">{haceTxt}</p></div>}
            </div>
          </header>

          <div className="ps-cuerpo">
            <section className="ps-donde">
              <div className="ps-titulo-fila">
                <h2>1 · Dónde buscar</h2>
                {!u.ts && <span className="ps-sin-gps">Sin GPS: posición = zona declarada al zarpar</span>}
              </div>
              <div className="ps-pila ps-pila-4">
                <p className="ps-sec ps-14">Posición de referencia</p>
                <p className="ps-coord">{latGM(u.lat)} · {lonGM(u.lon)}</p>
                <p className="ps-sec mono ps-15">{coma(+u.lat.toFixed(4))} · {coma(+u.lon.toFixed(4))} &nbsp;·&nbsp; {p.zona_declarada.descripcion}</p>
              </div>
              <MiniMapa p={p} horaRef={api.hora(u.ts ?? p.ultimo_contacto)} />
              {res.length ? (
                <div className="ps-tabla">
                  <div className="ps-tabla-fila ps-tabla-cab"><span>Desde ref.</span><span>Centro de la zona probable</span><span>Radio 90%</span></div>
                  {res.map((r, i) => (
                    <div key={r.horas} className={`ps-tabla-fila ${i === res.length - 1 ? 'ultima' : ''}`}>
                      <span className="b">+{r.horas} h</span>
                      <span className="mono">{latGM(r.centro[0])} · {lonGM(r.centro[1])}</span>
                      <span>{kmTexto(radioKm(r.centro, r.poligono_90))} km</span>
                    </div>
                  ))}
                </div>
              ) : <p className="ps-sec">Sin zona de deriva calculada todavía.</p>}
              <p className="ps-sec ps-13">Deriva estimada con viento y corriente de Open-Meteo (modelo Monte Carlo, coeficientes de abatimiento de literatura SAR), en horas desde el último contacto. Es una estimación de apoyo, no una posición.</p>
            </section>

            <div className="ps-lado">
              <section className="ps-pila ps-pila-12">
                <h2>2 · Qué buscar</h2>
                <div className="ps-grilla">
                  <span className="ps-sec">Embarcación</span><span className="b">{p.embarcacion.nombre ?? '—'}</span>
                  <span className="ps-sec">Matrícula</span><span className="mono">{p.embarcacion.matricula ?? '—'}</span>
                  <span className="ps-sec">Casco</span><span>{[p.embarcacion.color && p.embarcacion.color[0].toUpperCase() + p.embarcacion.color.slice(1), p.embarcacion.eslora_m && `${coma(p.embarcacion.eslora_m)} m`].filter(Boolean).join(' · ') || '—'}</span>
                  <span className="ps-sec">A bordo</span><span>{personas(p.tripulantes)}</span>
                  <span className="ps-sec">Patrón</span><span>{p.patron ? <>{p.patron.nombre}<br /><span className="mono ps-15">{p.patron.telefono}</span></> : '—'}</span>
                </div>
              </section>
              <section className="ps-pila ps-pila-12">
                <h2>3 · Cuándo</h2>
                <ol className="ps-linea">
                  {linea.map((x) => (
                    <li key={x.k} className={x.alerta ? 'alerta' : ''}>
                      <time className="mono">{api.hora(x.ts)}</time>
                      <span>{x.texto}</span>
                    </li>
                  ))}
                </ol>
              </section>
            </div>
          </div>

          <div className="ps-fila">
            <section className="ps-pila ps-pila-12">
              <h2>4 · Condiciones en la zona</h2>
              {actual ? (
                <div className="ps-condiciones">
                  <div><p className="ps-sec ps-13">Viento</p><p className="ps-valor">{actual.viento_kn != null ? `${coma(actual.viento_kn)} kn` : '—'}</p>{actual.rafaga_kn != null && <p className="ps-sec ps-13">ráfagas {coma(actual.rafaga_kn)} kn</p>}</div>
                  <div><p className="ps-sec ps-13">Ola</p><p className="ps-valor">{actual.ola_m != null ? `${coma(actual.ola_m)} m` : '—'}</p>{riesgo?.max_ola_m != null && <p className="ps-sec ps-13">máx {coma(riesgo.max_ola_m)} m{riesgo.hora_peor ? ` a las ${riesgo.hora_peor}` : ''}</p>}</div>
                </div>
              ) : <p className="ps-sec">Sin datos de condiciones en este momento.</p>}
            </section>
            <section className="ps-pila ps-pila-12 ps-borde-izq">
              <h2>5 · Contactos en tierra</h2>
              {p.contactos.length ? (
                <div className="ps-grilla">
                  {p.contactos.map((c) => (
                    <Fragment key={c.telefono}>
                      <span className="ps-sec">{c.relacion ? c.relacion[0].toUpperCase() + c.relacion.slice(1) : 'Contacto'}</span>
                      <span>{c.nombre} · <span className="mono">{c.telefono}</span></span>
                    </Fragment>
                  ))}
                </div>
              ) : <p className="ps-sec">Sin contactos registrados.</p>}
            </section>
          </div>

          <section className="ps-dictar">
            <h2>Para dictar al 137 (Armada)</h2>
            <p>“{texto.map((x, i) => (typeof x === 'string' ? x : <b key={i}>{x.b}</b>))}”</p>
          </section>

          <p className="ps-pie">Pirigüín no llama a emergencias ni reemplaza a la autoridad marítima. Una persona debe llamar al 137 y dictar estos datos.</p>
        </article>
      </div>
    </div>
  )
}
