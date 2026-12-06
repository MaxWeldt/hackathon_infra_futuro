// Vista /sar/:id — Paquete SAR limpio, para leerlo por teléfono o imprimirlo.
import { useEffect, useState } from 'react'
import * as api from './api'
import type { Sar as SarT } from './api'

// Grados y minutos, como se dictan por radio: -36.6402 → 36° 38,4' S
const gm = (v: number, pos: string, neg: string) => {
  const g = Math.floor(Math.abs(v))
  return `${g}° ${((Math.abs(v) - g) * 60).toFixed(1).replace('.', ',')}' ${v < 0 ? neg : pos}`
}
const coord = (lat: number, lon: number) => `${gm(lat, 'N', 'S')}  ${gm(lon, 'E', 'O')}`

export default function Sar({ id }: { id: number }) {
  const [p, setP] = useState<SarT | null>(null)
  const [error, setError] = useState('')
  const [copiado, setCopiado] = useState(false)

  useEffect(() => {
    const cargar = () => api.getSar(id).then((x) => { setP(x); setError('') }, (e) => setError(String(e?.message ?? e)))
    cargar()
    const t = setInterval(cargar, 5000) // sigue actualizándose por si llega un contacto
    return () => clearInterval(t)
  }, [id])

  if (!p) return <div className="sar"><p>{error ? `No se pudo cargar el paquete SAR: ${error}` : 'Cargando…'}</p></div>

  const u = p.ultima_posicion
  const ultimo = p.deriva?.resultados.at(-1)
  const copiar = () => navigator.clipboard.writeText(p.texto).then(() => setCopiado(true))

  return (
    <div className="sar">
      <header className="sar-cab">
        <div>
          <div className="sar-titulo">PAQUETE SAR</div>
          <div className="sar-sub">{p.producto} · viaje {p.viaje_id} · generado {api.hora(p.generado)}</div>
        </div>
        <div className="estado" style={{ background: '#ff3b3b' }}>{p.estado.replace('_', ' ')}</div>
      </header>

      <section className="sar-grande">
        <div><span>Embarcación</span>{p.embarcacion.nombre ?? '—'}</div>
        <div><span>A bordo</span>{p.tripulantes} {p.tripulantes === 1 ? 'persona' : 'personas'}</div>
        <div><span>Último contacto</span>{api.hora(p.ultimo_contacto)}</div>
      </section>

      <section className="sar-pos">
        <span>Última posición {u.ts ? `(${api.hora(u.ts)})` : `— ${u.fuente}`}</span>
        <div className="sar-coord">{coord(u.lat, u.lon)}</div>
        <small>{u.lat.toFixed(4)}, {u.lon.toFixed(4)}</small>
        {ultimo && (
          <div className="sar-deriva">
            Zona de búsqueda probable a +{ultimo.horas} h: centro {coord(ultimo.centro[0], ultimo.centro[1])}
          </div>
        )}
      </section>

      <dl className="sar-datos">
        <dt>Matrícula</dt><dd>{p.embarcacion.matricula ?? '—'}</dd>
        <dt>Color / eslora</dt><dd>{[p.embarcacion.color, p.embarcacion.eslora_m && `${p.embarcacion.eslora_m} m`].filter(Boolean).join(' · ') || '—'}</dd>
        <dt>Patrón</dt><dd>{p.patron ? `${p.patron.nombre} · ${p.patron.telefono}` : '—'}</dd>
        <dt>Zarpó de</dt><dd>{p.caleta ? `${p.caleta.nombre} (Capitanía de ${p.caleta.capitania})` : '—'} a las {api.hora(p.zarpe)}</dd>
        <dt>Zona declarada</dt><dd>{p.zona_declarada.descripcion}</dd>
        <dt>Regreso estimado</dt><dd>{api.hora(p.eta)}</dd>
        <dt>Check-ins</dt><dd>{p.checkins.map((c) => api.hora(c.ts)).join(', ') || 'ninguno'}</dd>
        <dt>Riesgo al zarpar</dt><dd>{p.riesgo.semaforo ? `${p.riesgo.semaforo} — ${p.riesgo.razon ?? ''}` : '—'}</dd>
        <dt>Contactos</dt><dd>{p.contactos.map((c) => `${c.nombre} (${c.relacion}) ${c.telefono}`).join(' · ') || '—'}</dd>
      </dl>

      <section className="sar-texto">
        <div className="sar-acciones">
          <b>Texto para leer por teléfono</b>
          <button onClick={copiar}>{copiado ? 'Copiado ✓' : 'Copiar'}</button>
          <button onClick={() => window.print()}>Imprimir</button>
        </div>
        <pre>{p.texto}</pre>
      </section>
      <p className="sar-nota">Pirigüín no llama a números de emergencia. Una persona debe llamar a la Armada (137) con estos datos.</p>
    </div>
  )
}
