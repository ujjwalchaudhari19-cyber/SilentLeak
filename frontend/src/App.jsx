import React, {useEffect, useMemo, useRef, useState} from 'react'
import {ArrowRight, PanelLeft, LayoutDashboard, Bell, CircleHelp, Settings} from 'lucide-react'
import {CalendarDays, FileUp, FlaskConical, X, Activity, ChartNoAxesColumn, History} from 'lucide-react'
import * as api from './api/client'
import {date, money, signed} from './format'
import Header from './components/Header'
import AuthDialog from './components/AuthDialog'
import UploadPanel from './components/UploadPanel'
import {IncidentList, Progress, DemoStore, DemoOutcome} from './components/Incidents'
import AlertsFeed from './components/AlertsFeed'
import FeedbackBar from './components/FeedbackBar'
import TicketPreview from './components/TicketPreview'
import TopLineVsSliceChart from './components/charts/TopLineVsSliceChart'
import BaselineBarChart from './components/charts/BaselineBarChart'
import AdtributorTree from './components/charts/AdtributorTree'
import ReplaySlider from './components/replay/ReplaySlider'
import {Ask,Regions} from './components/Insights'
import {FiveQuestionBrief, OverviewIntelligence} from './components/IntelligenceBrief'

function Investigation({alert:a, replay, replayError, tab, setTab}) {
  const tabs = [['Overview',Activity],['Baseline',ChartNoAxesColumn],['Replay',History]]
  return <article>
    <div className="summary">
      <div>
        <div className="meta"><span className="badge">{a.severity}</span>{a.trigger && <span>{a.trigger}</span>}<span>{a.attempts} attempts per day</span></div>
        <h2>{a.slice}</h2>
        <div className="change"><span>{signed(a.drop_pts)} percentage points</span><span>{signed(a.drop_pct)}% relative change</span></div>
      </div>
      <div className="amount"><small>Estimated daily loss</small><strong>{money(a.daily_loss_inr)}</strong></div>
    </div>
    <nav aria-label="Investigation view">
      {tabs.map(([name,Icon]) => <button key={name} aria-pressed={tab === name} onClick={() => setTab(name)}><Icon/>{name}</button>)}
    </nav>
    {tab === 'Overview' && <TopLineVsSliceChart storewideSeries={a.storewide_daily_series} sliceSeries={a.slice_daily_series} trigger={a.trigger} leakDates={a.leak_dates}/>}
    {tab === 'Baseline' && <BaselineBarChart baselineSeries={a.baseline_series} dailyLossInr={a.daily_loss_inr}/>}
    {tab === 'Replay' && (replayError ? <p role="alert">{replayError}</p> : <ReplaySlider alertId={a.alert_id} replayData={replay}/>)}
    <div className="foot"><span>Estimated loss over {a.leak_dates.length} days</span><b>{money(a.est_loss_min_inr)} – {money(a.est_loss_max_inr)}</b></div>
  </article>
}

export default function App({route, finishEntry, dismissEntry}) {
  const [session,setSession] = useState(null)
  const [authStep,setAuthStep] = useState('restoring')
  const [pending,setPending] = useState(null)
  const [authError,setAuthError] = useState('')
  const [tab,setTab] = useState('Overview')
  const [collapsed,setCollapsed] = useState(false)
  const [dense,setDense] = useState(()=>{
    try { return window.localStorage.getItem('compactAlerts')==='yes' }
    catch { return false }
  })
  const [updates,setUpdates] = useState(false)
  const [historyPending,setHistoryPending] = useState(false)
  useEffect(()=>{
    try { window.localStorage.setItem('compactAlerts',dense ? 'yes' : 'no') }
    catch { /* The preference stays in memory if storage is disabled. */ }
  },[dense])
  const [page,setPage] = useState('Overview')
  const [workspaces,setWorkspaces] = useState([])
  const [workspace,setWorkspace] = useState('')
  const [items,setItems] = useState([])
  const [original,setOriginal] = useState(null)
  const [demoScenario,setDemoScenario] = useState(null)
  const role = workspaces.find(choice => choice.id === workspace)?.role
  const canScan = !original && role === 'owner'
  const canReview = !!original || role === 'owner' || role === 'analyst'
  const [start,setStart] = useState('')
  const [ranking,setRanking] = useState('')
  const [verified,setVerified] = useState(null)
  const [alerts,setAlerts] = useState(null)
  const [dataEnd,setDataEnd] = useState(null)
  const [selected,select] = useState(null)
  const [revision,setRevision] = useState(0)
  const [replay,setReplay] = useState(null)
  const [replayError,setReplayError] = useState('')
  const [ticket,setTicket] = useState(null)
  const [modal,setModal] = useState(null)
  const [busy,setBusy] = useState('')
  const [error,setError] = useState('')
  const dialog = useRef(null)
  const signingOut = useRef(false)
  const item = items.find(i=>i.alert.alert_id===selected && i.alert.leak_dates[0]===start)
  const current = item?.alert
  const currentById = useMemo(() => new Map(items.filter(i => i.current).map(i => [i.alert.alert_id, i])), [items])
  const rankedItems = useMemo(() => (alerts || []).map(a => currentById.get(a.alert_id)).filter(Boolean), [alerts, currentById])
  const related = current ? items.filter(i=>i!==item && (i.alert.alert_id===selected ||
    (i.alert.leak_dates.some(d=>current.leak_dates.includes(d)) && i.alert.tags.some(t=>current.tags.includes(t))))) : []
  useEffect(()=>{
    if (!session || busy || original || !alerts || updates || historyPending || route!=='dashboard') return
    let active = true
    const timer = setInterval(async()=>{
      if (document.hidden) return
      try {
        const next = await api.history()
        if (active && JSON.stringify(next)!==JSON.stringify(items)) setUpdates(true)
      } catch { /* Preserve the current view until the next refresh. */ }
    },60000)
    return ()=>{active=false;clearInterval(timer)}
  },[session,busy,original,alerts,items,updates,historyPending,route])
  function openItem(row) {
    setRanking('')
    select(row.alert.alert_id)
    setStart(row.alert.leak_dates[0])
    setPage('Investigation')
    setTab('Overview')
    window.scrollTo(0,0)
  }
  async function reload(result) {
    const records = await api.history()
    display(result,records)
  }
  async function finishScan(result) {
    // The write has succeeded. Close the submission form before fetching
    // history so a failed read can never offer to repeat the write.
    display(result)
    setHistoryPending(true)
    close()
    await reload(result)
  }
  function simulate(scenario) {
    run('Scanning demo…',async()=>{
      const recovery = scenario === 'recovery' || scenario === 'recurrence'
      const monitoring = items.some(i => i.progress.stage === 'monitoring' || i.progress.stage === 'resolved')
      const linked = original && recovery && monitoring &&
        (demoScenario === 'release' || demoScenario === 'recovery')
      // Independent examples reuse dates and segment IDs. A new guest keeps
      // previous feedback and recovery checks out of the next example.
      const guest = linked ? null : await api.startDemo()
      let result
      try {
        if (recovery && !linked) {
          const {alerts: baseline} = await api.simulate('release')
          const incident = baseline[0]
          if (!incident) throw new Error('The recovery demo needs a starting incident.')
          await api.feedback(incident.alert_id, 'real_leak', incident.leak_dates[0])
          await api.change(incident, 'monitor', incident.leak_dates.at(-1))
          if (scenario === 'recurrence') await api.simulate('recovery')
        }
        result = scenario==='release' ? await api.scan(null) : await api.simulate(scenario)
      } catch (error) {
        if (guest) {
          await api.exitDemo(session)
          api.setWorkspace(workspace === workspaces[0]?.id ? '' : workspace)
        }
        throw error
      }
      if (guest) {
        if (!original) setOriginal({session, workspace, workspaces, dataEnd})
        setWorkspace('')
        setWorkspaces([])
        setSession(guest)
      }
      setDemoScenario(scenario)
      await finishScan(result)
    })
  }
  function exitDemo() {
    run('Restoring workspace…',async()=>{
      await api.exitDemo(original.session)
      const targetWorkspace = original.workspace === original.workspaces[0]?.id ? '' : original.workspace
      api.setWorkspace(targetWorkspace)
      try {
        const [result, records] = await Promise.all([api.feed(), api.history()])
        setWorkspace(original.workspace)
        setWorkspaces(original.workspaces)
        setSession(original.session)
        setOriginal(null)
        display({...result, data_end:original.dataEnd}, records)
      } catch (error) {
        if (error.code === 'WORKSPACE_DENIED') {
          api.setWorkspace('')
          await connect(original.session)
          return
        }
        api.restore(session)
        throw error
      }
    })
  }
  function show(name) {
    setError('')
    setModal(name)
    dialog.current?.showModal()
  }
  function openAccount() {
    setAuthError('')
    setModal('account')
  }
  function close() {
    if (route === 'upload') finishEntry()
    dialog.current?.close()
    setModal(null)
    setError('')
  }
  function display(result,records=[]) {
    setDataEnd(result?.data_end ?? null)
    setHistoryPending(false)
    setUpdates(false)
    setItems(records)
    setRanking('')
    setStart(result?.alerts[0]?.leak_dates[0] || '')
    setTab('Overview')
    setPage('Overview')
    setRevision(n => n + 1)
    setAlerts(result?.alerts ?? null)
    select(result?.alerts[0]?.alert_id || null)
    setReplay(null)
    setReplayError('')
  }
  async function run(label, task) {
    setBusy(label)
    setError('')
    try {
      await task()
    } catch (err) {
      if (err.code === 'WORKSPACE_DENIED' && !original) {
        try {
          api.setWorkspace('')
          const choices = await api.workspaces()
          const valid = choices.find(c => c.id === workspace)
          if (!valid) {
            setWorkspaces(choices)
            setWorkspace(choices[0]?.id || '')
            const [result, records] = await Promise.all([api.feed(), api.history()])
            display(result, records)
            setError('Workspace access changed. Switched back to your Personal workspace.')
            return
          }
          api.setWorkspace(workspace === choices[0]?.id ? '' : workspace)
        } catch {
          // Fall through to showing the error message
        }
      }
      setError(err.message)
    } finally {
      setBusy('')
    }
  }
  function clearAccount() {
    setSession(null)
    setPending(null)
    setVerified(null)
    setWorkspaces([])
    setWorkspace('')
    setOriginal(null)
    setTicket(null)
    setModal(null)
    setError('')
    display(null)
  }
  async function connect(account) {
    clearAccount()
    setAuthStep('checking')
    setPending(account)
    setAuthError('')
    try {
      const {choices, result, records, verified} = await api.openWorkspace()
      setSession(account)
      setVerified(verified)
      setWorkspaces(choices)
      setWorkspace(choices[0]?.id || '')
      display(result, records)
      setPending(null)
      setAuthStep('ready')
      if (route === 'login' && location.hash === '#login') finishEntry()
    } catch (err) {
      setAuthError(err.status === 401 ? 'This session has expired. Sign in again to continue.' : err.message)
      setAuthStep(err.status === 401 ? 'expired' : 'blocked')
    }
  }
  async function login(action, credentials) {
    if (busy) return
    setAuthError('')
    setBusy(action === 'guest' ? 'Opening guest workspace…' : 'Signing in…')
    try {
      const account = await api.authenticate(action, credentials)
      await connect(account)
    } catch (err) {
      setAuthError(err.message)
      if (action === 'guest') setAuthStep('blocked')
    } finally {
      setBusy('')
    }
  }
  async function signOut() {
    signingOut.current = true
    setBusy('Signing out…')
    try {
      await api.signOut()
      clearAccount()
      setAuthError('')
      setAuthStep('ready')
      location.hash = 'login'
    } catch {
      const message = 'Could not sign out. Please try again.'
      if (session) setError(message)
      else setAuthError(message)
    } finally {
      signingOut.current = false
      setBusy('')
    }
  }
  const activeAccount = original?.session || session
  useEffect(() => {
    if (!activeAccount) return
    return api.watchSession(activeAccount, () => {
      if (signingOut.current) return
      api.restore({})
      clearAccount()
      setAuthError('Your session ended or your account changed. Sign in again to continue.')
      setAuthStep('ready')
      location.hash = 'login'
    })
  }, [activeAccount])
  useEffect(() => {
    let active = true
    api.restoreFirebaseSession().then(account => {
      if (!active) return
      if (account) connect(account)
      else setAuthStep('ready')
    }).catch(() => {
      if (!active) return
      setAuthError('Could not restore your account. Check your connection and try again.')
      setAuthStep('blocked')
    })
    return () => { active = false }
  }, [])
  useEffect(() => {
    if (authStep !== 'ready' || location.hash.slice(1) !== route) return
    if (route === 'login' && (session?.mode === 'user' || original)) {
      finishEntry()
    } else if (original && route === 'upload') {
      finishEntry()
    } else if (route === 'dashboard' || route === 'upload') {
      if (!session) login('guest')
      else if (route === 'upload' && canScan && !historyPending) show('upload')
      else if (route === 'upload') finishEntry()
    } else {
      dialog.current?.close()
      setModal(null)
    }
  }, [route,authStep,session,historyPending])
  useEffect(() => {
    if (!selected || !current || page !== 'Investigation' || tab !== 'Replay') return
    let active = true
    setReplayError('')
    setReplay(null)
    api.pastReplay(current).then(data => {
      if (active) setReplay(data)
    }).catch(err => {
      if (active) setReplayError(err.message)
    })
    return () => { active = false }
  }, [selected,start,revision,page,tab])
  function scan(file, dates) {
    run('Scanning payments…', async () => {
      const result = await api.scan(file, dates)
      await finishScan(result)
    })
  }
  function databaseScan(credentials) {
    run('Reading database aggregates…',async()=>{
      await finishScan(await api.scanDatabase(credentials))
    })
  }
  function draft() {
    setTicket(null)
    show('ticket')
    run('Drafting…', async () => setTicket(await api.ticket(selected)))
  }
  const dates = current?.leak_dates
  function navigate(view) {
    setRanking('')
    setPage(view === 'Replay' ? 'Investigation' : view)
    setTab(view === 'Replay' ? view : 'Overview')
    window.scrollTo(0,0)
  }
  function switchWorkspace(id) {
    if (busy || id === workspace) return
    setWorkspace(id)
    api.setWorkspace(id === workspaces[0]?.id ? '' : id)
    display(null)
    run('Switching workspace…',async()=>{
      const [result, records] = await Promise.all([api.feed(), api.history()])
      display(result, records)
    })
  }
  const links = [['Overview',LayoutDashboard],['Incidents',Bell],['Regions',Activity],['Replay',History]]
  if (!['dashboard','upload','login'].includes(route)) return null
  const accountDialog = <AuthDialog step={authStep} login={login} busy={busy}
    error={authError} onError={setAuthError} signOut={signOut}
    retry={() => pending ? connect(pending) : location.reload()}
    onDismiss={() => {
      if (authStep === 'ready') setAuthError('')
      if (session && route !== 'login') setModal(null)
      else dismissEntry()
    }}
    guest={session?.mode === 'guest'}
    onGuest={() => {
      if (!session) login('guest')
      else if (route === 'login') finishEntry()
      else setModal(null)
    }}/>
  if (route === 'login') return accountDialog
  if (!session) {
    if (authStep === 'blocked' || authStep === 'expired') return accountDialog
    return <p className="workspaceLoading" role="status">
      {authStep === 'restoring' ? 'Checking your session' : 'Opening your workspace'}…
    </p>
  }
  return <div className={dense ? 'workspace dense' : 'workspace'}>
    <Header session={session} verified={verified} onLogin={openAccount} onSignOut={signOut} busy={!!busy || !!original} workspaces={workspaces} workspace={workspace} onWorkspace={switchWorkspace} onBrand={() => navigate('Overview')}/>
    <div className={collapsed ? 'shell folded' : 'shell'}>
    <nav className="rail" aria-label="Workspace">
      <button className="fold" aria-label="Toggle sidebar" aria-expanded={!collapsed} onClick={() => setCollapsed(!collapsed)}><PanelLeft/><span>Collapse</span></button>
      {links.map(([label,Icon]) => <button key={label} title={label} aria-label={label}
        aria-pressed={label === (page === 'Investigation' ? tab === 'Replay' ? tab : 'Incidents' : page)}
        disabled={label === 'Replay' && !current} onClick={() => navigate(label)}><Icon/><span>{label}</span></button>)}
      <button aria-label="Scan guide" title="Scan guide" disabled={!!busy} onClick={() => show('guide')}><CircleHelp/><span>Scan guide</span></button>
      <button aria-label="Settings" title="Settings" disabled={!!busy} onClick={() => show('settings')}><Settings/><span>Settings</span></button>
    </nav>
    <main className="wrap">
      {original && <div className="demoNotice">Demo workspace · Synthetic data only<button disabled={!!busy} onClick={exitDemo}>Exit demo</button></div>}
      <div className="toolbar">
        <div>
          <h1>{page === 'Overview' ? 'Revenue overview' : page === 'Incidents' ? 'Incidents' : page==='Regions' ? 'Regional alerts' : tab === 'Replay' ? 'Incident replay' : 'Investigation'}</h1>
          {page==='Investigation' && dates && <div className="period"><CalendarDays/>{date(dates[0])} – {date(dates.at(-1))}, {dates.at(-1).slice(0,4)}</div>}
        </div>
        <div className="actions">
          {api.demoUrl && <button disabled={!!busy || !session || historyPending} onClick={() => show('demo')}><FlaskConical/>Demo store</button>}
          {canScan && <button disabled={!!busy || historyPending} onClick={() => show('upload')} className="primary"><FileUp/>New scan</button>}
        </div>
      </div>
      {updates && <div className="demoNotice" role="status">Incident data has changed<button disabled={!!busy} onClick={()=>run('Refreshing…',async()=>reload(await api.feed()))}>Refresh</button></div>}
      {!modal && error && <p className="notice" role="alert">{error}</p>}
      {!modal && busy && <div className="progress" role="status">{busy}</div>}
      {original && page==='Overview' && !historyPending && <DemoOutcome scenario={demoScenario} alerts={alerts}/>}
      {historyPending && <div className="demoNotice" role="status">
        <span>Scan saved · {alerts.length} {alerts.length === 1 ? 'alert' : 'alerts'} detected. {busy ? 'Loading incident history…' : 'Incident history is unavailable.'}</span>
        <button disabled={!!busy} onClick={()=>run('Loading incidents…',async()=>{
          const [result, records] = await Promise.all([api.feed(), api.history()])
          display({...result, data_end:dataEnd}, records)
        })}>Retry loading results</button>
      </div>}
      {!historyPending && page==='Overview' && alerts && <OverviewIntelligence alerts={alerts} items={items} dataEnd={dataEnd}/>}
      {!!alerts?.length && <div className="totals">
        {Object.entries({open:'Awaiting review', confirmed_leak:'Confirmed leaks', false_alarm:'False alarms'}).map(([key,label]) =>
          <div key={key}>{label}<strong>{alerts.filter(a => a.status === key).length}</strong></div>)}
      </div>}
      {!historyPending && page==='Regions' && <Regions items={items.filter(i=>i.current)} open={openItem}/>}
      {page==='Overview' && items.some(i=>i.progress.fixed_on) && <section className="records watchlist">
        <div className="heading"><h3>Recovery checks</h3><button onClick={()=>navigate('Incidents')}>All incidents <ArrowRight/></button></div>
        {items.filter(i=>i.progress.fixed_on).slice(0,3).map(i=>
          <button key={i.alert.alert_id+i.alert.leak_dates[0]} className="recoveryRow" onClick={()=>openItem(i)}>
            <span>{i.alert.slice}<small>Fix marked {i.progress.fixed_on}</small></span>
            <span>{i.progress.checked_on ? i.progress.rate+'% · '+i.progress.recovery : 'Awaiting enough data'}<small>{i.progress.checked_on && 'Checked '+i.progress.checked_on}</small></span>
          </button>)}
      </section>}
      {historyPending || page==='Regions' ? null : page!=='Investigation' && alerts ? <IncidentList key={page+revision} overview={page==='Overview'} history={items} items={page==='Overview' ? rankedItems : items} open={openItem}/> : current ? <div className="layout">
        <aside>
          {item.current && <AlertsFeed alerts={alerts} selected={selected} onSelect={id => openItem(currentById.get(id))}/>}
          <Progress key={selected+start} item={item} related={related} open={openItem} busy={!!busy || !canReview}
            canDeliver={role === 'owner' && session.mode === 'user'} change={(action,day)=>run('Updating incident…',async()=>{
            await api.change(current,action,day)
            setItems(await api.history())
          })}/>
          <AdtributorTree tree={current.adtributor_tree}/>
        </aside>
        <div className="detail">
          <FiveQuestionBrief alert={current}/>
          <Investigation key={revision + selected + start} alert={current} replay={replay} replayError={replayError} tab={tab} setTab={setTab}/>
          <FeedbackBar alert={current} busy={!!busy || !canReview} draft={item.current && canReview ? draft : null} submit={verdict => run('Saving feedback…', async () => {
            const result = await api.feedback(selected, verdict,start)
            setAlerts(result.alerts)
            setItems(await api.history())
            setRanking(result.ranking_mode==='rupee_loss' ? 'Ranked by estimated daily loss' : 'Ranked using feedback')
          })}/>
          <Ask key={selected+start} alert={current}/>
          {ranking && <p role="status">{ranking}</p>}
        </div>
      </div> : !busy && <section className="empty">
        <h2>{alerts ? 'No alerts to review' : 'Connect to SilentLeak'}</h2>
        {alerts ? <><p>Start a new scan with your payment totals or try the synthetic store first.</p>
          <button className="plain" onClick={() => show('guide')}>View CSV requirements <ArrowRight/></button></> :
          <button onClick={() => run('Loading alerts…', async () => reload(await api.feed()))}>Retry</button>}
      </section>}
    </main>
    </div>
    <dialog ref={dialog} onCancel={e => { e.preventDefault(); if (!busy) close() }}>
      <button className="close plain" aria-label="Close" disabled={!!busy} onClick={close}><X/></button>
      {modal === 'demo' && <DemoStore run={simulate} busy={busy}/>}
      {modal === 'guide' && <><h2>Scan guide</h2>
        <p>Export one row per day and payment segment. Include attempts, successful payments and total attempted value in rupees. Omit personal details.</p>
        <a href={api.demoUrl} download>Download example CSV</a>
        <p>Choose New scan, drop your file and add any promotion dates. Select Review CSV to check coverage before scanning.</p>
        {canScan && <button className="primary" disabled={!!busy || historyPending} onClick={() => setModal('upload')}>New scan</button>}</>}
      {modal === 'settings' && <><h2>Display settings</h2>
        <label className="density"><input type="checkbox" checked={dense} onChange={e => setDense(e.target.checked)}/> Compact alerts and charts</label>
        <p>This preference is saved in this browser.</p><button className="primary" onClick={close}>Done</button></>}
      {modal === 'upload' && canScan && <UploadPanel submit={scan} submitDatabase={databaseScan} busy={busy} demoUrl={api.demoUrl}
        guest={session.mode === 'guest'} onLogin={() => {close(); openAccount()}}/>}
      {modal === 'ticket' && <TicketPreview ticket={ticket} busy={busy}/>}
      {modal && error && <p role="alert">{error}</p>}
    </dialog>
    {modal === 'account' && accountDialog}
  </div>
}
