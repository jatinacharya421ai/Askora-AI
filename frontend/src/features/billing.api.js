import { api } from '../utils/axios.js'

const CHECKOUT = 'https://checkout.razorpay.com/v1/checkout.js'
let checkout

export const fetchPlans = () => api.get('/api/billing/plans').then((r) => r.data)
const createOrder = (plan) => api.post('/api/billing/orders', { plan }).then((r) => r.data)
const verifyPayment = (reply) =>
  api.post('/api/billing/verify', {
    razorpay_order_id: reply.razorpay_order_id,
    razorpay_payment_id: reply.razorpay_payment_id,
    razorpay_signature: reply.razorpay_signature,
  })

/** Confirm a finished payment. The bank or our server can be a moment behind, so ask again. */
export async function confirmPayment(reply, { verify = verifyPayment, waits = [1000, 3000, 6000] } = {}) {
  for (let attempt = 0; ; attempt += 1) {
    try {
      await verify(reply)
      return
    } catch (error) {
      const status = error.response?.status
      const final = status >= 400 && status < 500 && status !== 409 && status !== 429
      if (final || attempt === waits.length) {
        throw new Error(
          `Your credits are not confirmed yet. Do not pay again. If they do not appear in a few minutes, contact support with this payment ID: ${reply.razorpay_payment_id}`,
          { cause: error },
        )
      }
      await new Promise((resolve) => setTimeout(resolve, waits[attempt]))
    }
  }
}

function loadCheckout() {
  checkout ??= new Promise((resolve, reject) => {
    if (window.Razorpay) return resolve()
    const script = document.createElement('script')
    script.src = CHECKOUT
    script.onload = resolve
    script.onerror = () => {
      checkout = undefined
      script.remove()
      reject(new Error('The payment window could not load. Check your connection.'))
    }
    document.head.append(script)
  })
  return checkout
}

/** Resolves true once the payment is verified, or false if the window was closed. */
export async function buyPlan(plan, user) {
  const [placed] = await Promise.all([createOrder(plan), loadCheckout()])
  return new Promise((resolve, reject) => {
    const razorpay = new window.Razorpay({
      key: placed.keyId,
      order_id: placed.order.id,
      amount: placed.order.amount,
      currency: placed.order.currency,
      name: 'Askora AI',
      description: `${placed.plan.name}: ${placed.plan.credits} credits`,
      prefill: { name: user.name, email: user.email },
      theme: { color: '#0e7c8c' },
      handler: (reply) => confirmPayment(reply).then(() => resolve(true), reject),
      modal: { ondismiss: () => resolve(false) },
    })
    razorpay.open()
  })
}
