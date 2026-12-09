import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    port: 3000,
    proxy: {
      '/api': {
        target: 'https://mab-7lc3.onrender.com/api/',
        changeOrigin: true,
      },
      '/bpi': {
        target: 'https://mab-7lc3.onrender.com/bpi/',
        changeOrigin: true,
      },
      '/ws': {
        target: 'wss://mab-7lc3.onrender.com/ws/',
        ws: true,
        changeOrigin: true,
      }
    }
  }
})
