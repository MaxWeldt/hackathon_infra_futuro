// Zona de búsqueda por deriva (contrato 8.4). Animación 1h → 3h → 6h queda para T-R5.
import { Polygon } from 'react-leaflet'
import type { Deriva } from './api'

export default function ZonaBusqueda({ deriva_json }: { deriva_json: Deriva | string | null }) {
  const d: Deriva | null = typeof deriva_json === 'string' ? JSON.parse(deriva_json) : deriva_json
  if (!d) return null
  return (
    <>
      {d.resultados.map((r) => (
        <Polygon key={`90-${r.horas}`} positions={r.poligono_90} pathOptions={{ color: '#ff3b3b', weight: 1, fillOpacity: 0.12 }} />
      ))}
      {d.resultados.map((r) => (
        <Polygon key={`50-${r.horas}`} positions={r.poligono_50} pathOptions={{ color: '#ff3b3b', weight: 2, fillOpacity: 0.35 }} />
      ))}
    </>
  )
}
