import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import { resolve } from 'node:path'

const apiTarget = process.env.SMARTD_API_TARGET ?? `http://127.0.0.1:${process.env.SMARTD_API_PORT ?? '8000'}`
const mcpTarget = process.env.SMARTD_MCP_TARGET ?? 'http://127.0.0.1:8081'

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      '@': resolve(__dirname, 'src'),
    },
  },
  server: {
    port: 3000,
    proxy: {
      '/api': {
        target: apiTarget,
        changeOrigin: true,
      },
      '/mcp': {
        target: mcpTarget,
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/mcp/, ''),
      },
    },
  },
  build: {
    rollupOptions: {
      input: { product: resolve(__dirname, 'index.html') },
    },
  },
})
