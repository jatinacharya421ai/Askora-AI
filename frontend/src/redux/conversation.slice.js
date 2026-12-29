import { createSlice } from '@reduxjs/toolkit'
import { predictTitle } from '../utils/format.js'
import { userCleared } from './user.slice.js'

const initialState = { items: [], selectedId: null }

const slice = createSlice({
  name: 'conversations',
  initialState,
  reducers: {
    conversationsLoaded(state, { payload }) {
      state.items = payload
    },
    conversationCreated(state, { payload }) {
      state.items.unshift(payload)
      state.selectedId = payload._id
    },
    conversationSelected(state, { payload }) {
      state.selectedId = payload
    },
    conversationRemoved(state, { payload }) {
      state.items = state.items.filter((item) => item._id !== payload)
      if (state.selectedId === payload) state.selectedId = null
    },
    /** Move a thread to the top and guess its automatic title until the next reload. */
    conversationTouched(state, { payload: { id, prompt } }) {
      const index = state.items.findIndex((item) => item._id === id)
      if (index === -1) return
      const [item] = state.items.splice(index, 1)
      item.title = predictTitle(item.title, prompt)
      state.items.unshift(item)
    },
  },
  extraReducers: (builder) => builder.addCase(userCleared, () => initialState),
})
export const {
  conversationsLoaded, conversationCreated, conversationSelected, conversationRemoved, conversationTouched,
} = slice.actions
export default slice.reducer
