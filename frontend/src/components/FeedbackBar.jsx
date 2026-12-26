import React from 'react'
import {Check, X, FileText} from 'lucide-react'
export default function FeedbackBar({alert, submit, busy, draft}) {
  const confirmed = alert.status === 'confirmed_leak'
  return <section className="feedback">
    <h3>Review alert</h3>
    <div className="actions">
      <button disabled={busy || confirmed} onClick={() => submit('real_leak')} className="primary"><Check/>Real leak</button>
      <button disabled={busy || alert.status === 'false_alarm'} onClick={() => submit('false_alarm')}><X/>False alarm</button>
    </div>
    <div role="status">
      {confirmed && <p>Leak confirmed. The baseline now excludes these dates.</p>}
      {alert.status === 'false_alarm' && <p>False alarm recorded. These dates stay in the baseline.</p>}
    </div>
    {draft && <button className="ticket" disabled={busy} onClick={draft}><FileText/>Draft bug ticket</button>}
  </section>
}
