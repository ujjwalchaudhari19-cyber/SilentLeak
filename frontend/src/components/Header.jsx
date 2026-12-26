import React from 'react';
import SilentLeakLogo from './SilentLeakLogo.jsx';

export default function Header({
  showLogo = true,
  isSampleData,
  privacyVerified,
  authMode,
  userEmail,
  onSelectGuest,
  onOpenLogin,
  onNewScan,
  showNewScan = false,
}) {
  return (
    <header className={`site-header ${showLogo ? 'site-header--dark' : 'site-header--light'}`}>
      <div className="header-left">
        {showLogo ? (
          <div className="brand-wrap">
            <SilentLeakLogo size={24} light />
            <span className="brand-mark">SilentLeak</span>
          </div>
        ) : (
          <div className="header-left-actions">
            {showNewScan ? (
              <button type="button" className="btn btn--secondary" onClick={onNewScan}>
                New scan
              </button>
            ) : null}
          </div>
        )}
      </div>

      <div className="header-right">
        {isSampleData ? <span className="status-tag">Sample data</span> : null}
        {privacyVerified ? (
          <span className="status-tag status-tag--verified">Zero raw data retained</span>
        ) : null}

        {authMode === 'user' && userEmail ? (
          <span className="header-user">{userEmail}</span>
        ) : null}

        <div className="segmented-control" role="group" aria-label="Session mode">
          <button
            type="button"
            className={`segmented-btn ${authMode === 'guest' ? 'segmented-btn--active' : ''}`}
            onClick={onSelectGuest}
          >
            Guest
          </button>
          <button
            type="button"
            className={`segmented-btn ${authMode === 'user' ? 'segmented-btn--active' : ''}`}
            onClick={onOpenLogin}
          >
            Login
          </button>
        </div>
      </div>
    </header>
  );
}
