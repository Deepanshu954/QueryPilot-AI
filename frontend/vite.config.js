import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// The page asks for /api at its own address, and Vite passes it on. The Host header stays as it is,
// so the server can still tell visitors on this computer from others.
const proxy = { '/api': { target: process.env.BACKEND_URL || 'http://127.0.0.1:8000', changeOrigin: false } }

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: { proxy },
  preview: { proxy },
  test: {
    environment: 'jsdom',
    include: ['src/**/*.test.{ts,tsx}'],
    setupFiles: ['src/test/setup.ts'],
  },
})
