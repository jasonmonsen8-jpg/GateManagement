import { defineConfig } from 'vite'

export default defineConfig({
  base: '/grounds-crew/',
  server: {
    port: 5175,
    proxy: {
      '/api': 'http://127.0.0.1:8000',
    },
  },
})
