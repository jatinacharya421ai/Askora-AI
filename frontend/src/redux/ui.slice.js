import { createSlice } from '@reduxjs/toolkit'
import { conversationSelected } from './conversation.slice.js'
import { turnEvent } from './message.slice.js'
import { userCleared } from './user.slice.js'

const initialState = {
  draft: '',
  agent: 'auto',
  menuOpen: false,
  railCollapsed: false,
  artifactOpen: false,
  billingOpen: false,
  banner: null,
}

const slice = createSlice({
  name: 'ui',
  initialState,
  reducers: {
    draftChanged(state, { payload }) {
      state.draft = payload
    },
    agentChanged(state, { payload }) {
      state.agent = payload
    },
    suggestionChosen(state, { payload }) {
      state.agent = payload.agent
      state.draft = payload.text
    },
    menuToggled(state, { payload }) {
      state.menuOpen = payload
    },
    railToggled(state) {
      state.railCollapsed = !state.railCollapsed
    },
    artifactToggled(state, { payload }) {
      state.artifactOpen = payload
    },
    billingToggled(state, { payload }) {
      state.billingOpen = payload
    },
    bannerShown(state, { payload }) {
      state.banner = payload
    },
    bannerHidden(state) {
      state.banner = null
    },
  },
  extraReducers: (builder) =>
    builder
      .addCase(userCleared, () => initialState)
      .addCase(conversationSelected, (state) => {
        state.menuOpen = false
        state.artifactOpen = false
      })
      .addCase(turnEvent, (state, { payload }) => {
        if (payload.event === 'artifact') state.artifactOpen = true
      }),
})
export const {
  draftChanged, agentChanged, suggestionChosen, menuToggled, railToggled, artifactToggled, billingToggled,
  bannerShown, bannerHidden,
} = slice.actions
export default slice.reducer
