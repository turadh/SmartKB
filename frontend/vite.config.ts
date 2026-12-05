import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Dev-only proxy. The browser calls same-origin /api/... so it does not need CORS.
// rewrite strips the /api prefix: /api/auth/login becomes /auth/login on FastAPI.
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, ''),
      },
    },
  },
})
