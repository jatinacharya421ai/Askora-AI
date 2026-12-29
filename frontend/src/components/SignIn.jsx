import { useEffect, useState } from 'react'
import { FcGoogle } from 'react-icons/fc'
import { useDispatch } from 'react-redux'
import { getGoogleIdToken, preloadGoogle } from '../../firebase.js'
import { login } from '../features/auth.api.js'
import { userLoaded } from '../redux/user.slice.js'
import { AGENTS } from '../utils/agents.js'
import { errorMessage } from '../utils/axios.js'
import Mark from './Mark.jsx'

const SPECIALISTS = Object.entries(AGENTS).filter(([, agent]) => agent.cost)

export default function SignIn() {
  const dispatch = useDispatch()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => {
    preloadGoogle()
  }, [])

  const signIn = async () => {
    setBusy(true)
    setError('')
    try {
      const token = await getGoogleIdToken()
      if (token) dispatch(userLoaded(await login(token)))
    } catch (reason) {
      setError(errorMessage(reason, 'Sign-in failed. Please try again.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="grid min-h-dvh content-center gap-14 px-6 py-12 md:grid-cols-[minmax(0,26rem)_minmax(0,24rem)] md:justify-center md:gap-24">
      <section className="self-center">
        <div className="flex items-center gap-3 text-lg font-semibold"><Mark />Askora AI</div>
        <h1 className="mt-10 text-4xl leading-tight font-semibold text-balance">Eight specialists, one conversation.</h1>
        <p className="mt-4 text-muted">
          Ask a question, attach a file or describe what you want made. The right specialist picks it up.
        </p>
        <button type="button" className="primary-button mt-8 w-full sm:w-auto" onClick={signIn} disabled={busy}>
          <FcGoogle className="size-5" aria-hidden="true" />
          {busy ? 'Signing in…' : 'Continue with Google'}
        </button>
        <p role="alert" className="mt-4 min-h-6 text-sm text-danger">{error}</p>
      </section>
      <table className="w-full self-center text-sm">
        <caption className="pb-3 text-left text-muted">What each answer costs, in credits</caption>
        <tbody>
          {SPECIALISTS.map(([name, { label, icon: Icon, cost }]) => (
            <tr key={name} className="border-t border-line">
              <th scope="row" className="flex items-center gap-3 py-2.5 text-left font-normal">
                <Icon className="size-4 text-muted" aria-hidden="true" />{label}
              </th>
              <td className="label text-right">{cost}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </main>
  )
}
