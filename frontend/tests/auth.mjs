import assert from 'node:assert/strict'
import {createServer} from 'vite'
import React from 'react'
import {renderToStaticMarkup as render} from 'react-dom/server'

// Exercise the real auth client without contacting Firebase or reading a developer's .env.
const server = await createServer({
  configFile:false, envFile:false, appType:'custom',
  optimizeDeps:{noDiscovery:true, include:[]},
  server:{middlewareMode:true, hmr:false, ws:false},
  plugins:[{
    name:'firebase-test-double', enforce:'pre',
    configResolved(config) {
      for (const key of ['API_KEY','AUTH_DOMAIN','PROJECT_ID','APP_ID','MESSAGING_SENDER_ID']) {
        config.env['VITE_FIREBASE_'+key] = 'test'
      }
      config.env.VITE_API_BASE_URL = ''
    },
    resolveId(id) {
      if (id === 'firebase/app' || id === 'firebase/auth') return '\0'+id
    },
    load(id) {
      if (id === '\0firebase/app') return 'export const getApps = () => [], initializeApp = config => config'
      if (id === '\0firebase/auth') return `
        export const getAuth = () => globalThis.testAuth
        export class GoogleAuthProvider {
          setCustomParameters(values) { this.params = values }
        }
        export const signInWithPopup = (auth, provider) => auth.popup(provider)
        export const signInWithEmailAndPassword = (auth, email, password) => auth.emailLogin(email, password)
        export const sendPasswordResetEmail = (auth, email) => auth.reset(email)
      `
    }
  }]
})
const savedFetch = globalThis.fetch
const user = {uid:'one', email:'test@example.org', getIdToken:async () => 'initial'}
const auth = globalThis.testAuth = {
  currentUser:null,
  authStateReady:async () => {},
  signOut:async () => { auth.currentUser = null },
  onAuthStateChanged(fn) {
    auth.listener = fn
    return () => { auth.listener = null }
  }
}
try {
  const api = await server.ssrLoadModule('/src/api/client.js')
  const Dialog = (await server.ssrLoadModule('/src/components/AuthDialog.jsx')).default
  const Site = (await server.ssrLoadModule('/src/Site.jsx')).default
  const landing = render(React.createElement(Site, {initialRoute:'top'}))
  assert.doesNotMatch(landing, /class="authDialog"/)
  const App = (await server.ssrLoadModule('/src/App.jsx')).default
  const firstFrame = render(React.createElement(Site, {initialRoute:'login'}))
  assert.ok(firstFrame.includes(landing), 'The landing page stays behind the dialog')
  assert.match(firstFrame, /<dialog class="authDialog"/)
  assert.match(firstFrame, /Close sign-in/)
  assert.match(firstFrame, /Continue with Google/)
  assert.match(firstFrame, /Sign in with email/)
  assert.doesNotMatch(firstFrame, /Revenue overview|Connect to SilentLeak|Privacy check pending|authPage|authArtwork|auth-password/)
  for (const step of ['checking', 'blocked', 'expired']) {
    const screen = render(React.createElement(Dialog, {step, error:'Verification failed'}))
    assert.match(screen, /<dialog class="authDialog"/)
    assert.doesNotMatch(screen, /Revenue overview|Connect to SilentLeak|Privacy check pending|authPage/)
    if (step === 'checking') assert.match(screen, /Opening your workspace/)
    else assert.match(screen, /Verification failed/)
  }
  for (const route of ['dashboard','upload']) {
    const waiting = render(React.createElement(App, {route}))
    assert.match(waiting, /Checking your session/)
    assert.doesNotMatch(waiting, /Revenue overview|Connect to SilentLeak/)
  }
  const requests = []
  globalThis.fetch = async (url, options) => {
    requests.push({url, ...options})
    return Response.json({alerts:[]})
  }
  assert.equal(await api.restoreFirebaseSession(), null)
  for (const [code, message] of [['popup-blocked', /Allow popups/], ['popup-closed-by-user', /closed/], ['unauthorized-domain', /authorized site/]]) {
    auth.popup = async () => { throw {code:'auth/'+code} }
    await assert.rejects(api.authenticate('google'), message)
  }
  auth.popup = async provider => {
    assert.equal(provider.params.prompt, 'select_account')
    auth.currentUser = user
    return {user}
  }
  const account = await api.authenticate('google')
  assert.equal(account.uid, 'one')
  assert.equal(requests.length, 0, 'Google credentials must stay with Firebase')
  await Promise.all([api.feed(),api.feed()])
  assert.equal(requests.length, 1)
  assert.equal(requests[0].headers.Authorization, 'Bearer initial')
  user.getIdToken = async () => 'refreshed'
  await api.feed()
  assert.equal(requests.at(-1).headers.Authorization, 'Bearer refreshed')
  api.restore({})
  assert.equal((await api.restoreFirebaseSession()).uid, 'one')
  const before = requests.length
  const oldRequest = api.feedback('example', 'real_leak')
  api.setWorkspace('team')
  await assert.rejects(oldRequest, /workspace changed/)
  assert.equal(requests.length, before, 'A pending write cannot follow a workspace switch')
  await api.feed()
  assert.equal(requests.at(-1).headers['X-Workspace'], 'team')
  let expired = 0
  const unsubscribe = api.watchSession(account, () => { expired++ })
  await new Promise(resolve => setImmediate(resolve))
  auth.listener(user)
  assert.equal(expired, 0)
  auth.listener({uid:'different'})
  assert.equal(expired, 1)
  user.getIdToken = async () => { throw {code:'auth/user-token-expired'} }
  await assert.rejects(api.feed(), {status:401})
  assert.equal(expired, 2)
  unsubscribe()
  assert.equal(auth.listener, null)
  await api.signOut()
  assert.equal(await api.restoreFirebaseSession(), null)
  await api.feed()
  assert.deepEqual(requests.at(-1).headers, {})
  auth.emailLogin = async email => {
    assert.equal(email, user.email)
    return {user}
  }
  user.getIdToken = async () => 'email'
  await api.authenticate('login', {email:user.email, password:'synthetic'})
  await api.feed()
  assert.equal(requests.at(-1).headers.Authorization, 'Bearer email')
  auth.reset = async () => { throw {code:'auth/user-not-found'} }
  await api.resetPassword('missing@example.org')
  console.log('Passed Google popup, email, token refresh, workspace, session and logout checks')
} finally {
  globalThis.fetch = savedFetch
  delete globalThis.testAuth
  await server.close()
}
