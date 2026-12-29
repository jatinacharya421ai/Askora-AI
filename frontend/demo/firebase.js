// Demo only: signs in a sample account and stands in for the Razorpay window.
const SECRET = 'demo-secret'
document.title = 'Askora AI demo'

async function sign(message) {
  const encoder = new TextEncoder()
  const key = await crypto.subtle.importKey('raw', encoder.encode(SECRET), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign'])
  const bytes = new Uint8Array(await crypto.subtle.sign('HMAC', key, encoder.encode(message)))
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('')
}

window.Razorpay = class {
  constructor(options) {
    this.options = options
  }

  async open() {
    const { order_id: order, handler } = this.options
    const payment = `pay_${order}`
    handler({
      razorpay_order_id: order,
      razorpay_payment_id: payment,
      razorpay_signature: await sign(`${order}|${payment}`),
    })
  }
}

export const preloadGoogle = async () => {}
export const getGoogleIdToken = async () => 'demo:Visitor'
