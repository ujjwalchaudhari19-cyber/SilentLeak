import React from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource-variable/geist'
import '@fontsource-variable/source-serif-4'
import './style.css'
import Site from './Site'
import './workspace.css'
import './auth.css'

createRoot(document.getElementById('root')).render(<Site />)
