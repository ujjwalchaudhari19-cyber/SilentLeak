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
  onViewPastActivities,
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

        {authMode === 'user' ? (
          <>
            {onViewPastActivities && !showNewScan ? (
              <button
                type="button"
                className="btn btn--secondary btn--subtle"
                onClick={onViewPastActivities}
              >
                View past activities
              </button>
            ) : null}
            <span className="header-user" title={userEmail || 'Signed in'}>
              {userEmail || 'Account'}
            </span>
            <button
              type="button"
              className="btn btn--secondary btn--subtle"
              onClick={onSelectGuest}
            >
              Sign out
            </button>
          </>
        ) : (
          <div className="segmented-control" role="group" aria-label="Session mode">
            <button
              type="button"
              className="segmented-btn segmented-btn--active"
              onClick={onSelectGuest}
            >
              Guest
            </button>
            <button
              type="button"
              className="segmented-btn"
              onClick={onOpenLogin}
            >
              Login
            </button>
          </div>
        )}
      </div>
    </header>
  );
}
