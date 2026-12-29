import { api } from '../utils/axios.js'

export const fetchMe = () => api.get('/api/me').then((r) => r.data.user)
export const login = (idToken) => api.post('/api/auth/login', { idToken }).then((r) => r.data.user)
export const logout = () => api.post('/api/auth/logout')
