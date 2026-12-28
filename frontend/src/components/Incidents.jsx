import React, {useState} from 'react'
import {Download, ArrowUpRight} from 'lucide-react'
import {money} from '../format'
import {Delivery} from './Insights'
import QuickSelect from './QuickSelect'

const labels = {detected:'Detected',investigating:'Investigating',confirmed:'Confirmed',monitoring:'Monitoring',resolved:'Resolved',false_alarm:'False alarm'}
const scenarios = {
  release:'Payment drop after a release', healthy:'Healthy store', method:'Card payment failures',
  regional:'Regional drop', multiple:'Multiple failures', low_volume:'Low payment volume',
  gradual:'Worsening decline', promotion:'Sales spike', duplicate:'Duplicate bucket',
  recovery:'After the fix', recurrence:'Returning failure', invalid:'Invalid payment counts'
}

const explanations = {
  release: 'Compare the affected segment with its baseline and check the release timing.',
  healthy: 'Payment success stayed close to the baseline.',
  method: 'Compare the card payment alert with its device and region breakdowns.',
  regional: 'The Karnataka alert includes the narrower segments listed below.',
  multiple: 'Two separate payment segments declined at the same time.',
  low_volume: 'The affected segment had only 8 attempts per day. Detection requires at least 30.',
  gradual: 'The success rate fell each day. Open the incident to see the accelerating loss.',
  promotion: 'Payment volume doubled while success rates stayed near their baseline.',
  duplicate: 'The repeated payment bucket was counted once. Compare the result with the release demo.',
  recovery: 'Three days of payments after the fix show whether the segment recovered.',
  recurrence: 'The same segment declined again after recovery. Compare the two incident windows.',
  invalid: 'One row has more successful payments than attempts. The scan should reject it.'
}

export function DemoOutcome({scenario,alerts}) {
  if (!scenario || !alerts) return null
  return <p className="notice"><strong>{scenarios[scenario]}</strong> · {explanations[scenario]}</p>
}

export function DemoStore({run,busy}) {
  const [scenario,setScenario] = useState('release')
  return <>
    <h2>Explore a demo store</h2>
    <p>The release demo uploads a bundled CSV. Other scenarios simulate a store database. Demo scans run in a separate guest workspace.</p>
    <label>Scenario
      <QuickSelect label="Demo scenario" value={scenario} onChange={setScenario}
        options={Object.entries(scenarios).map(([value,label])=>({value,label}))}/>
    </label>
    <p>{explanations[scenario]}</p>
    {['recovery','recurrence'].includes(scenario) && <p>These demos use a monitored release incident from this session or set up a synthetic one automatically.</p>}
    {scenario==='release' && <p>To track your own fix, confirm the leak, mark the fix on the last incident day and select “After the fix”.</p>}
    <button disabled={!!busy} className="primary" onClick={()=>run(scenario)}>{busy || (scenario==='release' ? 'Load Demo Dataset' : 'Scan demo store')}</button>
  </>
}

function download(text,type,name) {
  const link = document.createElement('a')
  link.href = URL.createObjectURL(new Blob([text],{type}))
  link.download = name
  link.click()
  setTimeout(()=>URL.revokeObjectURL(link.href),1000)
}

function exportCsv(rows) {
  const fields = ['Start','End','Segment','Severity','Stage','Daily estimate INR','Before %','After %','Last check','Recovery %']
  const lines = rows.map(({alert:a,progress:p})=>[a.leak_dates[0],a.leak_dates.at(-1),a.slice,a.severity,p.stage,
    a.daily_loss_inr,a.success_rate_before,a.success_rate_after,p.checked_on,p.rate])
  const quote = value => '"'+String(value??'').replace(/^\s*[=+@-]/,m=>"'"+m).replaceAll('"','""')+'"'
  download([fields,...lines].map(row=>row.map(quote).join(',')).join('\r\n'),'text/csv','silentleak-incidents.csv')
}

function exportSummary(rows) {
  const report = ['# SilentLeak incident report', '', rows.length+' incident windows. Loss estimates may overlap and are not additive.', '']
  for (const {alert:a,progress:p} of rows) {
    report.push('## '+a.slice.replace(/[<>]/g,''),a.leak_dates.join(', ')+' · '+labels[p.stage],
      'Success rate '+a.success_rate_before+'% → '+a.success_rate_after+'%',
      'Estimated daily loss '+money(a.daily_loss_inr),
      p.checked_on ? 'Recovery check '+p.checked_on+' · '+p.rate+'% · '+p.recovery : 'No recovery measurement', '')
  }
  download(report.join('\n'),'text/markdown','silentleak-incidents.md')
}

export function IncidentList({items,open,overview,history=items}) {
  const [tag,setTag] = useState('')
  const tags = [...new Set(items.flatMap(i=>i.alert.tags))].sort()
  const [query,setQuery] = useState('')
  const [stage,setStage] = useState('')
  const [severity,setSeverity] = useState('')
  const [from,setFrom] = useState('')
  const [to,setTo] = useState('')
  const invalidRange = from && to && from > to
  const rows = invalidRange ? [] : items.filter(({alert:a,progress:p}) =>
    (!tag || a.tags.includes(tag)) && (!stage || p.stage===stage) && (!severity || severity===a.severity) &&
    (!from || a.leak_dates.at(-1)>=from) && (!to || a.leak_dates[0]<=to) &&
    [a.slice,a.release_hint,a.trigger].join(' ').toLowerCase().includes(query.toLowerCase().trim()))
  const top = items.find(i=>i.current && !['resolved','false_alarm'].includes(i.progress.stage))?.alert
  const trend = history.filter(i=>i.alert.alert_id===top?.alert_id && i.progress.stage!=='false_alarm')
    .slice(0,12).map(i=>({date:i.alert.leak_dates[0],loss:i.alert.daily_loss_inr,item:i})).reverse()
  const peak = Math.max(1,...trend.map(i=>i.loss))
  return <>
    {overview && <section className="focusPanel">
      <div><small>Top-ranked open incident · Daily estimate</small>
        <h2>{top ? money(top.daily_loss_inr) : 'No active alerts in the latest scan'}</h2>
        <p>{top?.slice || 'Check incident history for earlier investigations.'}</p></div>
      {top && <button onClick={()=>open(items.find(i=>i.alert===top))}>Investigate <ArrowUpRight/></button>}
    </section>}
    {overview && trend.length>1 && <section className="records watchlist">
      <h3>Daily loss estimates · {top.slice}</h3>
      <p>Each bar represents a separate detection window. Select one to investigate.</p>
      <div className="lossHistory">{trend.map(i=>
        <button key={i.date} onClick={()=>open(i.item)}>
          <span>{money(i.loss)}</span>
          <i style={{height:Math.max(2,i.loss/peak*96)}}/>
          <small>{i.date}</small>
        </button>)}</div>
    </section>}
    <section className="records">
      <div className="heading"><h3>{overview ? 'Latest alerts' : 'Incident history'} · {rows.length}</h3>
        <div className="actions">
          <button disabled={!rows.length} onClick={()=>exportSummary(rows)}><Download/>Report</button>
          <button disabled={!rows.length} onClick={()=>exportCsv(rows)}>CSV</button>
          <button disabled={!rows.length} onClick={()=>window.print()}>Print / PDF</button>
        </div></div>
      <div className="filters">
        <input id="incident-search" name="incident_search" type="search" placeholder="Segment or release" aria-label="Search incidents" value={query} onChange={e=>setQuery(e.target.value)}/>
        <QuickSelect label="Segment tag" value={tag} onChange={setTag} options={[{value:'',label:'All segment tags'},...tags.map(t=>({value:t,label:t}))]}/>
        <QuickSelect label="Status" value={stage} onChange={setStage} options={[{value:'',label:'All statuses'},...Object.entries(labels).map(([value,label])=>({value,label}))]}/>
        <QuickSelect label="Severity" value={severity} onChange={setSeverity} options={[{value:'',label:'All severities'},...['P1','P2','P3'].map(value=>({value,label:value}))]}/>
        {!overview && <><label htmlFor="incident-from">From <input id="incident-from" name="incident_from" type="date" value={from} onChange={e=>setFrom(e.target.value)}/></label>
          <label htmlFor="incident-to">To <input id="incident-to" name="incident_to" type="date" aria-invalid={!!invalidRange} value={to} onChange={e=>setTo(e.target.value)}/></label></>}
      </div>
      {rows.map(item=>{
        const {alert:a,progress:p}=item
        return <button className="record" key={a.alert_id+a.leak_dates[0]} onClick={()=>open(item)}>
          <span>{a.severity}</span><span>{a.slice}<small>{a.leak_dates[0]} – {a.leak_dates.at(-1)}</small></span>
          <span>{labels[p.stage]}{p.checked_on && <small>{p.recovery} · {p.rate}%</small>}</span>
          <b>{money(a.daily_loss_inr)} / day</b><ArrowUpRight/>
        </button>
      })}
      {invalidRange && <p role="alert">Choose an end date on or after the start date.</p>}
      {!invalidRange && !rows.length && <p>{items.length ? 'No incidents match these filters.' :
        overview && history.length ? 'No alerts in the latest scan. Open Incidents to review earlier investigations.' :
        'No incidents recorded here yet.'}</p>}
      {!!rows.length && <p>Each row covers one detection window. Overlapping losses should not be added together.</p>}
    </section>
  </>
}

export function Progress({item,change,busy,related,open,canDeliver}) {
  const {alert:a,progress:p} = item
  const [day,setDay] = useState(a.leak_dates.at(-1))
  const [technical,setTechnical] = useState(false)
  return <section className="records">
    <div className="heading"><h3>{labels[p.stage]}</h3><button onClick={()=>setTechnical(!technical)}>{technical ? 'Business view' : 'Engineering view'}</button></div>
    {technical ? <p>Compare gateway responses and checkout logs for {a.slice} from {a.leak_dates[0]}. {a.release_hint ? 'Check '+a.release_hint+' against earlier versions. Release timing alone does not establish cause.' : 'No release match was recorded.'}</p>
      : <p>Payment success fell from {a.success_rate_before}% to {a.success_rate_after}% for this segment. The daily estimate uses comparable weekdays.</p>}
    <details><summary>Why was this flagged?</summary>
      <p>The scanner found a significant success-rate drop on three consecutive dates, beginning {a.leak_dates[0]}. This group averaged {a.attempts} attempts a day.</p>
      <p>{a.storewide_daily_series.every(d=>d.sales_inr>=d.normal_min_inr && d.sales_inr<=d.normal_max_inr)
        ? 'Storewide sales stayed within the expected range in the chart.'
        : 'Storewide sales also crossed the expected range in the chart.'}</p>
    </details>
    <details><summary>Has this happened before?</summary>
      <p>{related.filter(i=>i.alert.alert_id===a.alert_id && i.alert.leak_dates.at(-1)<a.leak_dates[0]).length} windows for this segment ended before this incident. Related windows can include other segments that share tags.</p>
    </details>
    <details><summary>How is recovery checked?</summary>
      <p>After the deployment date, all three days need at least 30 attempts each and success of {Math.max(0,a.success_rate_before-2).toFixed(2)}% or more. This demo allows two percentage points below the original baseline.</p>
    </details>
    {p.fixed_on && <p>Fix marked {p.fixed_on}. {p.checked_on ? 'Last check '+p.checked_on+' · '+p.rate+'% · '+p.recovery : 'Waiting for three consecutive days after deployment with at least 30 attempts each.'}</p>}
    {p.stage==='detected' && <button disabled={busy} onClick={()=>change('investigate')}>Start investigation</button>}
    {p.stage==='confirmed' && <div className="filters"><label>Deployment date <input type="date" value={day} min={a.leak_dates.at(-1)} onChange={e=>setDay(e.target.value)}/></label>
      <button disabled={busy || day<a.leak_dates.at(-1)} onClick={()=>change('monitor',day)}>Monitor recovery</button></div>}
    {['monitoring','resolved'].includes(p.stage) && <button disabled={busy} onClick={()=>change('reopen')}>Reopen investigation</button>}
    {related.length>0 && <details><summary>Related windows · {related.length}</summary>
      {related.map(i=><button className="plain" key={i.alert.alert_id+i.alert.leak_dates[0]} onClick={()=>open(i)}>{i.alert.slice} · {i.alert.leak_dates[0]}</button>)}</details>}
    {canDeliver && item.current && <Delivery key={a.alert_id+a.leak_dates[0]} id={a}/>}
  </section>
}
