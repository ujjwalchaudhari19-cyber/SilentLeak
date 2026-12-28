import React, {useRef,useState} from 'react'
import {FileUp,X,Plus,Database} from 'lucide-react'
import * as api from '../api/client'
import {date} from '../format'

export default function UploadPanel({submit,submitDatabase,busy,demoUrl,guest,onLogin}) {
  const [source,setSource]=useState('csv'),[file,setFile]=useState(null),[dates,setDates]=useState([])
  const [promo,setPromo]=useState(''),[error,setError]=useState(''),[report,setReport]=useState(null)
  const [checking,setChecking]=useState(false),[databaseBusy,setDatabaseBusy]=useState(false)
  const [db,setDb]=useState({host:'',port:'5432',database:'',username:'',password:'',start_date:'',end_date:''})
  const input=useRef()
  const port=Number(db.port)
  const invalidPort=!Number.isInteger(port) || port<1 || port>65535
  const days=(Date.parse(db.end_date)-Date.parse(db.start_date))/86400000
  const invalidDates=days<=0 || days>180
  const locked=checking || databaseBusy || !!busy
  function selectSource(next) {
    setError('')
    setSource(next)
  }
  function choose(next) {
    if(!next || locked)return
    const valid=next.name.toLowerCase().endsWith('.csv')&&next.size>0
    setFile(valid?next:null);setError(valid?'':'Choose a nonempty CSV.')
  }
  async function review() {
    setChecking(true);setError('')
    try{setReport(await api.validate(file,dates))}
    catch(e){setError(e.message)}
    finally{setChecking(false)}
  }
  if(report && !report.database) return <>
    <h2>Review coverage</h2><p>{report.start} – {report.end} · {report.days} days</p>
    <dl className="coverage">{[['Rows supplied',report.rows],['Unique buckets',report.buckets],['Duplicates removed',report.duplicates],['Missing dates',report.missing],['Buckets below 30 attempts',report.low_volume],['Promotion dates',report.promotions]].map(([label,n])=><div key={label}><dt>{label}</dt><dd>{n}</dd></div>)}</dl>
    {!report.consecutive&&<p role="alert">The last three days must be consecutive for detection. Check the missing dates.</p>}
    {report.days<31&&<p>Some segments may lack four weeks of comparison history.</p>}
    <p>Coverage describes the file. Each segment must also meet the engine’s comparison and volume rules.</p>
    <div className="actions"><button disabled={!!busy} onClick={()=>setReport(null)}>Back</button><button disabled={!!busy||!report.consecutive} className="primary" onClick={()=>submit(file,dates)}>{busy||'Run scan'}</button></div>
  </>
  return <>
    <h2>Start a scan</h2>
    <div className="sourceTabs" role="tablist" aria-label="Payment data source">
      <button type="button" role="tab" disabled={locked} aria-selected={source==='csv'} onClick={()=>selectSource('csv')}><FileUp/>CSV file</button>
      <button type="button" role="tab" disabled={locked} aria-selected={source==='database'} onClick={()=>selectSource('database')}><Database/>PostgreSQL</button>
    </div>
    {error&&<p role="alert">{error}</p>}
    {source==='database' && guest ? <section className="dbForm">
      <p>Sign in to connect a read-only PostgreSQL database. Guest scans stay separate from your store.</p>
      <button type="button" className="primary" onClick={onLogin}>Sign in</button>
    </section> : source==='database'?<section className="dbForm">
      <p>Read access only. SilentLeak runs a fixed aggregate payment query, then discards the connection details. The server must allowlist this host. Use HTTPS outside localhost.</p>
      <label>Database host<input required autoComplete="off" value={db.host} onChange={e=>setDb({...db,host:e.target.value})}/></label>
      <div className="actions"><label>Port<input type="number" min="1" max="65535" aria-invalid={invalidPort} value={db.port} onChange={e=>setDb({...db,port:e.target.value})}/></label>
      <label>Database<input required autoComplete="off" value={db.database} onChange={e=>setDb({...db,database:e.target.value})}/></label></div>
      {invalidPort && <p role="alert">Enter a whole-number port from 1 to 65535.</p>}
      <label>Read-only database username<input required autoComplete="username" value={db.username} onChange={e=>setDb({...db,username:e.target.value})}/></label>
      <label>Password<input required type="password" autoComplete="new-password" value={db.password} onChange={e=>setDb({...db,password:e.target.value})}/></label>
      <div className="actions"><label>From<input required type="date" value={db.start_date} onChange={e=>setDb({...db,start_date:e.target.value})}/></label>
      <label>Through<input required type="date" aria-invalid={invalidDates} value={db.end_date} onChange={e=>setDb({...db,end_date:e.target.value})}/></label></div>
      {invalidDates && <p role="alert">{days<=0 ? 'Choose a Through date after the From date.' : 'Choose dates at most 180 days apart.'}</p>}
      <button type="button" className="primary" disabled={locked||invalidPort||invalidDates||!Object.values(db).every(Boolean)} onClick={async()=>{
        setDatabaseBusy(true);setError('')
        try{await submitDatabase({...db,port});setDb(current=>({...current,password:''}))}
        catch(e){setError(e.message)}
        finally{setDatabaseBusy(false)}
      }}><Database/>{databaseBusy?'Reading aggregate payments…':'Connect and scan'}</button>
    </section>:<fieldset disabled={checking||!!busy}>
      <p>Use daily payment totals without customer details. <a href={demoUrl} download>Download example CSV</a></p>
      <button className="drop" type="button" onClick={()=>input.current.click()} onDragOver={e=>e.preventDefault()} onDrop={e=>{e.preventDefault();if(!busy)choose(e.dataTransfer.files[0])}}>
        <FileUp/>{file?.name||'Drop a CSV here or browse'}{file&&<small>{(file.size/1024).toFixed(1)} KB · Select to replace</small>}<small>Aggregated payments only</small>
      </button>
      <input hidden ref={input} type="file" accept=".csv" onChange={e=>{choose(e.target.files[0]);e.target.value=''}}/>
      <label htmlFor="promo">Promotion calendar <small>Optional</small></label>
      <div className="actions"><input type="date" id="promo" value={promo} onChange={e=>setPromo(e.target.value)}/>
        <button type="button" disabled={!promo||dates.includes(promo)} onClick={()=>{setDates([...dates,promo]);setPromo('')}}><Plus/>Add date</button></div>
      <div className="tags">{dates.map(d=><button type="button" key={d} onClick={()=>setDates(dates.filter(item=>item!==d))}>{date(d)}<X/></button>)}</div>
      <p>Promotion dates are excluded from historical comparisons.</p>
      <button type="button" disabled={!file||busy||checking||!!promo} className="primary" onClick={review}>{checking?'Checking…':'Review CSV'}</button>
    </fieldset>}
  </>
}
