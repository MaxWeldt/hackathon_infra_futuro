// Zona de búsqueda por deriva (contrato 8.4), animada 1 h → 3 h → 6 h. El paso lo maneja App (leyenda compartida).
import { CircleMarker, Polygon, Tooltip } from 'react-leaflet'
import type { Deriva, LatLon } from './api'

/** Vértice del polígono más alejado del centro: ahí va la hora (el borde hacia donde deriva) */
function bordeLejano(poligono: LatLon[], centro: LatLon): LatLon {
  const d = (p: LatLon) => (p[0] - centro[0]) ** 2 + ((p[1] - centro[1]) * Math.cos((centro[0] * Math.PI) / 180)) ** 2
  return poligono.reduce((a, b) => (d(b) > d(a) ? b : a))
}

export const PASO_MS = 1500
const PAUSA_PASOS = 2 // el último paso (6 h) se queda un rato más antes de reiniciar

// Índice del resultado a mostrar en el tick `t` (con pausa al final)
export const indicePaso = (t: number, n: number) => Math.min(t % (n + PAUSA_PASOS), n - 1)

const ROJO = getComputedStyle(document.documentElement).getPropertyValue('--rojo').trim()

/** saliendo: muestra el último paso y se desvanece (alerta recién resuelta) · horas: rotula cada contorno con su hora */
export default function ZonaBusqueda({ deriva_json, tick, etiqueta = false, saliendo = false, horas = false }: { deriva_json: Deriva | string | null; tick: number; etiqueta?: boolean; saliendo?: boolean; horas?: boolean }) {
  const d: Deriva | null = typeof deriva_json === 'string' ? JSON.parse(deriva_json) : deriva_json
  const n = d?.resultados.length ?? 0
  if (!d || n === 0) return null
  const i = saliendo ? n - 1 : indicePaso(tick, n)
  const className = saliendo ? 'zona-saliendo' : undefined
  const r = d.resultados[i]

  return (
    <>
      {/* pasos anteriores: solo el contorno, para que se vea cómo crece */}
      {d.resultados.slice(0, i).map((p) => (
        <Polygon key={`prev-${p.horas}`} positions={p.poligono_90} pathOptions={{ color: ROJO, weight: 1, dashArray: '4 6', fillOpacity: 0, className }} />
      ))}
      <Polygon key={`90-${r.horas}`} positions={r.poligono_90} pathOptions={{ color: ROJO, weight: 1, fillOpacity: 0.15, className }} />
      <Polygon key={`50-${r.horas}`} positions={r.poligono_50} pathOptions={{ color: ROJO, weight: 2, fillOpacity: 0.4, className }}>
        {etiqueta && !horas && <Tooltip permanent direction="center" className="etiqueta">+{r.horas} h</Tooltip>}
      </Polygon>
      {horas && d.resultados.slice(0, i + 1).map((p) => (
        // react-leaflet 5 no dibuja un Tooltip suelto: va colgado de un punto invisible en el borde del contorno
        <CircleMarker key={`h-${p.horas}`} center={bordeLejano(p.poligono_90, p.centro)} radius={0} interactive={false} pathOptions={{ opacity: 0, fillOpacity: 0 }}>
          <Tooltip permanent direction="right" offset={[4, 0]} className="etiqueta-hora">{p.horas} h</Tooltip>
        </CircleMarker>
      ))}
    </>
  )
}
