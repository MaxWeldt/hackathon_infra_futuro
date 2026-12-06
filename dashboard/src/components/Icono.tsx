// Íconos de la consola: trazos propios, 24×24, mismo grosor (1.75) y puntas redondas.
// ponytail: un puñado de íconos dibujados a mano; si pasan de ~20, evaluar una librería con el equipo.
const TRAZOS = {
  globoAlerta: <><path d="M4.5 4h15A1.5 1.5 0 0 1 21 5.5v10a1.5 1.5 0 0 1-1.5 1.5H11l-5 4v-4H4.5A1.5 1.5 0 0 1 3 15.5v-10A1.5 1.5 0 0 1 4.5 4Z" /><path d="M12 7.8v4.4" /><path d="M12 14.6v.1" /></>,
  globoOk: <><path d="M4.5 4h15A1.5 1.5 0 0 1 21 5.5v10a1.5 1.5 0 0 1-1.5 1.5H11l-5 4v-4H4.5A1.5 1.5 0 0 1 3 15.5v-10A1.5 1.5 0 0 1 4.5 4Z" /><path d="m8.5 10.6 2.4 2.4 4.6-4.6" /></>,
  mar: <><path d="M3 14c2.5-2 5-2 7.5 0s5 2 7.5 0 3-1.6 3-1.6" /><path d="M3 19c2.5-2 5-2 7.5 0s5 2 7.5 0 3-1.6 3-1.6" /><path d="M12 3v7" /><path d="m8.5 6.5 3.5-3.5 3.5 3.5" /></>,
  alerta: <><path d="M12 3.5 2.8 19.5h18.4L12 3.5Z" /><path d="M12 10v4" /><path d="M12 17.2v.1" /></>,
  ajustes: <><circle cx="12" cy="12" r="3" /><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1 7 17M17 7l2.1-2.1" /></>,
  atras: <><path d="M15 6l-6 6 6 6" /></>,
  cerrar: <><path d="M6 6l12 12" /><path d="M18 6 6 18" /></>,
  viento: <><path d="M3 8h11a2.5 2.5 0 1 0-2.5-2.5" /><path d="M3 12h16a2.5 2.5 0 1 1-2.5 2.5" /><path d="M3 16h7" /></>,
  corriente: <><path d="M2.5 8c2 0 2-1.5 4-1.5S8.5 8 10.5 8s2-1.5 4-1.5S16.5 8 18.5 8s2-1.5 3-1.5" /><path d="M2.5 13c2 0 2-1.5 4-1.5s2 1.5 4 1.5 2-1.5 4-1.5 2 1.5 4 1.5 2-1.5 3-1.5" /><path d="M2.5 18c2 0 2-1.5 4-1.5s2 1.5 4 1.5 2-1.5 4-1.5 2 1.5 4 1.5 2-1.5 3-1.5" /></>,
  documento: <><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8l-5-5Z" /><path d="M14 3v5h5" /><path d="M9 13h6" /><path d="M9 17h4" /></>,
  escudo: <><path d="M12 3 5 6v5.5c0 4.3 3 7.7 7 9.5 4-1.8 7-5.2 7-9.5V6l-7-3Z" /><path d="m9 12 2.2 2.2L15.5 10" /></>,
  reiniciar: <><path d="M4 12a8 8 0 1 0 2.4-5.7" /><path d="M4 4v4.5h4.5" /></>,
  silencio: <><path d="M11 5 6.5 8.5H3.5v7h3L11 19V5Z" /><path d="m16 9.5 5 5" /><path d="m21 9.5-5 5" /></>,
  escalar: <><path d="M12 19V5" /><path d="m6 11 6-6 6 6" /></>,
  senal: <><circle cx="12" cy="12" r="2" /><path d="M8.2 15.8a5.4 5.4 0 0 1 0-7.6" /><path d="M15.8 8.2a5.4 5.4 0 0 1 0 7.6" /><path d="M5.3 18.7a9.5 9.5 0 0 1 0-13.4" /><path d="M18.7 5.3a9.5 9.5 0 0 1 0 13.4" /></>,
  sinConexion: <><path d="M2 2l20 20" /><path d="M8.5 16.5a5 5 0 0 1 7 0" /><path d="M5 12.9a10 10 0 0 1 5.2-2.7" /><path d="M14 10.2a10 10 0 0 1 5 2.7" /><path d="M12 20h.01" /></>,
  camara: <><path d="M4.5 7.5h2.8L9 5h6l1.7 2.5h2.8A1.5 1.5 0 0 1 21 9v9a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 18V9a1.5 1.5 0 0 1 1.5-1.5Z" /><circle cx="12" cy="13.2" r="3.5" /></>,
  externo: <><path d="M14 4h6v6" /><path d="M20 4l-9 9" /><path d="M18 14v4a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4" /></>,
}

export type NombreIcono = keyof typeof TRAZOS

export default function Icono({ nombre, size = 18, className }: { nombre: NombreIcono; size?: number; className?: string }) {
  return (
    <svg className={className} width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth={1.75} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      {TRAZOS[nombre]}
    </svg>
  )
}
