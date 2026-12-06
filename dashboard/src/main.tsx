import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource/space-grotesk/500.css'
import '@fontsource/space-grotesk/700.css'
import '@fontsource/jetbrains-mono/500.css'
import '@fontsource/jetbrains-mono/700.css'
import '@fontsource/inter/400.css'
import '@fontsource/inter/600.css'
import '@fontsource/inter/700.css'
import './index.css'
import App from './App.tsx'
import Sar from './Sar.tsx'

// ponytail: una sola ruta extra (/sar/:id), sin librería de rutas
const sar = location.pathname.match(/^\/sar\/(\d+)/)

createRoot(document.getElementById('root')!).render(
  <StrictMode>{sar ? <Sar id={Number(sar[1])} /> : <App />}</StrictMode>,
)
