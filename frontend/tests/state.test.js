import assert from 'node:assert/strict'
import { test } from 'node:test'
import { configureStore } from '@reduxjs/toolkit'
import { confirmPayment } from '../src/features/billing.api.js'
import conversations, { conversationCreated, conversationTouched } from '../src/redux/conversation.slice.js'
import messages, { selectArtifact, turnEnded, turnEvent, turnStarted } from '../src/redux/message.slice.js'
import ui from '../src/redux/ui.slice.js'
import user, { creditsUpdated, userCleared, userLoaded } from '../src/redux/user.slice.js'

const makeStore = () => configureStore({ reducer: { user, conversations, messages, ui } })
const begin = (store) =>
  store.dispatch(turnStarted({ userId: 'u', assistantId: 'a', prompt: 'hi', attachments: [] }))
const send = (store, event, data) => store.dispatch(turnEvent({ event, data }))

test('a turn builds the reply from events', () => {
  const store = makeStore()
  begin(store)
  send(store, 'status', { message: 'Reading…' })
  send(store, 'meta', { agent: 'coding', cost: 5 })
  assert.equal(store.getState().messages.items[1].status, 'Reading…')
  send(store, 'artifact', { artifact: { id: 'x', files: [] } })
  send(store, 'token', { text: 'a' })
  send(store, 'token', { text: 'b' })
  send(store, 'done', { messageId: 'saved', agent: 'coding', credits: 45 })
  store.dispatch(turnEnded())
  const state = store.getState()
  const reply = state.messages.items[1]
  assert.deepEqual([reply._id, reply.content, reply.status, reply.pending], ['saved', 'ab', undefined, false])
  assert.equal(state.messages.pending, false)
  assert.equal(state.ui.artifactOpen, true)
  assert.equal(selectArtifact(state).id, 'x')
})

test('late events after stop or sign-out are ignored', () => {
  const store = makeStore()
  begin(store)
  store.dispatch(turnEnded({ stopped: true }))
  send(store, 'token', { text: 'late' })
  assert.equal(store.getState().messages.items[1].content, '')
  assert.equal(store.getState().messages.items[1].stopped, true)
  begin(store)
  store.dispatch(userCleared())
  send(store, 'token', { text: 'late' })
  store.dispatch(turnEnded())
  assert.deepEqual(store.getState().messages, { items: [], loading: false, pending: false })
})

test('threads move to the top and unknown balances are ignored', () => {
  const store = makeStore()
  store.dispatch(conversationCreated({ _id: '1', title: 'New Chat' }))
  store.dispatch(conversationCreated({ _id: '2', title: 'Kept' }))
  store.dispatch(conversationTouched({ id: '1', prompt: '  hello \n there ' }))
  assert.deepEqual(store.getState().conversations.items.map((c) => c.title), ['hello there', 'Kept'])
  store.dispatch(userLoaded({ credits: 9 }))
  store.dispatch(creditsUpdated(null))
  assert.equal(store.getState().user.user.credits, 9)
  store.dispatch(creditsUpdated(0))
  assert.equal(store.getState().user.user.credits, 0)
})

test('a payment is confirmed again while pending, but never reported as failed', async () => {
  const reply = { razorpay_payment_id: 'pay_9' }
  const failing = (statuses) => {
    const calls = []
    const verify = async () => {
      const status = statuses[calls.length]
      calls.push(status)
      if (status) throw Object.assign(new Error('x'), { response: { status } })
    }
    return { calls, options: { verify, waits: [0, 0, 0] } }
  }
  const slow = failing([409, 500])
  await confirmPayment(reply, slow.options)
  assert.equal(slow.calls.length, 3)
  const never = failing([409, 409, 409, 409, 409])
  await assert.rejects(confirmPayment(reply, never.options), /Do not pay again.*pay_9/)
  assert.equal(never.calls.length, 4)
  const refused = failing([400])
  await assert.rejects(confirmPayment(reply, refused.options), /pay_9/)
  assert.equal(refused.calls.length, 1)
})
