import React from 'react'
import {Activity, AlertTriangle, CheckCircle2, HelpCircle, Layers, ShieldCheck, TrendingDown} from 'lucide-react'
import {compact, date, money, signed} from '../format'

export function OverviewIntelligence({alerts = [], items = []}) {
  const activeAlerts = alerts.filter(a => a.status !== 'false_alarm')
  const dailyAtRisk = activeAlerts.reduce((sum, a) => sum + (Number(a.daily_loss_inr) || 0), 0)
  const projected7d = activeAlerts.reduce(
    (sum, a) => sum + (Number(a.intelligence?.forecast?.projected_7d_loss_inr) || Number(a.daily_loss_inr || 0) * 7),
    0
  )
  const recoveredItems = items.filter(i => i.progress?.stage === 'resolved')
  const recoveredDaily = recoveredItems.reduce((sum, i) => sum + (Number(i.alert?.daily_loss_inr) || 0), 0)

  const confScores = activeAlerts
    .map(a => a.intelligence?.confidence?.score)
    .filter(s => typeof s === 'number')
  const avgConf = confScores.length
    ? Math.round(confScores.reduce((sum, s) => sum + s, 0) / confScores.length)
    : null

  const groupIds = new Set(
    activeAlerts
      .map(a => a.intelligence?.group_id)
      .filter(Boolean)
  )
  const lastDate = alerts.length
    ? alerts
        .flatMap(a => a.leak_dates || [])
        .sort()
        .at(-1)
    : null

  return (
    <section className="intelStrip" aria-label="Revenue intelligence summary">
      <div className="intelCard">
        <small><TrendingDown/>Revenue at risk / day</small>
        <strong>{money(dailyAtRisk)}</strong>
        <span>{projected7d > 0 ? `${compact(projected7d)} projected over 7d` : 'No active leaks'}</span>
      </div>
      <div className="intelCard">
        <small><CheckCircle2/>Recovered / day</small>
        <strong>{money(recoveredDaily)}</strong>
        <span>{recoveredItems.length} resolved {recoveredItems.length === 1 ? 'incident' : 'incidents'}</span>
      </div>
      <div className="intelCard">
        <small><AlertTriangle/>Active leaks</small>
        <strong>{activeAlerts.length}</strong>
        <span>{groupIds.size > 0 ? `${groupIds.size} grouped ${groupIds.size === 1 ? 'investigation' : 'investigations'}` : 'Across current scan'}</span>
      </div>
      <div className="intelCard">
        <small><ShieldCheck/>Detection confidence</small>
        <strong>{avgConf !== null ? `${avgConf}%` : '—'}</strong>
        <span>
          {avgConf === null
            ? activeAlerts.length > 0
              ? 'Confidence unavailable'
              : 'Awaiting alerts'
            : avgConf >= 80
              ? 'High confidence'
              : avgConf >= 55
                ? 'Medium confidence'
                : 'Needs review'}
        </span>
      </div>
      <div className="intelCard">
        <small><Activity/>Latest data window</small>
        <strong>{lastDate ? date(lastDate) : '—'}</strong>
        <span>Zero raw rows retained</span>
      </div>
    </section>
  )
}

function nextStepFor(correlator, alert) {
  if (correlator === 'app_version' && alert.release_hint) {
    return `Compare error logs and gateway responses between ${alert.release_hint} and the prior version for ${alert.slice}.`
  }
  if (correlator === 'payment_method') {
    return `Check gateway decline rates, timeouts, and callback failures affecting ${alert.tags?.[0] || 'this payment method'} across sibling devices.`
  }
  if (correlator === 'device') {
    return `Inspect checkout client logs and SDK compatibility on ${alert.tags?.[1] || 'the affected device'}.`
  }
  if (correlator === 'state') {
    return `Verify regional routing, acquiring bank uptime, and network latency for ${alert.tags?.[2] || 'the affected region'}.`
  }
  return `Compare gateway declines, timeouts, and checkout errors for ${alert.slice} against unaffected segments before deploying a fix.`
}

export function FiveQuestionBrief({alert: a}) {
  if (!a) return null
  const intel = a.intelligence
  const conf = intel?.confidence
  const forecast = intel?.forecast
  const corr = intel?.correlation
  const primaryCorr = corr?.primary_correlator || (a.release_hint ? 'app_version' : 'isolated_slice')

  const correlatorLabel = {
    app_version: 'App release change',
    payment_method: 'Payment method issue',
    device: 'Device / OS issue',
    state: 'Regional issue',
    isolated_slice: 'Isolated segment drop',
  }[primaryCorr] || primaryCorr

  return (
    <section className="records fiveQ" aria-label="Five-question incident brief">
      <div className="heading">
        <h3><HelpCircle/>Incident brief</h3>
        {conf && (
          <span className={`confPill ${conf.label}`}>
            <ShieldCheck/>{conf.score}/100 confidence · {conf.label}
          </span>
        )}
      </div>
      <div className="fiveQGrid">
        <div>
          <small>1. What happened?</small>
          <p>
            Success rate fell from <b>{a.success_rate_before}%</b> to <b>{a.success_rate_after}%</b>{' '}
            ({signed(a.drop_pts)} percentage points, {signed(a.drop_pct)}% relative change) across 3 consecutive days.
          </p>
        </div>
        <div>
          <small>2. Where did it happen?</small>
          <p>
            <b>{a.slice}</b> ({a.attempts} attempts/day).
            {intel?.group_size > 1 && <> <Layers/> Part of a {intel.group_size}-alert group.</>}
          </p>
        </div>
        <div>
          <small>3. How much money is at risk?</small>
          <p>
            <b>{money(a.daily_loss_inr)}/day</b> ({money(a.est_loss_min_inr)} – {money(a.est_loss_max_inr)} over 3 days).
            {forecast && (
              <> Projected 7d loss: <b>{money(forecast.projected_7d_loss_inr)}</b> ({forecast.trend}).</>
            )}
          </p>
        </div>
        <div>
          <small>4. What is the likely cause?</small>
          <p>
            <b>{correlatorLabel}</b>
            {a.release_hint ? ` · ${a.release_hint} correlated with start date` : ''}
            {corr?.app_version_shift ? ` (${corr.app_version_shift})` : ''}.
            {' '}Correlation only — verify in logs.
          </p>
        </div>
        <div className="fiveQFull">
          <small>5. What should the business do next?</small>
          <p>{nextStepFor(primaryCorr, a)}</p>
        </div>
      </div>
    </section>
  )
}
