import {createServer} from 'vite'
import assert from 'node:assert/strict'
import React from 'react'
import {renderToStaticMarkup as render} from 'react-dom/server'
const server=await createServer({server:{middlewareMode:true,hmr:false,ws:false},appType:'custom',optimizeDeps:{noDiscovery:true,include:[]}})
try{
const native=globalThis.fetch
let apiReads=0
globalThis.fetch=(url,opts)=>{
 if(String(url).includes('/api/')) apiReads++
 return native(new URL(url,'http://127.0.0.1:5173'),opts)
}
const {explore,simulate,authenticate,history,change,feedback,pastReplay,validate}=await server.ssrLoadModule('/src/api/client.js')
assert.ok(!server.config.env.VITE_API_BASE_URL, 'Run the demo check with the local Vite proxy')
await authenticate('guest')
const sample = await fetch('/engine-sample.csv')
const report = await validate(new File([await sample.blob()],'sample.csv'),[])
assert.ok(report.consecutive)
const beforeFeed=apiReads
assert.deepEqual(await history(),[])
const afterFirstFeed=apiReads
assert.deepEqual(await history(),[])
assert.equal(apiReads,afterFirstFeed,'Repeat reads use the in-memory cache')
assert.ok(afterFirstFeed>beforeFeed)
const {alert:a,replay}=await explore()
assert.deepEqual(await history(),[])
const [incident] = (await simulate('release')).alerts
assert.equal(incident.detected_day, incident.leak_start_day+2)
await change(incident,'investigate')
const beforeChangedFeed=apiReads
await history()
assert.ok(apiReads>beforeChangedFeed,'Writes invalidate cached reads')
await feedback(incident.alert_id,'real_leak',incident.leak_dates[0])
await change(incident,'monitor',incident.leak_dates.at(-1))
await assert.rejects(simulate('invalid'), /Successful payments cannot exceed payment attempts/)
const recovery = await simulate('recovery')
assert.equal(recovery.data_end, '2026-12-14')
const items=await history()
assert.equal(items[0].progress.stage,'resolved')
assert.equal(items[0].current,false)
assert.equal((await pastReplay(incident)).days.length,21)
await simulate('recurrence')
assert.equal((await history()).at(-1).progress.recovery,'regressed')
const {IncidentList,Progress,DemoStore}=await server.ssrLoadModule('/src/components/Incidents.jsx')
const {OverviewIntelligence,revenueEstimate}=await server.ssrLoadModule('/src/components/IntelligenceBrief.jsx')
const recoveredOverview = render(React.createElement(IncidentList,{overview:true,items:[],history:items}))
assert.match(recoveredOverview,/No alerts in the latest scan/)
assert.doesNotMatch(recoveredOverview,/No incidents recorded/)
assert.match(render(React.createElement(OverviewIntelligence,{items,dataEnd:recovery.data_end})),/14 Dec/)
for (const [scenario, broadSegment] of [['regional','Karnataka'], ['method','Card']]) {
  const {alerts} = await simulate(scenario)
  const parent = alerts.find(alert => alert.slice === broadSegment)
  assert.ok(parent && alerts.length > 1)
  assert.deepEqual(revenueEstimate(alerts), revenueEstimate([parent]))
  const resolved = alerts.map(alert => ({alert, progress:{stage:'resolved'}}))
  const summary = render(React.createElement(OverviewIntelligence,{alerts, items:resolved}))
  const expected = parent.daily_loss_inr.toLocaleString('en-IN')
  assert.equal(summary.split('₹'+expected).length, 3, 'Count the parent once for risk and once for recovery')
  const remaining = alerts.map(alert => alert === parent ? {...alert,status:'false_alarm'} : alert)
  assert.doesNotMatch(render(React.createElement(OverviewIntelligence,{alerts:remaining})), new RegExp('₹'+expected))
}
const segment = (dimensions,tags,loss) => ({
  tags, daily_loss_inr:loss, intelligence:{segment_dimensions:dimensions, group_id:'same-group'}
})
const card = segment(['payment_method'],['Card'],100)
const upi = segment(['payment_method'],['UPI'],50)
const region = segment(['state'],['Karnataka'],80)
assert.deepEqual(revenueEstimate([card,upi]),{daily:150, projected:1050, partial:false})
assert.deepEqual(revenueEstimate([card,region]),{daily:100, projected:700, partial:true})
assert.deepEqual(revenueEstimate([{daily_loss_inr:100},{daily_loss_inr:50}]),{daily:100, projected:700, partial:true})
const {Ask,Regions,Delivery}=await server.ssrLoadModule('/src/components/Insights.jsx')
const QuickSelect=(await server.ssrLoadModule('/src/components/QuickSelect.jsx')).default
assert.match(render(React.createElement(IncidentList,{items})),/Resolved/)
assert.match(render(React.createElement(Progress,{item:items[0],related:[]})),/Last check/)
assert.match(render(React.createElement(DemoStore)),/Explore a demo store/)
assert.match(render(React.createElement(Regions,{items,open:()=>{}})),/Maharashtra/)
assert.match(render(React.createElement(Ask,{alert:a})),/Ask SilentLeak/)
assert.match(render(React.createElement(Delivery,{id:a})),/Review delivery options/)
assert.match(render(React.createElement(QuickSelect,{label:'Scenario',value:'one',options:[{value:'one',label:'One'},{value:'two',label:'Two'}]})),/aria-haspopup="listbox"/)
console.log('Guest isolation, preflight, review, recovery and regression passed')
for(const [path,props] of Object.entries({
'charts/TopLineVsSliceChart':{storewideSeries:a.storewide_daily_series,sliceSeries:a.slice_daily_series,leakDates:a.leak_dates,trigger:a.trigger},
'charts/BaselineBarChart':{baselineSeries:a.baseline_series,dailyLossInr:a.daily_loss_inr},
'charts/AdtributorTree':{tree:a.adtributor_tree},
'replay/ReplaySlider':{replayData:replay,alertId:a.alert_id},
'AlertsFeed':{alerts:[a],selected:a.alert_id}})){
 const C=(await server.ssrLoadModule('/src/components/'+path+'.jsx')).default
 const html=render(React.createElement(C,props))
 if(/NaN|undefined|Infinity/.test(html)) throw new Error(path)
 console.log(path,html.length)
}
const AuthDialog = (await server.ssrLoadModule('/src/components/AuthDialog.jsx')).default
const authView = step => render(React.createElement(AuthDialog,{step}))
assert.match(authView('ready'),/Sign in with email/)
assert.match(authView('blocked'),/Try again/)
assert.doesNotMatch(authView('expired'),/Try again/)
assert.doesNotMatch(authView('checking'),/auth-password/)
const Header = (await server.ssrLoadModule('/src/components/Header.jsx')).default
const accountBar = render(React.createElement(Header, {session:{mode:'user',email:'long.name@example.test'}}))
assert.match(accountBar,/Account menu/)
assert.doesNotMatch(accountBar,/@example.test/)

const api = await server.ssrLoadModule('/src/api/client.js')
const guest = await authenticate('guest')
const fresh = await api.openWorkspace()
assert.deepEqual(fresh.records, [], 'The new workspace must not reuse the previous guest history')
let ended = false
const stop = api.watchSession(guest, () => { ended = true })
const localFetch = globalThis.fetch
try {
  let complete
  globalThis.fetch = () => new Promise(resolve => { complete = resolve })
  api.restore(guest)
  const late = api.feed()
  api.restore(guest)
  complete(Response.json({alerts:[]}))
  await assert.rejects(late, /session changed/)
  globalThis.fetch = async () => Response.json({error:{message:'Unavailable'}}, {status:503})
  await assert.rejects(api.openWorkspace(), {status:503})
  assert.equal(ended, false, 'An outage allows retry without expiring the account')
  globalThis.fetch = async () => Response.json({error:{message:'Expired'}}, {status:401})
  await assert.rejects(api.feed(), {status:401})
  assert.ok(ended, 'A rejected active session must leave the workspace')
} finally {
  stop()
  globalThis.fetch = localFetch
}
console.log('Authentication views, session isolation, expiry and verification outage checks passed')
 for(const path of ['Landing','App','components/UploadPanel']){
 const C=(await server.ssrLoadModule('/src/'+path+'.jsx')).default
 console.log(path,render(React.createElement(C,{route:'dashboard'})).length)
 }
}finally{await server.close()}
