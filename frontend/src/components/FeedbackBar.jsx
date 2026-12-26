import React from 'react';

export default function FeedbackBar({
  selectedAlert,
  isSubmitting,
  onSubmitFeedback,
}) {
  if (!selectedAlert) return null;

  if (selectedAlert.status === 'confirmed_leak') {
    return (
      <div className="feedback-bar" aria-live="polite">
        <span className="feedback-confirmed">
          Confirmed as real leak. These 3 days won&apos;t count toward future normal sales.
        </span>
      </div>
    );
  }

  if (selectedAlert.status === 'false_alarm') {
    return (
      <div className="feedback-bar" aria-live="polite">
        <span className="feedback-confirmed">Marked as false alarm.</span>
      </div>
    );
  }

  return (
    <div className="feedback-bar">
      <span className="chart-caption-muted">Was this a real payment problem?</span>
      <div className="feedback-actions">
        <button
          type="button"
          className="btn btn--primary"
          disabled={isSubmitting}
          onClick={() => onSubmitFeedback(selectedAlert.alert_id, 'real_leak')}
        >
          Mark as real leak
        </button>
        <button
          type="button"
          className="btn"
          disabled={isSubmitting}
          onClick={() => onSubmitFeedback(selectedAlert.alert_id, 'false_alarm')}
        >
          Mark as false alarm
        </button>
      </div>
    </div>
  );
}
