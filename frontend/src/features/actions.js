import {
  conversationCreated, conversationRemoved, conversationSelected, conversationTouched, conversationsLoaded,
} from '../redux/conversation.slice.js'
import { messagesCleared, messagesLoaded, messagesLoading, turnEnded, turnEvent, turnStarted } from '../redux/message.slice.js'
import { bannerShown, draftChanged } from '../redux/ui.slice.js'
import { creditsUpdated, userCleared } from '../redux/user.slice.js'
import { errorMessage } from '../utils/axios.js'
import { sendTurn } from './agent.api.js'
import { fetchMe, logout } from './auth.api.js'
import { createConversation, deleteConversation, fetchMessages, listConversations } from './chat.api.js'

const SETTLE_MS = 800
let controller = null

const showError = (title, error) => bannerShown({ title, message: errorMessage(error) })
const isBusy = ({ messages }) => messages.pending || messages.loading

export const loadConversations = () => async (dispatch) => {
  try {
    dispatch(conversationsLoaded(await listConversations()))
  } catch (error) {
    dispatch(showError('Your chats could not load', error))
  }
}

export const newChat = () => (dispatch, getState) => {
  if (isBusy(getState())) return
  dispatch(conversationSelected(null))
  dispatch(messagesCleared())
}

export const openConversation = (id) => async (dispatch, getState) => {
  if (isBusy(getState()) || getState().conversations.selectedId === id) return
  dispatch(conversationSelected(id))
  dispatch(messagesLoading())
  try {
    const messages = await fetchMessages(id)
    if (getState().conversations.selectedId === id) dispatch(messagesLoaded(messages))
  } catch (error) {
    if (getState().conversations.selectedId !== id) return
    dispatch(conversationSelected(null))
    dispatch(messagesCleared())
    dispatch(showError('This chat could not open', error))
  }
}

export const removeConversation = (id) => async (dispatch, getState) => {
  try {
    await deleteConversation(id)
  } catch (error) {
    // Already gone, perhaps deleted in another tab.
    if (error.response?.status !== 404) {
      dispatch(showError('The chat was not deleted', error))
      return
    }
  }
  if (getState().conversations.selectedId === id) dispatch(messagesCleared())
  dispatch(conversationRemoved(id))
}

export const refreshCredits = () => async (dispatch) => {
  try {
    dispatch(creditsUpdated((await fetchMe()).credits))
  } catch {
    // The next answer or reload corrects the balance.
  }
}

export const sendMessage = ({ prompt, file }) => async (dispatch, getState) => {
  const { ui, user, conversations } = getState()
  if (isBusy(getState())) return
  const current = new AbortController()
  controller = current
  const attachments = file
    ? [{ name: file.name, mime: file.type, kind: 'upload', localUrl: URL.createObjectURL(file) }]
    : []
  const turn = crypto.randomUUID()
  let id = conversations.selectedId
  dispatch(turnStarted({ userId: `user-${turn}`, assistantId: `reply-${turn}`, prompt, attachments }))
  dispatch(draftChanged(''))
  try {
    if (!id) {
      const created = await createConversation()
      if (!getState().user.user) return
      dispatch(conversationCreated(created))
      id = created._id
    }
    await sendTurn({
      conversationId: id,
      prompt,
      agent: ui.agent,
      file,
      signal: current.signal,
      onEvent: (event, data) => {
        dispatch(turnEvent({ event, data }))
        if (event === 'done') dispatch(creditsUpdated(data.credits))
      },
    })
    dispatch(conversationTouched({ id, prompt }))
    dispatch(turnEnded())
  } catch (error) {
    if (error.name === 'AbortError') {
      // Text that already arrived is saved by the server, like a finished answer.
      if (getState().messages.items.at(-1)?.content) dispatch(conversationTouched({ id, prompt }))
      dispatch(turnEnded({ stopped: true }))
      // The server settles the charge just after it notices the disconnect.
      setTimeout(() => dispatch(refreshCredits()), SETTLE_MS)
      return
    }
    if (error.status === 401) {
      dispatch(userCleared())
      return
    }
    const details = { title: error.title ?? 'Something went wrong', message: errorMessage(error) }
    const notCharged = typeof error.credits === 'number' && error.credits >= (user.user?.credits ?? Infinity)
    dispatch(creditsUpdated(error.credits))
    dispatch(turnEnded({ error: { ...details, code: error.code, notCharged } }))
    dispatch(bannerShown(details))
  }
}

export const stopTurn = () => () => controller?.abort()

export const signOut = () => async (dispatch) => {
  controller?.abort()
  try {
    await logout()
  } catch {
    // Leave the workspace either way; the session also expires by itself.
  } finally {
    dispatch(userCleared())
  }
}
