// Google sign-in. Only the sign-in screen loads the SDK.
const config = {
  apiKey: import.meta.env.VITE_FIREBASE_API_KEY,
  authDomain: import.meta.env.VITE_FIREBASE_AUTH_DOMAIN,
  projectId: import.meta.env.VITE_FIREBASE_PROJECT_ID,
  appId: import.meta.env.VITE_FIREBASE_APP_ID,
}
const CANCELLED = new Set(['auth/popup-closed-by-user', 'auth/cancelled-popup-request', 'auth/user-cancelled'])

let sdk
function loadSdk() {
  sdk ??= Promise.all([import('firebase/app'), import('firebase/auth')]).catch((error) => {
    sdk = undefined
    throw new Error('Google sign-in could not load. Check your connection.', { cause: error })
  })
  return sdk
}

/** Load early: browsers block a popup that opens too long after the click. */
export const preloadGoogle = () => loadSdk().catch(() => {})

/** Returns a Firebase ID token, or null if the person closed the popup. */
export async function getGoogleIdToken() {
  if (!config.apiKey || !config.projectId) {
    throw new Error('Google sign-in is not set up yet. Add the Firebase values to .env and restart.')
  }
  const [{ getApps, initializeApp }, { GoogleAuthProvider, getAuth, signInWithPopup }] = await loadSdk()
  const app = getApps()[0] ?? initializeApp(config)
  try {
    const result = await signInWithPopup(getAuth(app), new GoogleAuthProvider())
    return await result.user.getIdToken()
  } catch (error) {
    if (CANCELLED.has(error.code)) return null
    if (error.code === 'auth/popup-blocked') {
      throw new Error('Your browser blocked the sign-in window. Allow pop-ups and try again.', { cause: error })
    }
    throw new Error('Google sign-in failed. Please try again.', { cause: error })
  }
}
