import React, {useEffect, useRef, useState} from 'react'
import {ArrowLeft, ArrowRight, Eye, EyeOff, LoaderCircle, Mail, MailCheck, ShieldAlert, X} from 'lucide-react'
import {firebaseConfigured} from '../firebase'
import {resetPassword} from '../api/client'

function GoogleButton({login, disabled}) {
  const useLocalhost = typeof location !== 'undefined' && location.hostname === '127.0.0.1'
  if (useLocalhost) {
    const url = new URL(location.href)
    url.hostname = 'localhost'
    url.hash = 'login'
    return <a className="localGoogle" href={url.href}>Continue with Google on localhost <ArrowRight/></a>
  }
  return <button type="button" className="localGoogle" disabled={disabled} onClick={() => login('google')}>
    <svg aria-hidden="true" viewBox="0 0 24 24">
      <path fill="#4285F4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92a5.06 5.06 0 0 1-2.2 3.32v2.76h3.57c2.09-1.92 3.27-4.75 3.27-8.09z"/>
      <path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.76c-.99.66-2.25 1.06-3.71 1.06-2.87 0-5.31-1.94-6.18-4.55H2.16v2.84A11 11 0 0 0 12 23z"/>
      <path fill="#FBBC05" d="M5.82 14.09a6.6 6.6 0 0 1 0-4.18V7.07H2.16a11 11 0 0 0 0 9.86z"/>
      <path fill="#EA4335" d="M12 5.36c1.62 0 3.06.56 4.2 1.64l3.15-3.15A10.56 10.56 0 0 0 12 1a11 11 0 0 0-9.84 6.07l3.66 2.84c.87-2.61 3.31-4.55 6.18-4.55z"/>
    </svg>Continue with Google
  </button>
}

export default function AuthDialog({onDismiss, ...props}) {
  const ref = useRef(null)
  const locked = !!props.busy || props.step === 'checking'
  useEffect(() => {
    const dialog = ref.current
    dialog.showModal()
    return () => dialog.close()
  }, [])
  function dismiss() {
    if (locked) return
    ref.current.close()
    onDismiss()
  }
  return <dialog className="authDialog" ref={ref} aria-labelledby="account-heading"
    onCancel={event => { event.preventDefault(); dismiss() }}>
    <button className="close plain" type="button" disabled={locked} aria-label="Close sign-in" onClick={dismiss}><X/></button>
    <AccountForm {...props}/>
  </dialog>
}

function AccountForm({step = 'ready', retry, signOut, login, busy, error, onError, onGuest, guest}) {
  const [mode, setMode] = useState('choose')
  const [email, setEmail] = useState('')
  const [visible, setVisible] = useState(false)
  const [sending, setSending] = useState(false)
  const register = mode === 'register'
  const reset = mode === 'reset'
  const disabled = !!busy || sending || step === 'restoring'

  function change(next) {
    setMode(next)
    setVisible(false)
    onError('')
  }

  async function submit(event) {
    event.preventDefault()
    if (disabled) return
    if (reset) {
      setSending(true)
      onError('')
      try {
        await resetPassword(email.trim())
        change('sent')
      } catch (err) {
        onError(err.message)
      } finally {
        setSending(false)
      }
      return
    }
    const fields = new FormData(event.currentTarget)
    const password = fields.get('password')
    if (register && password !== fields.get('confirm')) {
      onError('The passwords don’t match. Check both fields and try again.')
      event.currentTarget.elements.confirm.focus()
      return
    }
    login(mode, {email: email.trim(), password})
  }

  if (step === 'blocked' || step === 'expired') {
    return <div className="authStatus">
      <ShieldAlert/>
      <h2 id="account-heading">{step === 'expired' ? 'Session expired' : 'Workspace unavailable'}</h2>
      <p role="alert">{error}</p>
      {step === 'blocked' && <button className="primary" disabled={!!busy} onClick={retry}>Try again</button>}
      <button className={step === 'expired' ? 'primary' : 'authLink'} disabled={!!busy} onClick={signOut}>Back to sign in</button>
    </div>
  }

  if (step === 'checking') {
    return <div className="authStatus" role="status">
      <LoaderCircle className="authSpinner"/>
      <h2 id="account-heading">Opening your workspace</h2>
    </div>
  }

  if (mode === 'sent') {
    return <div className="authStatus" role="status">
      <MailCheck/>
      <h2 id="account-heading">Check your inbox</h2>
      <p>If an account exists for <strong>{email}</strong>, you’ll receive a password reset link.</p>
      <button className="primary" onClick={() => change('login')}>Back to sign in</button>
    </div>
  }

  if (mode === 'choose') {
    return <>
      <h2 id="account-heading">Sign in to SilentLeak</h2>
      <div className="authMethods">
        {firebaseConfigured && <GoogleButton login={login} disabled={disabled}/>}
        <button type="button" className="primary" disabled={disabled} onClick={() => change('login')}>
          <Mail/> Sign in with email
        </button>
      </div>
      <p>New to SilentLeak?{' '}
        <button type="button" className="authLink" disabled={disabled} onClick={() => change('register')}>Create an account</button>
      </p>
      {error && <p role="alert">{error}</p>}
      {busy && <p role="status">{busy}</p>}
      <button type="button" className="authLink authGuest" disabled={disabled} onClick={onGuest}>
        {guest ? 'Return to guest workspace' : 'Continue as guest'} <ArrowRight/>
      </button>
    </>
  }

  return <>
    <button className="authLink authBack" type="button" disabled={disabled} onClick={() => change(reset ? 'login' : 'choose')}>
      <ArrowLeft/> Back
    </button>
    <h2 id="account-heading">{reset ? 'Reset password' : register ? 'Create an account' : 'Sign in with email'}</h2>
    {reset && <p>Enter your email address to request a password reset link.</p>}
    <form onSubmit={submit} onChange={() => error && onError('')} aria-busy={disabled}>
      <label htmlFor="auth-email">Email address</label>
      <input id="auth-email" name="email" type="email" autoComplete="email" required
        placeholder="you@company.com" value={email} onChange={e => setEmail(e.target.value)} disabled={disabled}/>
      {!reset && <div key={mode} className="authPasswords">
        <div className="passwordLabel">
          <label htmlFor="auth-password">Password</label>
          {firebaseConfigured && !register && <button type="button" className="authLink" disabled={disabled}
            onClick={() => change('reset')}>Forgot password?</button>}
        </div>
        <div className="passwordField">
          <input id="auth-password" name="password" type={visible ? 'text' : 'password'} required
            placeholder={register ? 'At least 8 characters' : 'Enter your password'} minLength={register ? 8 : undefined}
            autoComplete={register ? 'new-password' : 'current-password'} disabled={disabled}/>
          <button type="button" aria-label={visible ? 'Hide password' : 'Show password'}
            onClick={() => setVisible(!visible)}>{visible ? <EyeOff/> : <Eye/>}</button>
        </div>
        {register && <>
          <label htmlFor="auth-confirm">Confirm password</label>
          <input id="auth-confirm" name="confirm" type={visible ? 'text' : 'password'}
            autoComplete="new-password" required disabled={disabled}/>
        </>}
      </div>}
      {error && <p role="alert">{error}</p>}
      <button className="primary" disabled={disabled}>
        {sending ? 'Sending…' : busy || (reset ? 'Send reset link' : register ? 'Create account' : 'Sign in')}
        {disabled ? <LoaderCircle className="authSpinner"/> : <ArrowRight/>}
      </button>
    </form>
  </>
}
