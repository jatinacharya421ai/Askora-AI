// Builds the same app for the local demo, with sample sign-in and checkout.
import { fileURLToPath } from 'node:url'
import { defineConfig, mergeConfig } from 'vite'
import base from '../vite.config.js'

export default defineConfig((env) =>
  mergeConfig(base(env), {
    resolve: {
      alias: [{ find: /^\.\.\/\.\.\/firebase\.js$/, replacement: fileURLToPath(new URL('firebase.js', import.meta.url)) }],
    },
  }),
)
