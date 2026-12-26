import React, { useState } from 'react';
import { Check, Copy } from 'lucide-react';

function renderInlineBold(text) {
  const parts = text.split(/(\*\*[^*]+\*\*)/g);
  return parts.map((part, idx) => {
    if (part.startsWith('**') && part.endsWith('**')) {
      return <strong key={idx}>{part.slice(2, -2)}</strong>;
    }
    return <React.Fragment key={idx}>{part}</React.Fragment>;
  });
}

function RenderedMarkdownBody({ body }) {
  const lines = String(body || '').split('\n');
  const blocks = [];
  let listItems = [];

  function flushList() {
    if (listItems.length > 0) {
      blocks.push({ type: 'ul', items: listItems });
      listItems = [];
    }
  }

  for (const rawLine of lines) {
    const line = rawLine.trim();
    if (!line) {
      flushList();
      continue;
    }
    if (line.startsWith('## ')) {
      flushList();
      blocks.push({ type: 'h3', text: line.slice(3).trim() });
    } else if (line.startsWith('- ')) {
      listItems.push(line.slice(2).trim());
    } else {
      flushList();
      blocks.push({ type: 'p', text: line });
    }
  }
  flushList();

  return (
    <div className="ticket-rendered">
      {blocks.map((block, idx) => {
        if (block.type === 'h3') {
          return <h3 key={idx}>{renderInlineBold(block.text)}</h3>;
        }
        if (block.type === 'ul') {
          return (
            <ul key={idx}>
              {block.items.map((item, itemIdx) => (
                <li key={itemIdx}>{renderInlineBold(item)}</li>
              ))}
            </ul>
          );
        }
        return <p key={idx}>{renderInlineBold(block.text)}</p>;
      })}
    </div>
  );
}

function formatTicketSource(ticket, isSample) {
  if (!ticket) return '';
  if (isSample) {
    return 'Sample ticket';
  }
  if (typeof ticket.latency_ms !== 'number') return '';
  if (ticket.source === 'python_fallback') {
    return `Offline Python fallback (${ticket.latency_ms}ms)`;
  }
  return `Generated in ${(ticket.latency_ms / 1000).toFixed(2)}s via Groq`;
}

export default function TicketPreview({ ticket, isLoading, isSample }) {
  const [copied, setCopied] = useState(false);

  async function handleCopy() {
    if (!ticket?.body) return;
    try {
      await navigator.clipboard.writeText(ticket.body);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  }

  return (
    <section className="ticket-section" aria-label="Bug ticket">
      <div className="ticket-header">
        <div>
          <h2 className="band-title" style={{ marginBottom: '4px' }}>
            Message for your tech / payment team
          </h2>
          {ticket ? (
            <div className="ticket-meta">
              <span>{ticket.severity}</span>
              <span>{ticket.slice}</span>
              <span className="ticket-loss">{ticket.est_loss}</span>
              {ticket.trigger ? <span>{ticket.trigger}</span> : null}
              <span className="ticket-latency">{formatTicketSource(ticket, isSample)}</span>
            </div>
          ) : null}
        </div>

        <button
          type="button"
          className="btn btn--secondary"
          onClick={handleCopy}
          disabled={!ticket?.body || isLoading}
        >
          {copied ? <Check size={14} aria-hidden="true" /> : <Copy size={14} aria-hidden="true" />}
          <span>{copied ? 'Copied' : 'Copy ticket'}</span>
        </button>
      </div>

      {isLoading ? (
        <div className="empty-state">Drafting ticket...</div>
      ) : ticket?.body ? (
        <RenderedMarkdownBody body={ticket.body} />
      ) : (
        <div className="empty-state">Select an alert to draft a bug ticket.</div>
      )}
    </section>
  );
}
