import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import Sar from './Sar.tsx'

// ponytail: una sola ruta extra (/sar/:id), sin librería de rutas
const sar = location.pathname.match(/^\/sar\/(\d+)/)

createRoot(document.getElementById('root')!).render(
  <StrictMode>{sar ? <Sar id={Number(sar[1])} /> : <App />}</StrictMode>,
)
