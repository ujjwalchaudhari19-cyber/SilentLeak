const config = {
  apiKey: import.meta.env.VITE_FIREBASE_API_KEY,
  authDomain: import.meta.env.VITE_FIREBASE_AUTH_DOMAIN,
  projectId: import.meta.env.VITE_FIREBASE_PROJECT_ID,
  appId: import.meta.env.VITE_FIREBASE_APP_ID,
  messagingSenderId: import.meta.env.VITE_FIREBASE_MESSAGING_SENDER_ID,
}

export const firebaseConfigured = Object.values(config).every(Boolean)
let authPromise
let popupSignIn

export function loadFirebaseAuth() {
  if (!firebaseConfigured) return Promise.resolve(null)
  if (!authPromise) authPromise = Promise.all([import('firebase/app'), import('firebase/auth')]).then(([appSdk, authSdk]) => {
    const app = appSdk.getApps().length ? appSdk.getApp() : appSdk.initializeApp(config)
    const auth = authSdk.getAuth(app)
    // Prepare the provider before the form appears so the click opens the popup directly.
    popupSignIn = () => {
      const provider = new authSdk.GoogleAuthProvider()
      provider.setCustomParameters({prompt: 'select_account'})
      return authSdk.signInWithPopup(auth, provider)
    }
    return auth
  }).catch(error => {
    authPromise = undefined
    throw error
  })
  return authPromise
}

export function signInWithGoogle() {
  if (!popupSignIn) throw new Error('Firebase Authentication is not ready.')
  return popupSignIn()
}
