import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import { resolve } from 'path'

const apiPort = process.env.SMARTD_API_PORT ?? '8000'
const buildTarget = process.env.VITE_BUILD_TARGET ?? 'product'

const htmlInputs = {
  product: { product: resolve(__dirname, 'index.html') },
  bench: { bench: resolve(__dirname, 'bench.html') },
  all: {
    product: resolve(__dirname, 'index.html'),
    bench: resolve(__dirname, 'bench.html'),
  },
}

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
        target: `http://127.0.0.1:${apiPort}`,
        changeOrigin: true,
      },
    },
  },
  build: {
    rollupOptions: {
      input: htmlInputs[buildTarget] ?? htmlInputs.product,
    },
  },
})
