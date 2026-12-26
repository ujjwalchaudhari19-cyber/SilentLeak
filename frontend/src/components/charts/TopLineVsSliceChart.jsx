import React, {useState} from 'react'
import {date, money, compact} from '../../format'

function Trend({points, sales, leakDates, focus, onFocus}) {
  const values = points.map(p => sales ? p.sales_inr : p.success_rate)
  const low = sales ? Math.min(...values, ...points.map(p => p.normal_min_inr)) : 0
  const high = sales ? Math.max(...values, ...points.map(p => p.normal_max_inr)) : 100
  const x = i => i * 720 / Math.max(1, points.length - 1)
  const y = value => 110 - 100 * (value - low) / (high - low || 1)
  const line = values.map((v,i) => x(i) + ',' + y(v)).join(' ')
  const start = points.findIndex(p => p.date === leakDates[0])
  const band = points.map((p,i) => [x(i), y(p.normal_max_inr)])
  const color = sales ? '#56796c' : '#bd4934'
  const index = points.findIndex(p => p.date === focus)
  const ticks = sales ? [high,(high+low)/2,low] : [100,50,0]
  const label = sales ? compact : v => v + '%'
  return <div className={sales ? 'plot salesPlot' : 'plot successPlot'}>
    <div className="axis">{ticks.map((v,i) => <span key={i} style={{top:y(v)/1.2+'%'}}>{label(v)}</span>)}</div>
    <div className="graph" onPointerMove={event => {
      const rect = event.currentTarget.getBoundingClientRect()
      const i = Math.round((event.clientX-rect.left) / rect.width * (points.length-1))
      onFocus(points[i]?.date)
    }}>
      <svg viewBox="0 0 720 120" preserveAspectRatio="none" aria-hidden="true">
        {sales && <polygon fill="#e4f2e9" points={[...band, ...points.map((p,i) => [x(i),y(p.normal_min_inr)]).reverse()].join(' ')}/>}
        {start >= 0 && <rect x={x(start)} width={720-x(start)} height="120" fill="#ffe5dc" opacity=".65"/>}
        {ticks.map((v,i) => <line key={i} x2="720" y1={y(v)} y2={y(v)} stroke="#d6ddd5" strokeDasharray="4 5"/>)}
        {start >= 0 && <line x1={x(start)} x2={x(start)} y2="120" stroke="#bb543d" vectorEffect="non-scaling-stroke" strokeDasharray="4 4"/>}
        <polyline points={line} stroke={color} fill="none" strokeWidth={sales ? 2 : 2.8} vectorEffect="non-scaling-stroke" strokeLinejoin="round"/>
        {index >= 0 && <line x1={x(index)} x2={x(index)} y2="120" stroke="#43534d" strokeDasharray="3 4"/>}
      </svg>
      {values.map((v,i) => <span key={i} className={'dot ' + (i === index ? 'active':'')} style={{left:x(i)/7.2+'%',top:y(v)/1.2+'%',background:color}}/>)}
      {index >= 0 && <strong className="tip" style={{left:Math.min(85,Math.max(15,x(index)/7.2))+'%'}}>
        {date(focus)} · {sales ? money(values[index]) : values[index]+'%'}
      </strong>}
    </div>
  </div>
}

export default function TopLineVsSliceChart({storewideSeries, sliceSeries, trigger, leakDates}) {
  const [focus,setFocus] = useState()
  const before = storewideSeries.filter(p => p.date < leakDates[0]).at(-1)
  const latest = storewideSeries.at(-1)
  const within = storewideSeries.every(p => p.sales_inr >= p.normal_min_inr && p.sales_inr <= p.normal_max_inr)
  const beforeLeak = sliceSeries.filter(p => p.date < leakDates[0]).at(-1)
  const props = {leakDates,focus,onFocus:setFocus}
  return <div className="trends" onPointerLeave={() => setFocus(null)}>
    <div className="legend"><b>Storewide sales</b>
      <span>{before && compact(before.sales_inr) + ' → '}{compact(latest.sales_inr)}</span>
      <small className="range">{within ? 'Within normal range' : 'Outside normal range'}</small>
    </div>
    <Trend points={storewideSeries} sales {...props}/>
    <div className="legend"><b>Payment success rate</b>
      <span className="red">{beforeLeak && beforeLeak.success_rate + '% → '}{sliceSeries.at(-1).success_rate}%</span>
      <small className="incident">{trigger || 'Leak begins'} · {date(leakDates[0])}</small>
    </div>
    <Trend points={sliceSeries} {...props}/>
    <div className="dates">
      {sliceSeries.map((p,i) => <button key={p.date} onFocus={() => setFocus(p.date)} onBlur={() => setFocus(null)}
        onClick={() => setFocus(p.date)} style={{left:100*i/Math.max(1,sliceSeries.length-1)+'%'}}
        aria-label={date(p.date)+' · '+p.success_rate+'% payment success'}>{date(p.date)}</button>)}
    </div>
  </div>
}
