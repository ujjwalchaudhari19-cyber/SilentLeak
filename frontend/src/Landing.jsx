import React, {useState} from 'react'
import {Menu, X, ArrowRight, ArrowUp, Play, Plus, Minus, FileSpreadsheet, ScanLine, ShieldCheck} from 'lucide-react'
import Brand from './components/Brand'
import {explore} from './api/client'
import {money} from './format'
import TopLineVsSliceChart from './components/charts/TopLineVsSliceChart'
import ReplaySlider from './components/replay/ReplaySlider'
import './landing.css'

const steps = [
  ['Start with a payment export', 'Upload daily totals for attempts, successes and payment amounts. Add promotion dates to keep unusual sales days out of the comparison.'],
  ['Find the affected segment', 'Compare store sales with payment success by method, device, state and app version. Check whether a drop coincides with a release.'],
  ['Estimate missed revenue', 'Review comparable weekdays and replay the incident to see how much an earlier fix could have saved.'],
  ['Prepare a bug report', 'Confirm a leak or flag a false alarm. Review the draft bug ticket and copy it into your issue tracker when it’s ready.']
]

function Signal() {
  return <figure className="signal">
    <figcaption>Payment success <span>Illustration</span></figcaption>
    <svg viewBox="0 0 600 380" role="img" aria-label="A single payment segment falls away from the other trends">
      <g fill="none" strokeWidth="1">
        {[80,144,208,272,336].map(y => <path key={y} stroke="#ffffff" opacity=".14" d={`M32 ${y}H568`}/>)}
        <path stroke="#ffc2ae" strokeDasharray="4 5" d="M324 56V336"/>
        <text x="324" y="40" textAnchor="middle" fill="#ffc2ae" fontSize="21">Drop begins</text>
        <path fill="#a6e1ca" opacity=".12" d="M32 108L84 92 136 108 188 88 240 100 284 92 324 100 376 88 428 96 480 80 524 96 568 88V144L524 152 480 140 428 156 376 144 324 160 284 152 240 164 188 148 136 166 84 144 32 164Z"/>
        <path stroke="#9de2c6" strokeWidth="3" strokeLinejoin="round" d="M32 136L84 116 136 140 188 116 240 128 284 112 324 128 376 120 428 132 480 112 524 124 568 116"/>
        <path stroke="#ff9b80" strokeWidth="4" strokeLinejoin="round" d="M32 120L84 132 136 116 188 136 240 112 284 136 324 144 376 232 428 256 480 244 524 292 568 280"/>
        <circle cx="324" cy="144" r="7" fill="#ff9b80" stroke="#10372e" strokeWidth="3"/>
      </g>
    </svg>
    <div><span>Other segments</span><span>Affected segment</span></div>
  </figure>
}

function Demo() {
  const [result,setResult] = useState(null)
  const [busy,setBusy] = useState(false)
  const [error,setError] = useState('')
  const [playing,setPlaying] = useState(false)
  async function start() {
    setBusy(true)
    setError('')
    try { setResult(await explore()) }
    catch (err) { setError(err.message) }
    finally { setBusy(false) }
  }
  const a = result?.alert
  return <div className="sample" id="demo">
    {a ? <>
      <div className="sampleTitle"><small>Synthetic store · {money(a.daily_loss_inr)} estimated daily loss</small><h3>{a.slice}</h3></div>
      {playing ? <ReplaySlider alertId={a.alert_id} replayData={result.replay}/> :
        <TopLineVsSliceChart storewideSeries={a.storewide_daily_series} sliceSeries={a.slice_daily_series} trigger={a.trigger} leakDates={a.leak_dates}/>}
      <button className="sampleAction" onClick={() => setPlaying(!playing)}>{playing ? 'Back to trends' : 'View incident replay'}<ArrowRight/></button>
    </> : <>
      <Signal/>
      {error && <p role="alert">{error}</p>}
      <button className="sampleAction" disabled={busy} onClick={start}><Play/>{busy ? 'Scanning demo…' : error ? 'Try again' : 'Explore demo'}<small>Synthetic store data</small></button>
    </>}
  </div>
}

export default function Landing({open}) {
  const [menu,setMenu] = useState(false)
  const [step,setStep] = useState(0)
  const scan = <button className="primary" onClick={() => open('upload')}>Start a scan <ArrowRight/></button>
  return <div className="home" id="top">
    <header onKeyDown={e => {
      if (e.key === 'Escape' && menu) {
        setMenu(false)
        e.currentTarget.querySelector('.menuToggle').focus()
      }
    }} onBlur={e => {if (!e.currentTarget.contains(e.relatedTarget)) setMenu(false)}}><div className="wrap mast">
      <Brand/>
      <button className="plain menuToggle" aria-expanded={menu} aria-controls="product" aria-label="Navigation" onClick={() => setMenu(!menu)}>{menu ? <X/> : <Menu/>}</button>
      <nav id="product" aria-label="Product" className={menu ? 'expanded' : ''} onClick={() => setMenu(false)}><a href="#workflow">How it works</a><a href="#demo">Demo</a><a href="#privacy">Privacy</a></nav>
      <div className="actions"><button className="plain" onClick={() => open('login')}>Sign in</button><button onClick={() => open('dashboard')}>Dashboard <ArrowRight/></button></div>
    </div></header>
    <main className="wrap">
      <section className="intro">
        <div>
          <h1>Find failed payments hiding in healthy sales</h1>
          <p>Compare checkout success across devices, regions and payment methods. See where the drop began and estimate the revenue at risk.</p>
          <div className="actions">{scan}</div>
        </div>
        <Demo/>
      </section>
      <section className="workflow" id="workflow">
        <div><div className="kicker">How it works</div>
          <h2>Trace a drop in payment success</h2>
          {steps.map(([title,description],i) => <div key={title} className="stage">
            <button aria-expanded={i===step} onClick={() => setStep(step===i ? -1 : i)}><small>0{i+1}</small>{title}{i===step ? <Minus/> : <Plus/>}</button>
            {i===step && <p>{description}</p>}
          </div>)}
        </div>
        <img src="/payment-failed.jpg" alt="A failed payment at checkout" loading="lazy"/>
      </section>
      <section className="safety" id="privacy">
        <div><div className="kicker">Privacy</div><h2>What stays after a scan?</h2>
        <p>SilentLeak keeps alerts and feedback. Leave names, card numbers and individual customer records out of your export.</p></div>
        <ol>{[[FileSpreadsheet,'Upload aggregate totals'],[ScanLine,'Analyze payments in memory'],[ShieldCheck,'Discard the raw CSV']].map(([Icon,label]) => <li key={label}><Icon/>{label}</li>)}</ol>
      </section>
      <section className="closing"><h2>Check your payment data</h2>{scan}</section>
    </main>
    <footer className="wrap"><Brand/><a href="#top">Back to top <ArrowUp/></a></footer>
  </div>
}
