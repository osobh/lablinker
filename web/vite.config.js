import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// In development, /api goes to the FastAPI server. In production the API serves the built app.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { '/api': { target: process.env.LAB_API_URL || 'http://localhost:8000', changeOrigin: true } },
  },
})
