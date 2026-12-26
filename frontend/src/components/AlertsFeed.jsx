import React from 'react';
import SilentLeakLogo from './SilentLeakLogo.jsx';

function formatInr(amount) {
  return `₹${Number(amount || 0).toLocaleString('en-IN')}`;
}

function formatStatus(status) {
  if (status === 'confirmed_leak') return 'Confirmed';
  if (status === 'false_alarm') return 'False alarm';
  return 'Open';
}

export default function AlertsFeed({ alerts, selectedAlertId, onSelectAlert }) {
  return (
    <aside className="sidebar" aria-label="Alerts">
      <div className="sb-brand">
        <div className="brand-wrap">
          <SilentLeakLogo size={22} light />
          <span className="sb-brand-name">SilentLeak</span>
        </div>
      </div>

      <div className="sb-section-head">
        <span>Alerts ({alerts.length})</span>
        <span>Daily loss</span>
      </div>

      {alerts.length === 0 ? (
        <div className="sb-empty">No leaks found in this scan.</div>
      ) : (
        <ul className="sb-alerts-list">
          {alerts.map((alert) => {
            const isSelected = alert.alert_id === selectedAlertId;
            return (
              <li key={alert.alert_id} className="sb-alert-item">
                <button
                  type="button"
                  className={`sb-alert-btn ${isSelected ? 'sb-alert-btn--selected' : ''}`}
                  aria-current={isSelected ? 'true' : undefined}
                  onClick={() => onSelectAlert(alert.alert_id)}
                >
                  <div className="sb-alert-top">
                    <span className="sb-slice">{alert.slice}</span>
                    <span className="sb-loss">{formatInr(alert.daily_loss_inr)}/day</span>
                  </div>
                  <div className="sb-meta">
                    <span>{alert.severity}{alert.trigger ? ` · ${alert.trigger}` : ''}</span>
                    <span>{formatStatus(alert.status)}</span>
                  </div>
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </aside>
  );
}
