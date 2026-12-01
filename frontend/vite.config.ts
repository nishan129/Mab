import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    port: 3000,
    proxy: {
      '/api': {
        target: 'https://mab-git-934372735077.asia-south2.run.app//',
        changeOrigin: true,
      },
      '/bpi': {
        target: 'https://mab-git-934372735077.asia-south2.run.app//',
        changeOrigin: true,
      },
      '/ws': {
        target: 'wss://mab-git-934372735077.asia-south2.run.app/',
        ws: true,
        changeOrigin: true,
      }
    }
  }
})
