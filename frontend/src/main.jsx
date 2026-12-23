import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.jsx'
import { loadSettings, resolveTheme } from './lib/settings.js'

// Before the first picture, so the page never flashes in the wrong colours.
document.documentElement.dataset.theme = resolveTheme(loadSettings().theme)

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
