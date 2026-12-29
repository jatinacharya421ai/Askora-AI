import { createSlice } from '@reduxjs/toolkit'
import { userCleared } from './user.slice.js'

const initialState = { items: [], loading: false, pending: false }
const empty = { artifacts: [], attachments: [], images: [], sources: [] }

const slice = createSlice({
  name: 'messages',
  initialState,
  reducers: {
    messagesCleared: () => initialState,
    messagesLoading(state) {
      state.items = []
      state.loading = true
    },
    messagesLoaded(state, { payload }) {
      state.items = payload
      state.loading = false
    },
    turnStarted(state, { payload: { userId, assistantId, prompt, attachments } }) {
      state.pending = true
      state.items.push(
        { ...empty, _id: userId, role: 'user', content: prompt, attachments },
        { ...empty, _id: assistantId, role: 'assistant', content: '', pending: true },
      )
    },
    turnEvent(state, { payload: { event, data } }) {
      const message = state.items.at(-1)
      if (!message?.pending) return
      if (event === 'status') message.status = data.message
      else if (event === 'meta') {
        message.agent = data.agent
        message.cost = data.cost
      } else if (event === 'token') {
        message.status = undefined
        message.content += data.text
      } else if (event === 'sources') {
        message.sources = data.sources
        message.images = data.images
      } else if (event === 'artifact') message.artifacts.push(data.artifact)
      else if (event === 'attachment') message.attachments.push(data.attachment)
      else if (event === 'done') {
        message._id = data.messageId
        message.agent = data.agent
      }
    },
    /** Every way a turn can end: finished, stopped by the user, or failed. */
    turnEnded(state, { payload: { stopped = false, error } = {} }) {
      state.pending = false
      const message = state.items.at(-1)
      if (!message?.pending) return
      Object.assign(message, { pending: false, status: undefined, stopped, error })
    },
  },
  extraReducers: (builder) => builder.addCase(userCleared, () => initialState),
})
export const { messagesCleared, messagesLoading, messagesLoaded, turnStarted, turnEvent, turnEnded } = slice.actions
export default slice.reducer

/** The first project in the latest message that has one. */
export const selectArtifact = (state) =>
  state.messages.items.findLast((message) => message.artifacts?.length)?.artifacts[0] ?? null
