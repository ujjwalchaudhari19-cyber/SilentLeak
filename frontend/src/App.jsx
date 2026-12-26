import React, { useCallback, useEffect, useState } from 'react';
import {
  IS_MOCK_MODE,
  draftTicket,
  enterGuestSession,
  getAlerts,
  getPrivacyStatus,
  getReplay,
  loadDemoDataset,
  loginUser,
  registerUser,
  scanCsvFile,
  submitFeedback,
} from './api/client.js';
import Header from './components/Header.jsx';
import AuthModal from './components/AuthModal.jsx';
import UploadPanel from './components/UploadPanel.jsx';
import AlertsFeed from './components/AlertsFeed.jsx';
import FeedbackBar from './components/FeedbackBar.jsx';
import TicketPreview from './components/TicketPreview.jsx';
import TopLineVsSliceChart from './components/charts/TopLineVsSliceChart.jsx';
import BaselineBarChart from './components/charts/BaselineBarChart.jsx';
import AdtributorTree from './components/charts/AdtributorTree.jsx';
import ReplaySlider from './components/replay/ReplaySlider.jsx';

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

function formatInr(amount) {
  return `₹${Number(amount || 0).toLocaleString('en-IN')}`;
}

function formatFileSize(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function formatDateRange(dates) {
  if (!Array.isArray(dates) || dates.length === 0) return '—';
  const parse = (iso) => {
    const [y, m, d] = String(iso).split('-').map(Number);
    return { y, m, d };
  };
  const start = parse(dates[0]);
  const end = parse(dates[dates.length - 1]);
  if (!start.y || !end.y) return dates.join(' – ');
  if (start.y === end.y && start.m === end.m) {
    return start.d === end.d
      ? `${start.d} ${MONTHS[start.m - 1]} ${start.y}`
      : `${start.d}–${end.d} ${MONTHS[start.m - 1]} ${start.y}`;
  }
  return `${start.d} ${MONTHS[start.m - 1]} – ${end.d} ${MONTHS[end.m - 1]} ${end.y}`;
}

function formatRatePct(rate) {
  const num = Number(rate || 0);
  return Number.isInteger(num) ? `${num}%` : `${num.toFixed(1)}%`;
}

function formatTriggerPhrase(trigger) {
  if (!trigger) return '';
  return `after ${trigger.charAt(0).toLowerCase()}${trigger.slice(1)}`;
}

function classifyScanError(err) {
  const msg = String(err?.message || 'Scan failed.');
  const details = err?.details || {};
  if (err?.code === 'SCAN_NOT_CONNECTED') {
    return {
      title: 'File scanning not connected',
      message: msg,
      offerSample: true,
    };
  }
  if (details.pii_detected || msg.toLowerCase().includes('pii')) {
    return {
      title: 'Personal data detected',
      message: msg,
      details: details.stripped_columns ? `Detected: ${details.stripped_columns.join(', ')}` : null,
    };
  }
  if (msg.toLowerCase().includes('missing required columns')) {
    return {
      title: 'Missing required columns',
      message: msg,
    };
  }
  if (err?.code === 'VALIDATION_ERROR') {
    return {
      title: 'Invalid CSV file',
      message: msg,
      details: Array.isArray(details.errors) ? details.errors.join(' · ') : null,
    };
  }
  return {
    title: 'Server error',
    message: msg,
  };
}

export default function App() {
  const [step, setStep] = useState('start'); // 'start' | 'analysing' | 'report'
  const [authMode, setAuthMode] = useState('guest');
  const [userEmail, setUserEmail] = useState('');
  const [authModalOpen, setAuthModalOpen] = useState(false);

  const [privacyVerified, setPrivacyVerified] = useState(false);
  const [isSampleData, setIsSampleData] = useState(false);
  const [analysingFile, setAnalysingFile] = useState(null);

  const [alerts, setAlerts] = useState([]);
  const [selectedAlertId, setSelectedAlertId] = useState(null);
  const [excludedDates, setExcludedDates] = useState([]);
  const [replayData, setReplayData] = useState(null);
  const [ticket, setTicket] = useState(null);
  const [ticketLoading, setTicketLoading] = useState(false);

  const [isSubmittingFeedback, setIsSubmittingFeedback] = useState(false);
  const [startError, setStartError] = useState(null);
  const [reportError, setReportError] = useState(null);

  const selectedAlert = alerts.find((a) => a.alert_id === selectedAlertId) || alerts[0] || null;

  const loadAlertDetails = useCallback(async (alertId) => {
    if (!alertId) {
      setReplayData(null);
      setTicket(null);
      return;
    }
    setTicketLoading(true);
    try {
      const [replayRes, ticketRes] = await Promise.all([
        getReplay(alertId),
        draftTicket(alertId),
      ]);
      setReplayData(replayRes);
      setTicket(ticketRes);
    } catch (err) {
      setReportError({
        title: 'Server error',
        message: err?.message || 'Failed to load replay or ticket draft.',
      });
    } finally {
      setTicketLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    async function initAuth() {
      try {
        await enterGuestSession();
        if (!IS_MOCK_MODE) {
          const privacy = await getPrivacyStatus();
          if (active && privacy) {
            setPrivacyVerified(
              Boolean(
                privacy.zero_raw_data_retained &&
                  privacy.raw_order_rows === 0 &&
                  privacy.pii_columns_stored === 0
              )
            );
          }
        }
      } catch {
        // Non-blocking on Start screen
      }
    }
    initAuth();
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (step === 'report' && selectedAlert?.alert_id) {
      loadAlertDetails(selectedAlert.alert_id);
    }
  }, [step, selectedAlert?.alert_id, loadAlertDetails]);

  async function handleFileSelected(file, promoDates = []) {
    setStartError(null);
    setReportError(null);

    const isCsv =
      file.name.toLowerCase().endsWith('.csv') ||
      file.type === 'text/csv' ||
      file.type === 'application/vnd.ms-excel';

    if (!isCsv) {
      setStartError({
        title: 'Wrong file type',
        message: `"${file.name}" is not a CSV file. Please upload a .csv file with the 8 required columns.`,
      });
      return;
    }

    if (IS_MOCK_MODE) {
      setStartError({
        title: 'File scanning not connected',
        message: `Cannot analyse "${file.name}" in sample mode. Connect the backend API or view the sample report instead.`,
        offerSample: true,
      });
      return;
    }

    setAnalysingFile({ name: file.name, size: formatFileSize(file.size) });
    setStep('analysing');

    try {
      const res = await scanCsvFile(file, promoDates);
      const list = res?.alerts || [];
      setIsSampleData(false);
      setAlerts(list);
      setSelectedAlertId(list[0]?.alert_id || null);
      setStep('report');
    } catch (err) {
      setReportError(classifyScanError(err));
      setAlerts([]);
      setSelectedAlertId(null);
      setStep('report');
    }
  }

  async function handleTrySample(promoDates = []) {
    setStartError(null);
    setReportError(null);
    setAnalysingFile({ name: 'Sample payment dataset', size: '32 days' });
    setStep('analysing');

    try {
      const res = await loadDemoDataset(promoDates);
      const list = res?.alerts || [];
      setIsSampleData(true);
      setAlerts(list);
      setSelectedAlertId(list[0]?.alert_id || null);
      setStep('report');
    } catch (err) {
      setReportError(classifyScanError(err));
      setAlerts([]);
      setSelectedAlertId(null);
      setStep('report');
    }
  }

  function handleNewScan() {
    setStartError(null);
    setReportError(null);
    setAnalysingFile(null);
    setAlerts([]);
    setSelectedAlertId(null);
    setReplayData(null);
    setTicket(null);
    setIsSampleData(false);
    setStep('start');
  }

  async function handleFeedback(alertId, verdict) {
    setReportError(null);
    setIsSubmittingFeedback(true);
    try {
      const res = await submitFeedback(alertId, verdict);
      setAlerts(res?.alerts || []);
      setExcludedDates(res?.excluded_dates || []);
    } catch (err) {
      setReportError({
        title: 'Feedback failed',
        message: err?.message || 'Could not record feedback.',
      });
    } finally {
      setIsSubmittingFeedback(false);
    }
  }

  async function handleSelectGuest() {
    setStartError(null);
    setReportError(null);
    try {
      await enterGuestSession();
      setAuthMode('guest');
      setUserEmail('');
      setAlerts([]);
      setSelectedAlertId(null);
      setExcludedDates([]);
      setReplayData(null);
      setTicket(null);
      setIsSampleData(false);
      setStep('start');
    } catch {
      // Ignore
    }
  }

  async function handleViewPastActivities() {
    setStartError(null);
    setReportError(null);
    try {
      const res = await getAlerts();
      const list = res?.alerts || [];
      setAlerts(list);
      setExcludedDates(res?.excluded_dates || []);
      setSelectedAlertId(list[0]?.alert_id || null);
      setIsSampleData(false);
      if (list.length === 0) {
        setStartError({
          title: 'No past activities yet',
          message: 'You have no saved scans on this account yet. Upload a CSV or try sample data below.',
        });
        return;
      }
      setStep('report');
    } catch (err) {
      setStartError({
        title: 'Could not load past activities',
        message: err?.message || 'Failed to fetch saved alerts.',
      });
    }
  }

  async function handleLogin(email, password) {
    const res = await loginUser(email, password);
    setAuthMode('user');
    setUserEmail(res?.email || email);
    const alertsRes = await getAlerts();
    const list = alertsRes?.alerts || [];
    setAlerts(list);
    setExcludedDates(alertsRes?.excluded_dates || []);
    setSelectedAlertId(list[0]?.alert_id || null);
    setIsSampleData(false);
    if (list.length > 0) {
      setStep('report');
    }
  }

  async function handleRegister(email, password) {
    const res = await registerUser(email, password);
    setAuthMode('user');
    setUserEmail(res?.email || email);
    setAlerts([]);
    setExcludedDates([]);
    setSelectedAlertId(null);
  }

  if (step === 'start') {
    return (
      <div className="start-page">
        <Header
          showLogo
          isSampleData={false}
          privacyVerified={privacyVerified}
          authMode={authMode}
          userEmail={userEmail}
          onSelectGuest={handleSelectGuest}
          onOpenLogin={() => setAuthModalOpen(true)}
          onViewPastActivities={handleViewPastActivities}
        />
        <UploadPanel
          onFileSelected={handleFileSelected}
          onTrySample={handleTrySample}
          startError={startError}
        />
        <AuthModal
          isOpen={authModalOpen}
          onClose={() => setAuthModalOpen(false)}
          onLogin={handleLogin}
          onRegister={handleRegister}
          onGuest={handleSelectGuest}
        />
      </div>
    );
  }

  if (step === 'analysing') {
    return (
      <div className="start-page">
        <Header
          showLogo
          isSampleData={false}
          privacyVerified={privacyVerified}
          authMode={authMode}
          userEmail={userEmail}
          onSelectGuest={handleSelectGuest}
          onOpenLogin={() => setAuthModalOpen(true)}
          onViewPastActivities={handleViewPastActivities}
        />
        <main className="start-wrap">
          <div className="start-container">
            <section className="analysing-card" aria-live="polite">
              <h1 className="drop-title">Scanning payments data</h1>
              <p className="analysing-meta">
                {analysingFile?.name} · {analysingFile?.size}
              </p>
              <div className="progress-track" role="progressbar" aria-label="Scanning CSV">
                <div className="progress-bar-indeterminate" />
              </div>
            </section>
          </div>
        </main>
      </div>
    );
  }

  return (
    <div className="report-layout">
      <AlertsFeed
        alerts={alerts}
        selectedAlertId={selectedAlert?.alert_id || null}
        onSelectAlert={(id) => setSelectedAlertId(id)}
      />

      <main className="report-main">
        <Header
          showLogo={false}
          showNewScan
          onNewScan={handleNewScan}
          isSampleData={isSampleData}
          privacyVerified={privacyVerified}
          authMode={authMode}
          userEmail={userEmail}
          onSelectGuest={handleSelectGuest}
          onOpenLogin={() => setAuthModalOpen(true)}
          onViewPastActivities={handleViewPastActivities}
        />

        <div className="report-content">
          {reportError ? (
            <section className="report-state-box" role="alert">
              <h2>{reportError.title}</h2>
              <p>{reportError.message}</p>
              {reportError.details ? <p>{reportError.details}</p> : null}
              <button type="button" className="btn btn--primary" onClick={handleNewScan}>
                New scan
              </button>
            </section>
          ) : selectedAlert ? (
            <div className="ledger-sheet">
              <div className="sheet-head">
                <div>
                  <h1 className="incident-headline">
                    {selectedAlert.slice} is losing{' '}
                    <span className="loss-text">{formatInr(selectedAlert.daily_loss_inr)}</span> a day{' '}
                    <span className="chart-caption-muted" style={{ fontSize: '0.6em', fontWeight: 500 }}>
                      (3-day average)
                    </span>
                  </h1>
                  <p className="incident-subline">
                    Payments dropped from {formatRatePct(selectedAlert.success_rate_before)} success to{' '}
                    {formatRatePct(selectedAlert.success_rate_after)}
                    {selectedAlert.trigger
                      ? ` ${formatTriggerPhrase(selectedAlert.trigger)}`
                      : ''}
                    .
                  </p>
                </div>
              </div>

              <div className="ledger-strip">
                <div className="ledger-cell">
                  <span className="cell-label">Estimated loss over 3 days</span>
                  <span className="cell-val loss-text">
                    {formatInr(selectedAlert.est_loss_min_inr)}–{formatInr(selectedAlert.est_loss_max_inr)}
                  </span>
                </div>
                <div className="ledger-cell">
                  <span className="cell-label">When it happened</span>
                  <span className="cell-val">{formatDateRange(selectedAlert.leak_dates)}</span>
                </div>
                <div className="ledger-cell">
                  <span className="cell-label">How big the drop is</span>
                  <span className="cell-val">
                    {selectedAlert.drop_pts.toFixed(1)} percentage points ({selectedAlert.drop_pct.toFixed(1)}% relative change)
                  </span>
                </div>
                <div className="ledger-cell">
                  <span className="cell-label">Daily payment attempts</span>
                  <span className="cell-val">{selectedAlert.attempts} attempts/day</span>
                </div>
              </div>

              <div className="sheet-band">
                <TopLineVsSliceChart
                  storewideSeries={selectedAlert.storewide_daily_series}
                  sliceSeries={selectedAlert.slice_daily_series}
                  trigger={selectedAlert.trigger}
                  leakDates={selectedAlert.leak_dates}
                />
              </div>

              <div className="split-band">
                <div className="split-col">
                  <h2 className="band-title">Compared to your last 4 weeks</h2>
                  <BaselineBarChart
                    baselineSeries={selectedAlert.baseline_series}
                    dailyLossInr={selectedAlert.daily_loss_inr}
                    leakDates={selectedAlert.leak_dates}
                  />
                </div>
                <div className="split-col">
                  <h2 className="band-title">Where the problem actually is</h2>
                  <AdtributorTree tree={selectedAlert.adtributor_tree} />
                </div>
              </div>

              <div className="sheet-band">
                <h2 className="band-title">How much money catching this on Day 3 saves</h2>
                <ReplaySlider
                  alertId={selectedAlert.alert_id}
                  replayData={replayData}
                />
              </div>

              <FeedbackBar
                selectedAlert={selectedAlert}
                isSubmitting={isSubmittingFeedback}
                onSubmitFeedback={handleFeedback}
              />

              {excludedDates.length > 0 ? (
                <div className="feedback-bar" style={{ borderTop: 0, paddingTop: 0 }}>
                  <span className="chart-caption-muted">
                    Confirmed leak dates excluded from future baselines: {formatDateRange(excludedDates)}
                  </span>
                </div>
              ) : null}

              <TicketPreview
                ticket={ticket}
                isLoading={ticketLoading}
                isSample={isSampleData}
              />
            </div>
          ) : (
            <section className="report-state-box">
              <h2>No leaks found</h2>
              <p>
                No payment slices showed a statistically significant 3-day drop compared with their 4-week same-weekday median.
              </p>
              <button type="button" className="btn btn--primary" onClick={handleNewScan}>
                New scan
              </button>
            </section>
          )}
        </div>
      </main>

      <AuthModal
        isOpen={authModalOpen}
        onClose={() => setAuthModalOpen(false)}
        onLogin={handleLogin}
        onRegister={handleRegister}
        onGuest={handleSelectGuest}
      />
    </div>
  );
}
