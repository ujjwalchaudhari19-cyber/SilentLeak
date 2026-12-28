import React, {useEffect, useState} from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource-variable/geist'
import '@fontsource-variable/source-serif-4'
import './style.css'
import App from './App'
import Landing from './Landing'
import './workspace.css'
import './auth.css'

function Site() {
  const [route, setRoute] = useState(location.hash.slice(1))
  const isDashboard = ['dashboard', 'login', 'upload'].includes(route)
  const [visited, setVisited] = useState(isDashboard)
  useEffect(() => {
    const navigate = () => setRoute(location.hash.slice(1))
    window.addEventListener('hashchange', navigate)
    return () => window.removeEventListener('hashchange', navigate)
  }, [])
  useEffect(() => {
    document.title = route === 'login' ? 'Sign in · SilentLeak' : isDashboard ? 'SilentLeak · Revenue alerts' : 'SilentLeak · Payment leak detection'
    if (isDashboard) {
      setVisited(true)
      window.scrollTo(0, 0)
    }
  }, [isDashboard, route])
  function finishEntry() {
    history.replaceState(null, '', '#dashboard')
    setRoute('dashboard')
  }
  return <>
    {!isDashboard && <Landing open={page => { location.hash = page }}/>}
    {(isDashboard || visited) && <div hidden={!isDashboard}><App route={route} finishEntry={finishEntry}/></div>}
  </>
}

createRoot(document.getElementById('root')).render(<Site />)
