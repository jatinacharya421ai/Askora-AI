import { api } from '../utils/axios.js'

const base = '/api/chat/conversations'
export const listConversations = () => api.get(base).then((r) => r.data)
export const createConversation = () => api.post(base).then((r) => r.data)
export const deleteConversation = (id) => api.delete(`${base}/${id}`)
export const fetchMessages = (id) => api.get(`${base}/${id}/messages`).then((r) => r.data)
