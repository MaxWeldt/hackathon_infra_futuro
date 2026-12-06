// Partículas de viento o corriente sobre el mapa Leaflet, en un panel propio DEBAJO de botes y ZonaBusqueda.
// Mismo motor que el globo (particulas.ts). Si el JSON no carga, no dibuja nada y el mapa sigue igual.
import { useEffect, useState } from 'react'
import L from 'leaflet'
import { useMap } from 'react-leaflet'
import { animar, cargarCampo, type Campo } from './particulas'

export type TipoCapa = 'viento' | 'corriente'
// detalle 0,05° alrededor de Tongoy y, al alejar el zoom, la región Caldera→San Antonio a 0,25°
const ARCHIVOS: Record<TipoCapa, string[]> = {
  viento: ['/data/viento_caleta.json', '/data/viento_region.json'],
  corriente: ['/data/corriente_caleta.json', '/data/corriente_region.json'],
}
/** Límites del mapa = área de la región: no se puede alejar ni arrastrar más allá de donde hay datos */
export const LIMITES: [[number, number], [number, number]] = [[-33.5, -74.5], [-27, -70.5]]
export const ZOOM_MIN = 9 // a zoom 8 la pantalla ya es más ancha que la región y se ven bordes sin datos
// La corriente es ~20 veces más lenta que el viento: se exagera su velocidad visual y se ajustan los cortes de color
const AJUSTE: Record<TipoCapa, { escala: number; cortes: [number, number, number]; n: number }> = {
  viento: { escala: 1, cortes: [3, 7, 12], n: 1800 },
  corriente: { escala: 15, cortes: [0.1, 0.25, 0.45], n: 1400 },
}
const PX_POR_FRAME_10MS = 1.2
const cache = new Map<TipoCapa, Promise<Campo[]>>()

export default function CapaParticulas({ tipo }: { tipo: TipoCapa }) {
  const map = useMap()
  const [campos, setCampos] = useState<Campo[]>([])

  useEffect(() => {
    let vivo = true
    // un archivo que falla se descarta; sin ninguno, no hay partículas y el mapa sigue igual
    if (!cache.has(tipo)) cache.set(tipo, Promise.all(ARCHIVOS[tipo].map(cargarCampo)).then((cs) => cs.filter((c): c is Campo => !!c)))
    cache.get(tipo)!.then((cs) => vivo && setCampos(cs))
    return () => { vivo = false }
  }, [tipo])

  useEffect(() => {
    if (!campos.length) return
    const pane = map.getPane('particulas') ?? map.createPane('particulas')
    pane.style.zIndex = '350' // tiles 200 < partículas < overlays (botes, zona) 400
    pane.style.pointerEvents = 'none'
    const canvas = L.DomUtil.create('canvas', 'capa-particulas', pane)
    const dpr = Math.min(2, window.devicePixelRatio || 1)
    const aj = AJUSTE[tipo]
    const kZoom = () => (aj.escala * PX_POR_FRAME_10MS) / 10 / ((256 * 2 ** map.getZoom()) / 360)

    const ubicar = () => {
      const s = map.getSize()
      canvas.width = s.x * dpr
      canvas.height = s.y * dpr
      canvas.style.width = `${s.x}px`
      canvas.style.height = `${s.y}px`
      L.DomUtil.setPosition(canvas, map.containerPointToLayerPoint([0, 0])) // el panel se mueve con el mapa
    }
    ubicar()

    const anim = animar({
      canvas, campos, n: aj.n, cortes: aj.cortes, gradosPorFrame: kZoom(),
      proyectar: (lon, lat) => {
        const p = map.latLngToContainerPoint([lat, lon])
        return [p.x * dpr, p.y * dpr]
      },
      nacer: () => {
        const s = map.getSize()
        const ll = map.containerPointToLatLng([Math.random() * s.x, Math.random() * s.y])
        return [ll.lng, ll.lat]
      },
    })

    // al mover o hacer zoom: pausar y borrar; al soltar: reubicar, ajustar velocidad al zoom y seguir
    const pausar = () => anim.pausar()
    const seguir = () => { ubicar(); anim.opciones.gradosPorFrame = kZoom(); anim.reanudar() }
    map.on('movestart zoomstart', pausar)
    map.on('moveend zoomend resize', seguir)
    return () => {
      map.off('movestart zoomstart', pausar)
      map.off('moveend zoomend resize', seguir)
      anim.detener()
      canvas.remove()
    }
  }, [campos, map, tipo])

  return null
}
