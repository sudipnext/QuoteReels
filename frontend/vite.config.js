import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': {
        target: process.env.API_PROXY_TARGET || 'http://127.0.0.1:8000',
        changeOrigin: true,
        // Studio export can run several minutes (MoviePy + ffmpeg); avoid proxy socket timeouts.
        timeout: 600_000,
        proxyTimeout: 600_000,
      },
    },
  },
})
