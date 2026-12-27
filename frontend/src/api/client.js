const base = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '')
export const demoUrl = import.meta.env.VITE_DEMO_CSV_URL?.trim() || '/engine-sample.csv'
let token
let firebaseUser = null
let sessionVersion = 0
let onUnauthorized
let workspace = ''
const READ_TTL_MS = 8000
const readCache = new Map()
const inFlight = new Map()
let generation = 0
import { firebaseConfigured, loadFirebaseAuth, signInWithGoogle } from '../firebase.js'

function clearReadCache() {
  generation++
  readCache.clear()
  inFlight.clear()
}

async function request(path, body, accessToken = token) {
  const version = sessionVersion
  if (firebaseUser && accessToken === token) {
    const user = firebaseUser
    let refreshed
    try {
      refreshed = await user.getIdToken()
    } catch (error) {
      if (version === sessionVersion && ['auth/user-disabled', 'auth/user-token-expired', 'auth/invalid-user-token'].includes(error.code)) {
        onUnauthorized?.()
        throw Object.assign(new Error('Your session has expired. Sign in again.'), {status:401})
      }
      throw authError(error)
    }
    if (version !== sessionVersion) throw new Error('The workspace changed. Please retry.')
    if (refreshed !== token) clearReadCache()
    accessToken = token = refreshed
  }
  const method = body ? 'POST' : 'GET'
  const key = method === 'GET' ? [generation,accessToken || 'public',workspace,path].join('|') : ''
  if (key) {
    const cached = readCache.get(key)
    if (cached && cached.until > Date.now()) return cached.data
    if (inFlight.has(key)) return inFlight.get(key)
  } else if (method !== 'GET') {
    clearReadCache()
  }
  const pending = performRequest(path,body,accessToken,key,method)
  if (!key) return pending
  inFlight.set(key,pending)
  try { return await pending }
  finally { inFlight.delete(key) }
}

async function performRequest(path,body,accessToken,key,method) {
  const version = sessionVersion
  const headers = {}
  if (accessToken) headers.Authorization = 'Bearer ' + accessToken
  if (workspace && accessToken === token) headers['X-Workspace'] = workspace
  if (body && !(body instanceof FormData)) {
    headers['Content-Type'] = 'application/json'
    body = JSON.stringify(body)
  }
  let response
  try {
    response = await fetch(base + '/api/' + path, {
      method, headers, body, cache: 'no-store', signal: AbortSignal.timeout(
        method === 'GET' || path.startsWith('auth/') ? 20000 : 120000
      )
    })
  } catch {
    throw new Error('Cannot reach the API. Check the connection and try again.')
  }
  const data = await response.json().catch(() => null)
  if (version !== sessionVersion) throw new Error('Your session changed. Please retry.')
  if (!response.ok || !data) {
    const line = data?.error?.details?.line
    const error = new Error((line ? 'Row ' + line + ' · ' : '') + (data?.error?.message || 'The API is unavailable. Try again.'))
    error.status = response.status
    error.code = data?.error?.code
    if (response.status === 401 && accessToken && accessToken === token) onUnauthorized?.()
    throw error
  }
  if (key && key.startsWith(generation + '|')) {
    readCache.set(key, {data,until:Date.now()+READ_TTL_MS})
    if (readCache.size>120) {
      const oldest=readCache.keys().next().value
      if (oldest) readCache.delete(oldest)
    }
  }
  return data
}

function authError(error) {
  const messages = {
    'auth/unauthorized-domain': 'Google sign-in is unavailable at this address. Open the authorized site and try again.',
    'auth/popup-blocked': 'Allow popups for SilentLeak, then select Continue with Google again.',
    'auth/popup-closed-by-user': 'Google sign-in was closed before it finished. Select Continue with Google to retry.',
    'auth/cancelled-popup-request': 'Another sign-in window was opened. Please try again.',
    'auth/user-disabled': 'This account is disabled. Contact your administrator.',
    'auth/invalid-oauth-client-id': 'The Google provider needs to be configured in Firebase Authentication.',
    'auth/operation-not-allowed': 'This sign-in method is disabled for this project.',
    'auth/account-exists-with-different-credential': 'This email already uses another sign-in method. Sign in with that method.',
    'auth/email-already-in-use': 'An account with this email already exists.',
    'auth/invalid-credential': 'Invalid email or password.',
    'auth/weak-password': 'Choose a password with at least 6 characters.',
    'auth/invalid-email': 'Enter a valid email address.',
    'auth/too-many-requests': 'Too many attempts. Try again shortly.',
    'auth/network-request-failed': 'Cannot reach Firebase Authentication. Check the connection and try again.',
    'auth/web-storage-unsupported': 'Allow site storage for SilentLeak and try again.',
  }
  return new Error(messages[error?.code] || 'Firebase Authentication could not complete the request.')
}

async function firebaseSession(user) {
  const session = {
    access_token: await user.getIdToken(), token_type: 'bearer',
    mode: 'user', email: user.email, name: user.displayName || '', uid: user.uid,
  }
  restore(session, user)
  return session
}

export async function authenticate(action, credentials = {}) {
  if (action === 'google' && !firebaseConfigured) {
    throw new Error('Google sign-in is unavailable for this site.')
  }
  if (firebaseConfigured && ['login', 'register', 'google'].includes(action)) {
    const { email, password } = credentials
    try {
      if (action === 'google') {
        const result = await signInWithGoogle()
        return await firebaseSession(result.user)
      }
      const firebaseAuth = await loadFirebaseAuth()
      const sdk = await import('firebase/auth')
      const result = action === 'register'
        ? await sdk.createUserWithEmailAndPassword(firebaseAuth, email, password)
        : await sdk.signInWithEmailAndPassword(firebaseAuth, email, password)
      return await firebaseSession(result.user)
    } catch (error) {
      if (action === 'google' && error.code === 'auth/invalid-credential') {
        throw new Error('Google could not verify this account. Select your account again.')
      }
      throw authError(error)
    }
  }
  const session = await request('auth/' + action, credentials, null)
  restore(session)
  return session
}

export async function signOut() {
  if (firebaseConfigured) {
    const auth = await loadFirebaseAuth()
    await auth.signOut()
  }
  restore({})
}

// Only watch a workspace that has already passed the API check.
export function watchSession(account, expired) {
  let active = true
  let unsubscribe
  onUnauthorized = expired
  if (account.uid && firebaseConfigured) {
    loadFirebaseAuth().then(auth => {
      if (!active) return
      unsubscribe = auth.onAuthStateChanged(user => {
        if (active && user?.uid !== account.uid) expired()
      })
    })
  }
  return () => {
    active = false
    unsubscribe?.()
    onUnauthorized = undefined
  }
}

export async function resetPassword(email) {
  try {
    const auth = await loadFirebaseAuth()
    const {sendPasswordResetEmail} = await import('firebase/auth')
    await sendPasswordResetEmail(auth, email)
  } catch (error) {
    if (error.code !== 'auth/user-not-found') throw authError(error)
  }
}

export async function openWorkspace() {
  const [choices, result, records, verified] = await Promise.all([
    workspaces(), feed(), history(), privacy().catch(error => {
      if (error.status === 401) throw error
      return false
    }),
  ])
  return {choices, result, records, verified}
}

export const privacy = () => request('privacy/status').then(r => r.zero_raw_data_retained)
export const feed = () => request('alerts')

export async function scan(file, dates = [], accessToken = token, path = 'scan') {
  if (!file) {
    if (!demoUrl) throw new Error('No demo dataset configured.')
    const response = await fetch(demoUrl).catch(() => null)
    if (!response?.ok) throw new Error('Demo CSV unavailable.')
    file = new File([await response.blob()], 'demo.csv', {type:'text/csv'})
  }
  const form = new FormData()
  form.append('file', new Blob([file], {type:'text/csv'}), file.name)
  form.append('promo_dates', JSON.stringify(dates))
  return request(path, form, accessToken)
}

export async function explore() {
  const guest = await request('auth/guest', {}, null)
  const result = await scan(null, [], guest.access_token)
  const alert = result.alerts[0]
  if (!alert) throw new Error('The demo scan returned no alerts.')
  const replay = await request('replay/' + encodeURIComponent(alert.alert_id), undefined, guest.access_token)
  return {alert, replay}
}

export const timeline = id => request('replay/' + encodeURIComponent(id))
export const feedback = (id, verdict, start) => request('feedback?start='+encodeURIComponent(start), {alert_id:id, verdict})
export const ticket = id => request('tickets/draft', {alert_id:id})

export const validate = (file,dates) => scan(file,dates,token,'validate')
export const history = () => request('incidents')
export const change = (a,action,fixed_on) => request('incidents',{alert_id:a.alert_id,start:a.leak_dates[0],action,fixed_on})
export const pastReplay = a => request('incidents/'+a.leak_dates[0]+'/'+encodeURIComponent(a.alert_id)+'/replay')
export const simulate = scenario => request('demo/'+scenario,{})
export const scanDatabase = data => request('scan/database',data)

export function restore(session, user = null) {
  sessionVersion++
  clearReadCache()
  workspace = ''
  firebaseUser = user
  token = session.access_token
}

export async function startDemo() {
  const guest = await request('auth/guest', {}, null)
  restore(guest)
  return guest
}

export async function exitDemo(session) {
  const user = session.mode === 'user' && firebaseConfigured
    ? (await loadFirebaseAuth()).currentUser : null
  if (firebaseConfigured && session.mode === 'user' && (!user || user.uid !== session.uid)) {
    throw new Error('Your session has ended. Sign in again.')
  }
  restore(session, user)
}
export async function restoreFirebaseSession() {
  if (!firebaseConfigured) return null
  const firebaseAuth = await loadFirebaseAuth()
  await firebaseAuth.authStateReady()
  const user = firebaseAuth?.currentUser
  return user ? firebaseSession(user) : null
}
export function setWorkspace(id) {
  if (workspace !== (id || '')) {
    sessionVersion++
    clearReadCache()
  }
  workspace = id || ''
}
export const workspaces = () => request('workspaces')
export const ask = (a,topic) => request('ask',{alert_id:a.alert_id,start:a.leak_dates[0],topic})
export const preview = a => request('delivery/preview',{alert_id:a.alert_id})
export const deliver = (a,channel,revision) => request('delivery/send',{alert_id:a.alert_id,channel,revision,approved:true})
