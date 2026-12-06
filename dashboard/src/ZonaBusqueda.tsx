// Zona de búsqueda por deriva (contrato 8.4), animada 1 h → 3 h → 6 h en bucle.
import { useEffect, useState } from 'react'
import { Polygon, Tooltip } from 'react-leaflet'
import type { Deriva } from './api'

const PASO_MS = 1500
const PAUSA_PASOS = 2 // el último paso (6 h) se queda un rato más antes de reiniciar

export default function ZonaBusqueda({ deriva_json }: { deriva_json: Deriva | string | null }) {
  const d: Deriva | null = typeof deriva_json === 'string' ? JSON.parse(deriva_json) : deriva_json
  const n = d?.resultados.length ?? 0
  const [tick, setTick] = useState(0)

  useEffect(() => {
    const t = setInterval(() => setTick((x) => x + 1), PASO_MS)
    return () => clearInterval(t)
  }, [])

  if (!d || n === 0) return null
  const i = Math.min(tick % (n + PAUSA_PASOS), n - 1)
  const r = d.resultados[i]

  return (
    <>
      {/* pasos anteriores: solo el contorno, para que se vea cómo crece */}
      {d.resultados.slice(0, i).map((p) => (
        <Polygon key={`prev-${p.horas}`} positions={p.poligono_90} pathOptions={{ color: '#ff3b3b', weight: 1, dashArray: '4 6', fillOpacity: 0 }} />
      ))}
      <Polygon key={`90-${r.horas}`} positions={r.poligono_90} pathOptions={{ color: '#ff3b3b', weight: 1, fillOpacity: 0.15 }} />
      <Polygon key={`50-${r.horas}`} positions={r.poligono_50} pathOptions={{ color: '#ff3b3b', weight: 2, fillOpacity: 0.4 }}>
        <Tooltip permanent direction="center" className="etiqueta-deriva">+{r.horas} h</Tooltip>
      </Polygon>
    </>
  )
}
