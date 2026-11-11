import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    host: '0.0.0.0',
    proxy: {
      '/api/v1': process.env.API_PROXY_TARGET ?? 'http://localhost:8005',
      '/docs': process.env.API_PROXY_TARGET ?? 'http://localhost:8005',
      '/openapi.json': process.env.API_PROXY_TARGET ?? 'http://localhost:8005',
    },
  },
})