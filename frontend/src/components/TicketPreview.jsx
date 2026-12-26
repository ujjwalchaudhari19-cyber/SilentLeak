import React, {useState} from 'react'
import {Copy} from 'lucide-react'
export default function TicketPreview({ticket, busy}) {
  const [copy, setCopy] = useState('Copy Ticket (Markdown)')
  if (!ticket) return busy ? <p>Drafting your ticket…</p> : null
  const source = ticket.source === 'groq' ? 'Groq' : 'Python fallback'
  return <>
    <h2>Bug ticket</h2>
    <b>{ticket.severity} · {ticket.slice}</b>
    <p>{ticket.est_loss} estimated loss · {ticket.trigger || 'No release match'}</p>
    <small>{source} · {ticket.latency_ms} ms</small>
    <pre>{ticket.body}</pre>
    <button className="primary" onClick={async () => {
      try {
        await navigator.clipboard.writeText(ticket.body)
        setCopy('Copied')
      } catch {
        setCopy('Select the ticket text to copy manually')
      }
    }}><Copy/>{copy}</button>
  </>
}
