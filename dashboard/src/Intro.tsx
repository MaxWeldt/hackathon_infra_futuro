// Pantalla de entrada (/bienvenida): globo con viento global en partículas → zoom a la caleta.
// Inspirado en earth.nullschool.net (no copia): colores y datos propios (scripts/generar_campos.py).
import { useEffect, useRef, useState } from 'react'
import { geoDistance, geoOrthographic, geoPath } from 'd3-geo'
import { feature } from 'topojson-client'
import type { Topology } from 'topojson-specification'
import land110 from 'world-atlas/land-110m.json'
import Logo from './components/Logo'
import { CALETA } from './geo'
import { animar, cargarCampo } from './particulas'
import './Intro.css'

const CALETA_LL: [number, number] = [CALETA.lon, CALETA.lat] // [lon, lat]
const TIERRA = feature(land110 as unknown as Topology, (land110 as unknown as Topology).objects.land)
const PX_POR_FRAME_10MS = 1.2 // una partícula a 10 m/s avanza ~1,2 px por frame
const DUR_MS = 2500
const easeCubicInOut = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2)

/** Escala ortográfica equivalente al zoom de Leaflet/Web Mercator en esa latitud (px por radián). */
const escalaDeZoom = (zoom: number, lat: number) => (256 * 2 ** zoom) / (2 * Math.PI) / Math.cos((lat * Math.PI) / 180)

export default function Intro({ onFin, zoomFinal }: { onFin: () => void; zoomFinal: number }) {
  const base = useRef<HTMLCanvasElement>(null)
  const capa = useRef<HTMLCanvasElement>(null)
  const entrar = useRef<(() => void) | null>(null)
  const [saliendo, setSaliendo] = useState(false)
  const [entrando, setEntrando] = useState(false)

  useEffect(() => {
    const cb = base.current!, cp = capa.current!
    const ctx = cb.getContext('2d')!
    const dpr = Math.min(2, window.devicePixelRatio || 1)
    const proj = geoOrthographic().clipAngle(90).precision(0.5)
    const path = geoPath(proj, ctx)
    let rot: [number, number] = [-CALETA_LL[0] + 120, 20] // parte mostrando el Pacífico, girando hacia Chile
    let radio = 0
    let arrastre: { x: number; y: number; rot: [number, number] } | null = null
    let vuelo: { t0: number; desde: [number, number]; s0: number; s1: number } | null = null
    let raf = 0
    let anim: ReturnType<typeof animar> | null = null
    let vivo = true
    let terminado = false

    const medir = () => {
      for (const c of [cb, cp]) {
        c.width = innerWidth * dpr
        c.height = innerHeight * dpr
      }
      radio = Math.min(innerWidth, innerHeight) * 0.42 * dpr
      if (!vuelo) proj.scale(radio)
      proj.translate([cb.width / 2, cb.height / 2])
    }
    medir()
    addEventListener('resize', medir)

    const dibujar = (ahora: number) => {
      raf = requestAnimationFrame(dibujar)
      if (vuelo) {
        const t = Math.min(1, (ahora - vuelo.t0) / DUR_MS)
        const e = easeCubicInOut(t)
        // giro por el camino corto en longitud
        const dl = ((-CALETA_LL[0] - vuelo.desde[0] + 540) % 360) - 180
        rot = [vuelo.desde[0] + dl * e, vuelo.desde[1] + (-CALETA_LL[1] - vuelo.desde[1]) * e]
        proj.scale(vuelo.s0 * (vuelo.s1 / vuelo.s0) ** e) // zoom geométrico: se siente parejo
        if (t === 1 && !terminado) { terminado = true; setSaliendo(true); setTimeout(onFin, 600) } // fundido al mapa
      } else if (!arrastre) {
        rot = [rot[0] + 0.06, rot[1]] // giro lento
      }
      proj.rotate(rot)
      if (anim) anim.opciones.gradosPorFrame = (PX_POR_FRAME_10MS / 10) / ((proj.scale() * Math.PI) / 180)

      ctx.clearRect(0, 0, cb.width, cb.height)
      ctx.beginPath(); path({ type: 'Sphere' }); ctx.fillStyle = '#0A1430'; ctx.fill()
      ctx.beginPath(); path(TIERRA); ctx.strokeStyle = 'rgba(255,255,255,0.35)'; ctx.lineWidth = 0.8 * dpr; ctx.stroke()
    }
    raf = requestAnimationFrame(dibujar)

    // Partículas: viento global (si el JSON no carga, el globo gira igual sin partículas)
    cargarCampo('/data/viento_global.json').then((campo) => {
      if (!campo || !vivo) return
      const centro = (): [number, number] => [-rot[0], -rot[1]]
      anim = animar({
        canvas: cp, campos: [campo], n: 3000, gradosPorFrame: 0.01,
        proyectar: (lon, lat) => (geoDistance([lon, lat], centro()) > Math.PI / 2 - 0.05 ? null : (proj([lon, lat]) as [number, number])),
        // nacer en un píxel al azar de la pantalla que caiga sobre el globo
        nacer: () => {
          for (let i = 0; i < 20; i++) {
            const p = proj.invert!([Math.random() * cp.width, Math.random() * cp.height])
            if (p && geoDistance(p, centro()) < Math.PI / 2 - 0.05) return p
          }
          return centro()
        },
      })
    })

    // Arrastrar para girar
    const abajo = (e: PointerEvent) => { if (!vuelo) arrastre = { x: e.clientX, y: e.clientY, rot } }
    const mover = (e: PointerEvent) => {
      if (!arrastre) return
      const k = 0.25 * (radio / dpr > 0 ? 400 / (radio / dpr) : 1)
      rot = [arrastre.rot[0] + (e.clientX - arrastre.x) * k, Math.max(-70, Math.min(70, arrastre.rot[1] - (e.clientY - arrastre.y) * k))]
    }
    const arriba = () => { arrastre = null }
    cp.addEventListener('pointerdown', abajo)
    addEventListener('pointermove', mover)
    addEventListener('pointerup', arriba)

    entrar.current = () => {
      if (vuelo) return
      arrastre = null
      vuelo = { t0: performance.now(), desde: rot, s0: proj.scale(), s1: escalaDeZoom(zoomFinal, CALETA_LL[1]) * dpr }
    }

    return () => {
      vivo = false
      cancelAnimationFrame(raf)
      anim?.detener()
      removeEventListener('resize', medir)
      removeEventListener('pointermove', mover)
      removeEventListener('pointerup', arriba)
    }
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className={`intro ${saliendo ? 'saliendo' : ''}`}>
      <canvas ref={base} className="intro-canvas" />
      <canvas ref={capa} className="intro-canvas intro-capa" />
      <div className={`intro-tarjeta ${entrando ? 'oculta' : ''}`}>
        <Logo size={44} />
        <p>Sindicato de Pescadores · Caleta {CALETA.nombre}</p>
        <button autoFocus onClick={() => { setEntrando(true); entrar.current?.() }}>Entrar</button>
      </div>
      <span className="intro-atribucion">Datos: Open-Meteo</span>
    </div>
  )
}
