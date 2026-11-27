import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import tailwindcss from '@tailwindcss/vite'
import { fileURLToPath } from 'node:url'

export default defineConfig({
  plugins: [vue(), tailwindcss()],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  server: {
    port: 5174,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
      // Root-mounted backend routers (no /api prefix) — see
      // docs/v6.1/AUDIT_CONTRACTS.md §0 transport rules.
      '/direct-work': { target: 'http://127.0.0.1:8000', changeOrigin: true },
      '/mobile': { target: 'http://127.0.0.1:8000', changeOrigin: true },
    },
  },
})
