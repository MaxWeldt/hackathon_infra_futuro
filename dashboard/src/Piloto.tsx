// Overlay del primer piloto real (Caleta Tongoy) para el pitch: foto → zoom al celular → captura del chat.
// Se abre con el botón "Piloto" del menú o con la tecla P; clic / Enter / → avanza; Esc cierra.
// Las imágenes viven en dashboard/public/ (piloto-tongoy.jpeg y piloto-chat.png).
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import Icono from './components/Icono'
import './Piloto.css'

const FOTO = '/piloto-tongoy.jpeg'
const CHAT = '/piloto-chat.png'
// Recorte de la foto que corresponde a piloto-chat.png (fracciones de ancho/alto de la foto), medido por
// template matching: con esto el zoom termina justo donde aparece la captura y el crossfade no salta.
// Si se cambia piloto-chat.png por otro recorte, ajustar estos 4 números.
const RECORTE = { x0: 0.4367, y0: 0.315, x1: 0.7849, y1: 0.5865 }
const AUTO_ZOOM_MS = 1500
const ZOOM_MS = 1200 // = transition del transform en Piloto.css
const FADE_MS = 400 // = transition de opacidad en Piloto.css

// foto → zoom → chat → volviendo → foto
type Fase = 'foto' | 'zoom' | 'chat' | 'volviendo'

const escribiendo = (t: EventTarget | null) =>
  t instanceof HTMLElement && (t.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(t.tagName))

export default function Piloto({ abierto, onCambiar }: { abierto: boolean; onCambiar: (abierto: boolean) => void }) {
  const [fase, setFase] = useState<Fase>('foto')
  const [zoom, setZoom] = useState('') // transform de la foto cuando está acercada
  const [falta, setFalta] = useState(false) // las imágenes no están en public/ (p. ej. otro PC)
  const foto = useRef<HTMLImageElement>(null)
  const chat = useRef<HTMLImageElement>(null)
  const escena = useRef<HTMLDivElement>(null)
  const raiz = useRef<HTMLDivElement>(null)
  const antes = useRef<HTMLElement | null>(null) // quién tenía el foco al abrir (se le devuelve al cerrar)
  const timers = useRef<ReturnType<typeof setTimeout>[]>([])

  const despues = (ms: number, f: () => void) => { timers.current.push(setTimeout(f, ms)) }
  const limpiar = () => { timers.current.forEach(clearTimeout); timers.current = [] }

  // Transform que lleva el recorte de la foto (contain dentro de la escena) exactamente sobre la captura centrada.
  // La <img> llena la escena y su transform-origin es 0 0: un punto p de la <img> queda en t + k·p.
  const medir = useCallback(() => {
    const f = foto.current, c = chat.current, e = escena.current
    if (!f?.naturalWidth || !c || !e) return
    const caja = e.getBoundingClientRect() // = caja de la foto sin transform
    const s = Math.min(caja.width / f.naturalWidth, caja.height / f.naturalHeight)
    const w = f.naturalWidth * s, h = f.naturalHeight * s
    const ex = (caja.width - w) / 2 + RECORTE.x0 * w // esquina del recorte, en coordenadas de la <img>
    const ey = (caja.height - h) / 2 + RECORTE.y0 * h
    const destino = c.getBoundingClientRect()
    const k = destino.height / ((RECORTE.y1 - RECORTE.y0) * h)
    setZoom(`translate(${destino.left - caja.left - k * ex}px, ${destino.top - caja.top - k * ey}px) scale(${k})`)
  }, [])

  // Al abrir: foto completa y, a los 1,5 s, el zoom (solo la primera vez; al volver se espera un clic)
  useEffect(() => {
    if (!abierto) return
    antes.current = document.activeElement instanceof HTMLElement ? document.activeElement : null
    raiz.current?.focus()
    despues(AUTO_ZOOM_MS, () => setFase((x) => (x === 'foto' ? 'zoom' : x)))
    return limpiar
  }, [abierto])

  useLayoutEffect(() => {
    if (!abierto) return
    medir()
    addEventListener('resize', medir)
    return () => removeEventListener('resize', medir)
  }, [abierto, medir])

  // Encadenar las fases con los mismos tiempos que las transiciones CSS
  useEffect(() => {
    if (fase === 'zoom') despues(ZOOM_MS, () => setFase('chat'))
    if (fase === 'volviendo') despues(FADE_MS, () => setFase('foto'))
  }, [fase])

  const avanzar = useCallback(() => {
    setFase((x) => (x === 'foto' ? 'zoom' : x === 'chat' ? 'volviendo' : x)) // durante una animación, nada
  }, [])

  const cerrar = useCallback(() => {
    limpiar()
    setFase('foto') // la próxima vez parte de la foto completa
    setFalta(false)
    onCambiar(false)
    antes.current?.focus()
  }, [onCambiar])

  // Teclado: P abre (si no se está escribiendo); con el overlay abierto, Enter / → avanzan y Esc cierra
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey) return
      if (!abierto) {
        if (e.key.toLowerCase() === 'p' && !escribiendo(e.target)) {
          e.preventDefault()
          onCambiar(true)
        }
        return
      }
      if (e.key === 'Escape') cerrar()
      else if (e.key === 'Enter' || e.key === 'ArrowRight') avanzar()
      else return
      e.preventDefault()
      e.stopPropagation()
    }
    addEventListener('keydown', k, true) // en captura: antes que los atajos del resto de la consola
    return () => removeEventListener('keydown', k, true)
  }, [abierto, avanzar, cerrar, onCambiar])

  if (!abierto) return null
  const acercada = fase !== 'foto'
  return (
    <div ref={raiz} className={`piloto fase-${fase}`} role="dialog" aria-modal="true" aria-label="Piloto real en Caleta Tongoy"
      tabIndex={-1} onClick={avanzar}>
      <div ref={escena} className="piloto-escena">
        <img ref={foto} className="piloto-foto" src={FOTO} alt="Pescador en un bote en Caleta Tongoy mostrando el chat con Pirigüín en su celular"
          style={{ transform: acercada ? zoom : 'none' }} onLoad={medir} onError={() => setFalta(true)} decoding="async" />
      </div>
      <img ref={chat} className="piloto-chat" src={CHAT} alt="Chat con Pirigüín en el celular del pescador"
        onLoad={medir} onError={() => setFalta(true)} decoding="async" />
      <div className="piloto-pie">
        <p className="piloto-titulo">Piloto real · Caleta Tongoy · Hoy 06:49</p>
        <p className="piloto-sub">Pescador registrando su zarpe con Pirigüín por chat</p>
      </div>
      {falta && <p className="piloto-falta">Faltan las imágenes del piloto en dashboard/public/ (piloto-tongoy.jpeg y piloto-chat.png)</p>}
      <button className="btn-icono piloto-cerrar" aria-label="Cerrar (Esc)" onClick={(e) => { e.stopPropagation(); cerrar() }}>
        <Icono nombre="cerrar" size={26} />
      </button>
    </div>
  )
}
