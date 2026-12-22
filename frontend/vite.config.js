import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// strictPort: CORS của backend chỉ cho đúng http://localhost:5173, nên không tự nhảy sang cổng khác.
export default defineConfig({
  plugins: [react()],
  server: { port: 5173, strictPort: true },
})
