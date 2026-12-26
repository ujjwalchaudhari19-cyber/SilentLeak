import React from 'react'
import {ChevronRight, TriangleAlert} from 'lucide-react'
import {money, status} from '../format'
export default function AlertsFeed({alerts, selected, onSelect}) {
  return <section className="feed">
    <h3>Alerts <span className="count">{alerts.length}</span></h3>
    {alerts.map(a => <button key={a.alert_id} aria-pressed={selected === a.alert_id} onClick={() => onSelect(a.alert_id)}>
      <span className="heading">
        <span className="badge"><TriangleAlert/>{a.severity}</span>
        {a.intelligence?.confidence && <small className={`confPill ${a.intelligence.confidence.label}`}>{a.intelligence.confidence.score}%</small>}
        <small>{status[a.status]}</small>
      </span>
      <b>{a.slice}</b>
      <span className="heading"><span className="red">{money(a.daily_loss_inr)} / day</span><ChevronRight/></span>
    </button>)}
  </section>
}
