import React, {useEffect, useState} from 'react'
import {Play, Pause, RotateCcw} from 'lucide-react'
import {money} from '../../format'
import QuickSelect from '../QuickSelect'

export default function ReplaySlider({alertId, replayData}) {
  const [index, setIndex] = useState(null)
  const [playing, setPlaying] = useState(false)
  const [speed,setSpeed] = useState(1)
  const [fix,setFix] = useState(null)
  const frames = replayData?.days ?? []
  const end = frames.length - 1
  const position = index ?? end
  const finished = position === end

  useEffect(() => {
    if (!playing) return
    if (finished) {
      setPlaying(false)
      return
    }
    const timer = setTimeout(() => setIndex(position + 1), 600/speed)
    return () => clearTimeout(timer)
  }, [position, playing, finished, speed])

  if (!replayData || replayData.alert_id !== alertId) return <p>Loading replay…</p>
  if (!frames.length) return <p>No replay data available.</p>
  const frame = frames[position]
  const detected = replayData.silent_leak_day
  const basic = replayData.basic_alert_day
  const fixDay = fix ?? detected
  const avoided = Math.max(0,frame.day-fixDay)*replayData.daily_loss_inr
  const detectionIndex = frames.findIndex(item => item.day === detected)
  const projection = frames.find(item => item.is_projected)
  const peak = Math.max(1,...frames.map(item => item.cumulative_loss_inr))
  const prevented = frame.cumulative_loss_inr ? Math.round(100*avoided/frame.cumulative_loss_inr) : 0

  function seek(next) {
    setPlaying(false)
    setIndex(next)
  }

  return <section className="replay">
    <div className="heading">
      <h3>Day {frame.day} <small>{frame.is_projected ? 'Projected' : 'Observed'}</small></h3>
      <QuickSelect label="Playback speed" value={speed} onChange={n=>setSpeed(Number(n))}
        options={[.5,1,2,4].map(n=>({value:n,label:n+'×'}))}/>
      <button className="plain" disabled={!end} onClick={() => {
        if (finished) setIndex(0)
        setPlaying(!playing)
      }}>{playing ? <Pause/> : finished ? <RotateCcw/> : <Play/>}{playing ? 'Pause' : finished ? 'Replay' : 'Play'}</button>
    </div>
    <div className="metrics">
      <div>Loss without a fix<strong>{money(frame.cumulative_loss_inr)}</strong></div>
      <div>Potential savings<strong>{money(avoided)}</strong></div>
      <div>Potential share saved<strong>{prevented}%</strong></div>
    </div>
    <div className="replayBars" aria-hidden="true">
      {frames.map((item,i) => <span key={item.day} className={item.is_projected ? 'projected' : ''}
        style={{height:100*item.cumulative_loss_inr/peak+'%', opacity:i > position ? .18 : 1}}/>)}
    </div>
    <div className="barKey">Cumulative loss without a fix{projection && ' · Stripes show projections'}</div>
    <div className="timeline">
      <input type="range" min="0" max={end} value={position} aria-label="Incident day"
        aria-valuetext={'Day ' + frame.day} onChange={e => seek(Number(e.target.value))}/>
      <div className="heading">
        <span>Day {frames[0].day}</span>
        {detectionIndex >= 0 && <button className="marker" style={{left: detectionIndex / Math.max(1,end) * 100 + '%'}}
          onClick={() => seek(detectionIndex)}>Day {detected} · Detected</button>}
        <span>Day {basic} · Basic alert</span>
      </div>
    </div>
    {projection && <div className="whatIf">
      <label>What if the fix shipped on day {fixDay}?
        <input type="range" min={detected} max={basic} value={fixDay} onChange={e=>setFix(Number(e.target.value))}/>
      </label>
      <p>By day {basic}, a fix on day {fixDay} could save <b>{money((basic-fixDay)*replayData.daily_loss_inr)}</b> if the same daily loss continued. Days {projection.day}–{frames[end].day} are projections.</p>
    </div>}
  </section>
}
