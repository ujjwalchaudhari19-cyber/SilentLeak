import React,{useState,useRef,useEffect} from 'react'
import {ArrowRight,Send} from 'lucide-react'
import * as api from '../api/client'
import {money} from '../format'
import QuickSelect from './QuickSelect'

const topics = [
  ['priority','What should I check first?',/priority|prioriti|rank|first|urgent|biggest/],
  ['impact','How much revenue is at risk?',/\b(money|revenue|loss(?:es)?|lost|impact|cost|rupees?|inr|risk)\b|₹/],
  ['history','Has this happened before?',/history|past|before|again|recurr|previous/],
  ['recovery','Did the fix work?',/recover|fix|resolv|back to normal/],
  ['baseline','How is the baseline calculated?',/baseline|weekday|median|normal/],
  ['release','Was there a release?',/release|version|update|deploy/],
  ['engineering','What should my developer check?',/developer|engineer|debug|investigat|check|next/],
  ['why','Why did this alert trigger?',/why|trigger|cause|explain|success|drop|fail|happened/]
]

export function Ask({alert:a}) {
  const [question,setQuestion] = useState('')
  const [messages,setMessages] = useState([])
  const [busy,setBusy] = useState(false)
  const log=useRef()
  useEffect(()=>{if(log.current) log.current.scrollTop=log.current.scrollHeight},[messages,busy])
  async function ask(text) {
    if(!text.trim() || busy) return
    const match=topics.find(t=>t[1]===text) || topics.find(t=>t[2].test(text.toLowerCase()))
    setQuestion('')
    setBusy(true)
    const respond=answer=>setMessages(prev=>[...prev.slice(-9),{text,answer}])
    try {
      if (!match) respond('I can explain this incident’s impact, baseline, history, release, recovery or investigation steps. Choose a question below.')
      else respond((await api.ask(a,match[0])).answer)
    } catch(e) { respond(e.message) }
    finally {setBusy(false)}
  }
  return <section className="records ask">
    <h3>Ask SilentLeak</h3>
    <p>{a.slice} · {a.leak_dates[0]} · Answers use incident records. Only the question category goes to the server.</p>
    <div ref={log} className="thread" role="log">
      {messages.map((m,i)=><div key={i}><b>{m.text}</b><p>{m.answer}</p></div>)}
      {busy && <p>Checking the incident…</p>}
    </div>
    <div className="filters">{topics.filter(([topic])=>['priority','history','recovery'].includes(topic)).map(([topic,text])=><button key={topic} disabled={busy} onClick={()=>ask(text)}>{text}</button>)}</div>
    <form className="actions" onSubmit={e=>{e.preventDefault();ask(question)}}>
      <input id="ask-question" name="ask_question" aria-label="Question about this incident" maxLength={180} placeholder="Why did this alert trigger?" value={question} onChange={e=>setQuestion(e.target.value)}/>
      <button className="primary" disabled={busy || !question.trim()} aria-label="Ask"><Send/></button>
    </form>
  </section>
}

// Schematic positions only. Full state names remain the keys for every lookup.
const tiles=[
  ['JK','Jammu and Kashmir',3,1],['LA','Ladakh',4,1],
  ['PB','Punjab',2,2],['CH','Chandigarh',3,2],['HP','Himachal Pradesh',4,2],
  ['RJ','Rajasthan',2,4],['HR','Haryana',3,3],['DL','Delhi',4,3],['UK','Uttarakhand',5,3],
  ['UP','Uttar Pradesh',5,4],['BR','Bihar',6,4],['SK','Sikkim',7,3],
  ['AR','Arunachal Pradesh',11,3],['AS','Assam',10,4],['NL','Nagaland',11,4],
  ['ML','Meghalaya',9,4],['MN','Manipur',11,5],['MZ','Mizoram',10,6],['TR','Tripura',9,5],
  ['GJ','Gujarat',1,5],['MP','Madhya Pradesh',3,5],['JH','Jharkhand',6,5],['WB','West Bengal',7,5],
  ['DN','Dadra and Nagar Haveli and Daman and Diu',2,6],['MH','Maharashtra',3,6],['CG','Chhattisgarh',5,6],['OD','Odisha',6,6],
  ['GA','Goa',2,7],['KA','Karnataka',3,8],['TS','Telangana',4,7],['AP','Andhra Pradesh',5,8],
  ['KL','Kerala',3,9],['TN','Tamil Nadu',4,9],['PY','Puducherry',5,9],
  ['LD','Lakshadweep',1,9],['AN','Andaman and Nicobar Islands',9,9]
]

export function Regions({items,open}) {
  const tagged = name=>items.filter(i=>i.alert.tags.includes(name))
  const [chosen,setChosen]=useState('')
  const state=chosen || tiles.find(([,name])=>tagged(name).length)?.[1]
  const matches=state ? tagged(state) : []
  return <section className="records regions">
    <div>
      <h3>India · Latest scan</h3>
      <p>Tile map of state-specific alerts. Dark tiles have matches. A blank result does not establish healthy payments.</p>
      <div className="tiles">{tiles.map(([code,name,x,y])=>{
        const n=tagged(name).length
        return <button key={code} style={{gridColumn:x,gridRow:y}} title={name+' · '+n}
          className={n?'present':''} aria-label={name+', '+n+' matching alerts'} aria-pressed={name===state}
          onClick={()=>setChosen(name)}>{code}</button>
      })}</div>
    </div>
    <div><h3>{state || 'Select a region'}</h3>
      <p>{matches.length} matching alerts · Only explicit state tags are included.</p>
      {matches.map(i=><button className="recoveryRow" key={i.alert.alert_id} onClick={()=>open(i)}>
        <span>{i.alert.slice}<small>{i.alert.success_rate_after}% success · {money(i.alert.daily_loss_inr)} estimated loss per day</small></span><ArrowRight/>
      </button>)}
    </div>
  </section>
}

export function Delivery({id}) {
  const [data,setData]=useState(null)
  const [channel,setChannel]=useState('')
  const [message,setMessage]=useState('')
  const [busy,setBusy]=useState(false)
  async function preview(){
    setBusy(true)
    try { setData(await api.preview(id)) }
    catch(e){setMessage(e.message)}
    finally{setBusy(false)}
  }
  async function send(){
    setBusy(true)
    try { await api.deliver(id,channel,data.revision); setMessage('Sent to '+data.targets[channel]) }
    catch(e) {setMessage(e.message)}
    finally{setBusy(false);setChannel('')}
  }
  return <section className="delivery">
    {!data && <button disabled={busy} onClick={preview}>Review delivery options</button>}
    {data && <>
      {Object.keys(data.targets).length ? <label>Send a separate incident summary
        <QuickSelect label="Delivery destination" value={channel} onChange={setChannel} disabled={busy}
          options={[{value:'',label:'Select a destination'},...Object.entries(data.targets).map(([value,target])=>({value,label:value+' · '+target}))]}/></label>
        : <p>No destinations configured.</p>}
      <pre>{data.title+'\n'+data.body}</pre>
      {channel && <button disabled={busy} onClick={send}>{busy ? 'Sending…' : 'Approve and send to '+data.targets[channel]}</button>}
    </>}
    <p role="status">{message}</p>
  </section>
}
