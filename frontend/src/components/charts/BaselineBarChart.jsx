import React from 'react'
import {compact, money} from '../../format'

export default function BaselineBarChart({baselineSeries:b, dailyLossInr}) {
  const labels = ['Wk −4','Wk −3','Wk −2','Wk −1','Median','Actual']
  const values = [b.wk_minus_4,b.wk_minus_3,b.wk_minus_2,b.wk_minus_1,b.median,b.actual]
  const scale = Math.max(1,...values,b.actual + dailyLossInr)
  return <section className="baseline">
    <div className="heading"><h3>Same weekday baseline</h3><b className="red">{money(dailyLossInr)} lost per day</b></div>
    <div className="bars">
      {values.map((v,i) => <div key={i} className="column">
        <div className="track">
          {i === values.length - 1 && <div className="loss" style={{height:dailyLossInr/scale*100+'%'}}>{compact(dailyLossInr)}</div>}
          <div className="bar" style={{height:v/scale*100+'%'}}><span>{v ? compact(v) : '—'}</span></div>
        </div>
        {labels[i]}
      </div>)}
    </div>
  </section>
}
