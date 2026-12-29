import { fileURLToPath } from 'node:url'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

const root = fileURLToPath(new URL('..', import.meta.url))

export default defineConfig(({ mode }) => {
  // Browser settings can live in the shared .env one folder up.
  const env = { ...loadEnv(mode, root, ''), ...process.env }
  const pick = (name, fallback = '') => JSON.stringify(env[name] || fallback)
  return {
    plugins: [react(), tailwindcss()],
    define: {
      'import.meta.env.VITE_FIREBASE_API_KEY': pick('VITE_FIREBASE_API_KEY'),
      'import.meta.env.VITE_FIREBASE_AUTH_DOMAIN': pick('VITE_FIREBASE_AUTH_DOMAIN'),
      'import.meta.env.VITE_FIREBASE_PROJECT_ID': pick('VITE_FIREBASE_PROJECT_ID', env.FIREBASE_PROJECT_ID),
      'import.meta.env.VITE_FIREBASE_APP_ID': pick('VITE_FIREBASE_APP_ID'),
    },
    server: {
      port: 5173,
      proxy: { '/api': { target: env.GATEWAY_URL || 'http://localhost:8080' } },
    },
    build: { chunkSizeWarningLimit: 900 },
  }
})
