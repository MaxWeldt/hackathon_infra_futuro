// Chequeo de la interpolación de src/particulas.ts: node dashboard/particulas.check.ts
import { muestrear, rellenarCosta, type Campo } from './src/particulas.ts'

const ok = (c: boolean, m: string) => { if (!c) throw new Error(m) }
const cerca = (a: number, b: number) => Math.abs(a - b) < 1e-9
// Grilla 2×2 regional: lon -74..-73, lat -36..-37 (norte→sur). u = 0,1,2,3 en las esquinas; v = 10× u
const reg: Campo = { nx: 2, ny: 2, lo1: -74, la1: -36, dx: 1, dy: 1, u: [0, 1, 2, 3], v: [0, 10, 20, 30], global: false }
ok(cerca(muestrear(reg, -74, -36)![0], 0), 'esquina NO')
ok(cerca(muestrear(reg, -73, -37)![0], 3), 'esquina SE')
ok(cerca(muestrear(reg, -73.5, -36.5)![0], 1.5) && cerca(muestrear(reg, -73.5, -36.5)![1], 15), 'centro bilineal')
ok(muestrear(reg, -72.5, -36.5) === null, 'fuera de la grilla → null')
ok(muestrear({ ...reg, u: [0, null, 2, 3] }, -73.5, -36.5) === null, 'esquina sin dato → null')
// Global: lon da la vuelta (lo1 = -180, nx·dx = 360)
const glob: Campo = { nx: 4, ny: 2, lo1: -180, la1: 0, dx: 90, dy: 90, u: [0, 0, 0, 8, 0, 0, 0, 8], v: [0, 0, 0, 0, 0, 0, 0, 0], global: true }
ok(cerca(muestrear(glob, 135, 0)![0], 4), 'entre lon 90 y 180 (= -180) envuelve')
ok(cerca(muestrear(glob, 90 - 720, 0)![0], 8), 'longitudes fuera de rango se normalizan (-630 ≡ 90)')
// Relleno de costa: el null del medio toma el promedio de sus vecinos; 2×1 → la esquina sin vecinos con dato sigue null
const costa: Campo = { nx: 3, ny: 1, lo1: 0, la1: 0, dx: 1, dy: 1, u: [2, null, 4], v: [0, null, 0], global: false }
rellenarCosta(costa, 1)
ok(costa.u[1] === 3, 'relleno = promedio de vecinos')
const lejos: Campo = { nx: 3, ny: 1, lo1: 0, la1: 0, dx: 1, dy: 1, u: [1, null, null], v: [1, null, null], global: false }
rellenarCosta(lejos, 1)
ok(lejos.u[1] === 1 && lejos.u[2] === null, 'una pasada solo avanza una celda')
console.log('particulas.ts OK')
