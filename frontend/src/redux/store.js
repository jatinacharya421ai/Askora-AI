import { configureStore } from '@reduxjs/toolkit'
import { onUnauthorized } from '../utils/axios.js'
import conversations from './conversation.slice.js'
import messages from './message.slice.js'
import ui from './ui.slice.js'
import user, { userCleared } from './user.slice.js'

export const store = configureStore({ reducer: { user, conversations, messages, ui } })

onUnauthorized(() => store.dispatch(userCleared()))
