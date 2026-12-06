// Coordenadas para dictar por teléfono/radio y radio de la zona de búsqueda.
// Chequeo rápido: node dashboard/geo.check.ts

type LatLon = [number, number]

const partes = (v: number) => {
  const g = Math.floor(Math.abs(v))
  const m = Math.round((Math.abs(v) - g) * 600) / 10 // minutos con 1 decimal
  return m === 60 ? { g: g + 1, m: 0 } : { g, m }
}
const coma = (x: number) => x.toFixed(1).replace('.', ',')

/** -36.64 → "36° 38,4′ S" */
// Caleta del piloto: Tongoy (bahía de Tongoy, Coquimbo)
export const CALETA = { nombre: 'Tongoy', lat: -30.2563, lon: -71.4993 }

export const gm = (v: number, pos: string, neg: string) => {
  const { g, m } = partes(v)
  return `${g}° ${coma(m)}′ ${v < 0 ? neg : pos}`
}
export const latGM = (lat: number) => gm(lat, 'N', 'S')
export const lonGM = (lon: number) => gm(lon, 'E', 'O')

/** -36.64 → "36 grados 38,4 minutos sur" */
const palabras = (v: number, pos: string, neg: string) => {
  const { g, m } = partes(v)
  return `${g} grados ${coma(m)} minutos ${v < 0 ? neg : pos}`
}
export const coordPalabras = (lat: number, lon: number) => `${palabras(lat, 'norte', 'sur')}, ${palabras(lon, 'este', 'oeste')}`

/** Distancia en km (haversine) */
export const distKm = ([a, b]: LatLon, [c, d]: LatLon) => {
  const r = Math.PI / 180
  const h = Math.sin(((c - a) * r) / 2) ** 2 + Math.cos(a * r) * Math.cos(c * r) * Math.sin(((d - b) * r) / 2) ** 2
  return 2 * 6371 * Math.asin(Math.sqrt(h))
}

/** Radio del polígono: distancia máxima del centro a sus vértices */
export const radioKm = (centro: LatLon, poligono: LatLon[]) => Math.max(0, ...poligono.map((p) => distKm(centro, p)))

export const kmTexto = (km: number) => coma(km)
