import { defineConfig } from 'vite'

export default defineConfig({
  base: '/flight-control/',
  server: {
    port: 5174,
    proxy: {
      '/api': 'http://127.0.0.1:8000',
    },
  },
})
