import { motion } from 'framer-motion'
import { X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useDispatch } from 'react-redux'
import { fetchMe } from '../features/auth.api.js'
import { buyPlan, fetchPlans } from '../features/billing.api.js'
import { useDialog } from '../hooks/useDialog.js'
import { billingToggled } from '../redux/ui.slice.js'
import { userLoaded } from '../redux/user.slice.js'
import { errorMessage } from '../utils/axios.js'
import { shortDate } from '../utils/format.js'

export default function BillingDrawer({ user }) {
  const dispatch = useDispatch()
  const [catalog, setCatalog] = useState(null)
  const [busy, setBusy] = useState(null)
  const [notice, setNotice] = useState(null)
  const close = () => dispatch(billingToggled(false))
  // Razorpay opens its own window over the page and needs the keyboard.
  const ref = useDialog(close, { active: !busy })

  useEffect(() => {
    let current = true
    const fail = (error) => current && setNotice({ error: true, text: errorMessage(error, 'Plans could not load.') })
    fetchPlans().then((data) => current && setCatalog(data), fail)
    fetchMe().then((fresh) => dispatch(userLoaded(fresh)), () => {})
    return () => {
      current = false
    }
  }, [dispatch])

  const buy = async (plan) => {
    setBusy(plan.id)
    setNotice(null)
    try {
      if (await buyPlan(plan.id, user)) {
        dispatch(userLoaded(await fetchMe()))
        setNotice({ text: `${plan.credits} credits added.` })
      }
    } catch (error) {
      setNotice({ error: true, text: errorMessage(error, 'The payment could not be completed.') })
    } finally {
      setBusy(null)
    }
  }

  return (
    <div className="fixed inset-0 z-40 flex justify-end">
      <motion.div className="absolute inset-0 bg-black/70" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={close} />
      <motion.section
        ref={ref}
        role="dialog"
        aria-modal="true"
        aria-label="Plans and credits"
        initial={{ x: '100%' }}
        animate={{ x: 0 }}
        exit={{ x: '100%' }}
        transition={{ duration: 0.2, ease: 'easeOut' }}
        className="relative flex w-full max-w-md flex-col overflow-y-auto border-l border-line bg-surface p-5"
      >
        <header className="flex items-center justify-between">
          <h2 className="font-semibold">Plans and credits</h2>
          <button type="button" className="icon-button" aria-label="Close plans" onClick={close}><X className="size-5" /></button>
        </header>
        <dl className="mt-5 grid grid-cols-2 gap-y-1 text-sm">
          <dt className="text-muted">Credits left</dt>
          <dt className="text-muted">Current plan</dt>
          <dd className="font-mono text-2xl tabular-nums">{user.credits}</dd>
          <dd className="text-2xl capitalize">{user.plan}</dd>
          {user.plan !== 'free' && user.planExpiresAt && (
            <dd className="col-span-2 text-muted">Active until {shortDate(user.planExpiresAt)}. Unused credits stay after that.</dd>
          )}
        </dl>
        <ul className="mt-6 border-b border-line">
          {catalog?.plans.map((plan) => (
            <li key={plan.id} className="flex items-center gap-4 border-t border-line py-5">
              <div className="flex-1">
                <h3 className="font-medium">{plan.name}</h3>
                <p className="label">{plan.credits} credits · {plan.validityDays} days</p>
              </div>
              <span className="font-mono tabular-nums">₹{plan.amount}</span>
              <button type="button" className="primary-button" disabled={Boolean(busy) || !catalog.available} onClick={() => buy(plan)} aria-label={`Buy ${plan.name}`}>
                {busy === plan.id ? 'Opening…' : 'Buy'}
              </button>
            </li>
          ))}
        </ul>
        {!catalog && !notice && <p role="status" className="breathe text-sm text-muted">Loading plans…</p>}
        <p role="status" className={`mt-4 text-sm ${notice?.error ? 'text-danger' : 'text-cyan'}`}>{notice?.text}</p>
        {catalog && !catalog.available && (
          <p className="mt-2 text-sm text-muted">Buying credits is not available yet.</p>
        )}
        {catalog?.available && catalog.testMode && (
          <p className="mt-2 text-sm text-muted">
            Test mode: no real money moves. Pay with one of the test cards listed in the Razorpay documentation.
          </p>
        )}
      </motion.section>
    </div>
  )
}
