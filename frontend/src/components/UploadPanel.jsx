import React, { useRef, useState } from 'react';
import { Download, Upload } from 'lucide-react';

const REQUIRED_COLUMNS = [
  'date',
  'payment_method',
  'device',
  'state',
  'app_version',
  'attempts',
  'successes',
  'attempted_amount_inr',
];

function downloadCsvTemplate() {
  const header = `${REQUIRED_COLUMNS.join(',')}\n`;
  const blob = new Blob([header], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.setAttribute('download', 'silentleak_template.csv');
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}

function parsePromoDates(raw) {
  return String(raw || '')
    .split(',')
    .map((s) => s.trim())
    .filter(Boolean);
}

export default function UploadPanel({ onFileSelected, onTrySample, startError }) {
  const inputRef = useRef(null);
  const [dragActive, setDragActive] = useState(false);
  const [promoInput, setPromoInput] = useState('');

  function handleChosen(files) {
    if (files && files[0]) {
      onFileSelected(files[0], parsePromoDates(promoInput));
    }
  }

  return (
    <main className="start-wrap">
      <div className="start-container">
        <h1 className="start-headline">Find the payment failures your sales totals hide.</h1>

        {startError ? (
          <div className="banner banner--error" role="alert" style={{ marginBottom: '16px' }}>
            <div>
              <strong>{startError.title}:</strong> {startError.message}
            </div>
            {startError.offerSample ? (
              <button type="button" className="btn btn--primary btn--subtle" onClick={onTrySample}>
                Try sample data
              </button>
            ) : null}
          </div>
        ) : null}

        <section
          className={`drop-card ${dragActive ? 'drop-card--active' : ''}`}
          onDragOver={(e) => {
            e.preventDefault();
            setDragActive(true);
          }}
          onDragLeave={() => setDragActive(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragActive(false);
            handleChosen(e.dataTransfer.files);
          }}
        >
          <input
            ref={inputRef}
            type="file"
            accept=".csv,text/csv"
            className="file-input-hidden"
            onChange={(e) => handleChosen(e.target.files)}
          />
          <div className="drop-icon" aria-hidden="true">
            <Upload size={22} />
          </div>
          <p className="drop-title">Drop your payments CSV here</p>
          <p className="drop-privacy">
            Upload grouped totals only. No customer details or order IDs.
          </p>
          <button
            type="button"
            className="btn btn--primary"
            onClick={() => inputRef.current?.click()}
          >
            Choose file
          </button>
          <div className="promo-input-wrap" style={{ marginTop: '14px', maxWidth: '360px', marginInline: 'auto', textAlign: 'left' }}>
            <label className="field-label" htmlFor="start-promo-dates">
              Promotion / sale dates to ignore (optional, YYYY-MM-DD)
            </label>
            <input
              id="start-promo-dates"
              className="input"
              type="text"
              style={{ width: '100%', marginTop: '4px' }}
              placeholder="2026-12-06"
              value={promoInput}
              onChange={(e) => setPromoInput(e.target.value)}
            />
          </div>
          <div className="sample-row">
            <button type="button" className="btn-link" onClick={() => onTrySample(parsePromoDates(promoInput))}>
              Try sample data
            </button>
          </div>
        </section>

        <section className="start-info-card">
          <div className="cols-head">
            <span className="cols-title">Required CSV columns (8)</span>
            <button type="button" className="btn-link-inline" onClick={downloadCsvTemplate}>
              <Download size={14} aria-hidden="true" />
              <span>Download CSV template</span>
            </button>
          </div>

          <div className="cols-list">
            {REQUIRED_COLUMNS.map((col) => (
              <span key={col} className="col-chip">
                {col}
              </span>
            ))}
          </div>

          <div className="steps-row">
            <div>
              <p className="step-title">1. Upload</p>
              <p className="step-desc">
                Drop your daily sales summary file. We never ask for customer names or order IDs.
              </p>
            </div>
            <div>
              <p className="step-title">2. Scan</p>
              <p className="step-desc">
                We compare each payment group against its normal sales over the last 4 weeks.
              </p>
            </div>
            <div>
              <p className="step-title">3. Review</p>
              <p className="step-desc">
                See where payments are failing, daily money lost, and a ready message for your tech team.
              </p>
            </div>
          </div>
        </section>
      </div>
    </main>
  );
}
