import axios from 'axios'

export const api = axios.create({ headers: { 'X-Requested-With': 'XMLHttpRequest' } })

/** An expired session anywhere returns the person to the sign-in screen. */
export function onUnauthorized(handler) {
  api.interceptors.response.use(undefined, (error) => {
    if (error.response?.status === 401) handler()
    return Promise.reject(error)
  })
}

export const errorMessage = (error, fallback = 'Something went wrong. Please try again.') =>
  error.response?.data?.message ?? (error.response || error.isAxiosError ? fallback : (error.message ?? fallback))
