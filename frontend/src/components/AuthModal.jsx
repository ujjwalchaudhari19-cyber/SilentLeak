import React, { useEffect, useState } from 'react';

export default function AuthModal({ isOpen, onClose, onLogin, onRegister, onGuest }) {
  const [tab, setTab] = useState('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!isOpen) return;
    function handleKeyDown(e) {
      if (e.key === 'Escape') {
        onClose();
      }
    }
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  async function handleSubmit(e) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      if (tab === 'login') {
        await onLogin(email.trim(), password);
      } else {
        await onRegister(email.trim(), password);
      }
      onClose();
    } catch (err) {
      setError(err?.message || 'Authentication failed.');
    } finally {
      setSubmitting(false);
    }
  }

  async function handleGuestClick() {
    setError(null);
    setSubmitting(true);
    try {
      await onGuest();
      onClose();
    } catch (err) {
      setError(err?.message || 'Could not start guest session.');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="auth-modal-title"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="modal-panel">
        <div className="modal-header">
          <h2 id="auth-modal-title" className="modal-title">
            {tab === 'login' ? 'Sign in to SilentLeak' : 'Create local account'}
          </h2>
          <button type="button" className="btn btn--subtle" onClick={onClose}>
            Close
          </button>
        </div>

        <div className="segmented-control" style={{ marginBottom: '16px' }}>
          <button
            type="button"
            className={`segmented-btn ${tab === 'login' ? 'segmented-btn--active' : ''}`}
            onClick={() => {
              setTab('login');
              setError(null);
            }}
          >
            Login
          </button>
          <button
            type="button"
            className={`segmented-btn ${tab === 'register' ? 'segmented-btn--active' : ''}`}
            onClick={() => {
              setTab('register');
              setError(null);
            }}
          >
            Register
          </button>
        </div>

        {error ? (
          <div className="banner banner--error" role="alert" style={{ marginTop: 0, marginBottom: '12px' }}>
            <span>{error}</span>
          </div>
        ) : null}

        <form className="modal-form" onSubmit={handleSubmit}>
          <div className="field-group">
            <label className="field-label" htmlFor="auth-email">
              Email
            </label>
            <input
              id="auth-email"
              className="input"
              type="email"
              required
              autoFocus
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </div>

          <div className="field-group">
            <label className="field-label" htmlFor="auth-password">
              Password
            </label>
            <input
              id="auth-password"
              className="input"
              type="password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </div>

          <div className="modal-actions">
            <button type="button" className="btn" onClick={handleGuestClick} disabled={submitting}>
              Continue as guest
            </button>
            <button type="submit" className="btn btn--primary" disabled={submitting}>
              {submitting ? 'Submitting...' : tab === 'login' ? 'Login' : 'Register'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
