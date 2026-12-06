// Motor de partículas de viento/corriente (uno solo para el globo y para el mapa Leaflet).
// Campos en formato leaflet-velocity (scripts/generar_campos.py): [U, V], data norte→sur y oeste→este, m/s, null = sin dato.

export interface Campo {
  nx: number; ny: number; lo1: number; la1: number; dx: number; dy: number
  u: (number | null)[]; v: (number | null)[]
  global: boolean // la grilla da la vuelta completa en longitud
}

type Registro = { header: { nx: number; ny: number; lo1: number; la1: number; dx: number; dy: number }; data: (number | null)[] }

/** Carga un campo; si falla devuelve null (el mapa sigue funcionando sin partículas). */
export async function cargarCampo(url: string): Promise<Campo | null> {
  try {
    const r = await fetch(url, { headers: { 'ngrok-skip-browser-warning': 'true' } }) // sin esto, ngrok responde su aviso HTML
    if (!r.ok) return null
    const [U, V] = (await r.json()) as Registro[]
    const h = U.header
    const c = { ...h, u: U.data, v: V.data, global: Math.round(h.nx * h.dx) >= 360 }
    rellenarCosta(c, 2)
    return c
  } catch {
    return null
  }
}

/** Open-Meteo deja null las celdas que tocan la costa y la bilineal necesita 4 esquinas: sin esto queda una
 *  franja de mar sin partículas. Cada pasada llena los null que tienen vecinos con dato (promedio de los 8 vecinos). */
export function rellenarCosta(c: Campo, pasadas: number) {
  for (let k = 0; k < pasadas; k++) {
    const u = [...c.u], v = [...c.v]
    for (let y = 0; y < c.ny; y++) for (let x = 0; x < c.nx; x++) {
      const i = y * c.nx + x
      if (c.u[i] != null) continue
      let su = 0, sv = 0, n = 0
      for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) {
        const yy = y + dy, xx = x + dx
        if (yy < 0 || yy >= c.ny || xx < 0 || xx >= c.nx) continue
        const j = yy * c.nx + xx
        if (c.u[j] != null && c.v[j] != null) { su += c.u[j]!; sv += c.v[j]!; n++ }
      }
      if (n) { u[i] = su / n; v[i] = sv / n }
    }
    c.u = u; c.v = v
  }
}

/** Interpolación bilineal de (u, v) en m/s; null fuera de la grilla o si falta alguna esquina. */
export function muestrear(c: Campo, lon: number, lat: number): [number, number] | null {
  let x = (lon - c.lo1) / c.dx
  const y = (c.la1 - lat) / c.dy
  if (c.global) x = ((x % c.nx) + c.nx) % c.nx
  if (y < 0 || y > c.ny - 1 || x < 0 || (!c.global && x > c.nx - 1)) return null
  const x0 = Math.floor(x), y0 = Math.floor(y)
  const x1 = c.global ? (x0 + 1) % c.nx : Math.min(x0 + 1, c.nx - 1)
  const y1 = Math.min(y0 + 1, c.ny - 1)
  const fx = x - x0, fy = y - y0
  const i00 = y0 * c.nx + x0, i10 = y0 * c.nx + x1, i01 = y1 * c.nx + x0, i11 = y1 * c.nx + x1
  const u = [c.u[i00], c.u[i10], c.u[i01], c.u[i11]]
  const v = [c.v[i00], c.v[i10], c.v[i01], c.v[i11]]
  if (u.some((a) => a == null) || v.some((a) => a == null)) return null
  const bil = (a: (number | null)[]) => (a[0]! * (1 - fx) + a[1]! * fx) * (1 - fy) + (a[2]! * (1 - fx) + a[3]! * fx) * fy
  return [bil(u), bil(v)]
}

// Escala verde agua por velocidad (lento → rápido)
export const COLORES = ['#0E3B4A', '#1F8F80', '#3CC4AE', '#9BEADB']

export interface Opciones {
  canvas: HTMLCanvasElement
  /** en orden de preferencia: se usa el primero que tenga dato (detalle de la caleta → región) */
  campos: Campo[]
  n: number
  /** lon/lat → píxeles del canvas, o null si no se ve (p. ej. el otro lado del globo) */
  proyectar: (lon: number, lat: number) => [number, number] | null
  /** dónde nace una partícula nueva [lon, lat] */
  nacer: () => [number, number]
  /** grados que avanza por frame una partícula a 1 m/s (se puede cambiar en vivo, p. ej. al hacer zoom) */
  gradosPorFrame: number
  /** cortes de velocidad (m/s) para los 4 colores */
  cortes?: [number, number, number]
}

interface P { lon: number; lat: number; edad: number; vida: number }

/** Arranca la animación. Devuelve controles; la cantidad de partículas baja sola si el fps cae de ~50. */
export function animar(o: Opciones) {
  const ctx = o.canvas.getContext('2d')!
  const cortes = o.cortes ?? [3, 7, 12]
  const nueva = (): P => {
    const [lon, lat] = o.nacer()
    return { lon, lat, edad: 0, vida: 40 + Math.random() * 80 }
  }
  let ps: P[] = Array.from({ length: o.n }, () => ({ ...nueva(), edad: Math.random() * 100 }))
  let raf = 0
  let pausado = false
  let frames = 0
  let tVentana = performance.now()

  const limpiar = () => ctx.clearRect(0, 0, o.canvas.width, o.canvas.height)

  const frame = (ahora: number) => {
    raf = requestAnimationFrame(frame)
    // fps: si en 2 s el promedio baja de 50, recortar 25% de partículas (mínimo 400)
    frames++
    if (ahora - tVentana > 2000) {
      const fps = (frames * 1000) / (ahora - tVentana)
      if (fps < 50 && ps.length > 400) ps = ps.slice(0, Math.max(400, Math.floor(ps.length * 0.75)))
      frames = 0
      tVentana = ahora
    }
    if (pausado) return

    // estelas: desvanecer lo dibujado (sirve sobre canvas transparente, encima del mapa)
    ctx.globalCompositeOperation = 'destination-in'
    ctx.fillStyle = 'rgba(0,0,0,0.92)'
    ctx.fillRect(0, 0, o.canvas.width, o.canvas.height)
    ctx.globalCompositeOperation = 'source-over'

    const lotes: number[][] = COLORES.map(() => [])
    for (const p of ps) {
      let w: [number, number] | null = null
      if (p.edad < p.vida) for (const c of o.campos) if ((w = muestrear(c, p.lon, p.lat))) break
      if (!w) { Object.assign(p, nueva()); continue }
      const a = o.proyectar(p.lon, p.lat)
      const k = o.gradosPorFrame
      p.lon += (w[0] * k) / Math.max(0.2, Math.cos((p.lat * Math.PI) / 180))
      p.lat += w[1] * k
      p.edad++
      const b = o.proyectar(p.lon, p.lat)
      if (!a || !b) continue
      const vel = Math.hypot(w[0], w[1])
      const i = vel < cortes[0] ? 0 : vel < cortes[1] ? 1 : vel < cortes[2] ? 2 : 3
      lotes[i].push(a[0], a[1], b[0], b[1])
    }
    ctx.lineWidth = 1.5
    lotes.forEach((seg, i) => {
      if (!seg.length) return
      ctx.strokeStyle = COLORES[i]
      ctx.beginPath()
      for (let j = 0; j < seg.length; j += 4) { ctx.moveTo(seg[j], seg[j + 1]); ctx.lineTo(seg[j + 2], seg[j + 3]) }
      ctx.stroke()
    })
  }
  raf = requestAnimationFrame(frame)

  return {
    opciones: o,
    /** pausa y borra (p. ej. mientras se arrastra o hace zoom el mapa) */
    pausar() { pausado = true; limpiar() },
    reanudar() { pausado = false; ps = ps.map(() => ({ ...nueva(), edad: Math.random() * 100 })) },
    detener() { cancelAnimationFrame(raf); limpiar() },
    get cantidad() { return ps.length },
  }
}
