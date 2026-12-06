// Chequeo de src/geo.ts sin framework: node dashboard/geo.check.ts
import { coordPalabras, distKm, latGM, lonGM, radioKm } from './src/geo.ts'

const ok = (c: boolean, m: string) => { if (!c) throw new Error(m) }
ok(latGM(-36.64) === '36° 38,4′ S', latGM(-36.64))
ok(lonGM(-73.3433) === '73° 20,6′ O', lonGM(-73.3433))
ok(latGM(-36.99999) === '37° 0,0′ S', 'redondeo a 60 minutos: ' + latGM(-36.99999))
ok(coordPalabras(-36.64, -73.3433) === '36 grados 38,4 minutos sur, 73 grados 20,6 minutos oeste', coordPalabras(-36.64, -73.3433))
ok(Math.abs(distKm([-36.6, -73.3], [-36.7, -73.3]) - 11.12) < 0.05, '0,1° de latitud ≈ 11,1 km')
ok(Math.abs(radioKm([0, 0], [[0, 0.1], [0.05, 0], [0, -0.02]]) - 11.12) < 0.05, 'radio = vértice más lejano')
console.log('geo.ts OK')
