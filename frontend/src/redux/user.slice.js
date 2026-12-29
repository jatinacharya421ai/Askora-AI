import { createSlice } from '@reduxjs/toolkit'

const slice = createSlice({
  name: 'user',
  initialState: { user: null, checked: false },
  reducers: {
    userLoaded(state, { payload }) {
      state.user = payload
      state.checked = true
    },
    userCleared(state) {
      state.user = null
      state.checked = true
    },
    creditsUpdated(state, { payload }) {
      if (state.user && typeof payload === 'number') state.user.credits = payload
    },
  },
})
export const { userLoaded, userCleared, creditsUpdated } = slice.actions
export default slice.reducer
