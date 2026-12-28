import React, {useEffect, useState} from 'react'
import App from './App'
import Landing from './Landing'

export default function Site({initialRoute = location.hash.slice(1)}) {
  const [route, setRoute] = useState(initialRoute)
  const isDashboard = route === 'dashboard' || route === 'upload'
  const showApp = isDashboard || route === 'login'
  const [visited, setVisited] = useState(showApp)
  useEffect(() => {
    const navigate = () => setRoute(location.hash.slice(1))
    window.addEventListener('hashchange', navigate)
    return () => window.removeEventListener('hashchange', navigate)
  }, [])
  useEffect(() => {
    document.title = route === 'login' ? 'Sign in · SilentLeak' : isDashboard ? 'SilentLeak · Revenue alerts' : 'SilentLeak · Payment leak detection'
    if (showApp) setVisited(true)
    if (isDashboard) window.scrollTo(0, 0)
  }, [isDashboard, route, showApp])
  function replaceRoute(next) {
    history.replaceState(null, '', '#' + next)
    setRoute(next)
  }
  return <>
    {!isDashboard && <Landing open={page => { location.hash = page }}/>}
    {(showApp || visited) && <div hidden={!showApp}>
      <App route={route} finishEntry={() => replaceRoute('dashboard')} dismissEntry={() => replaceRoute('top')}/>
    </div>}
  </>
}
