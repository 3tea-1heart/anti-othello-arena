import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// `VITE_BASE` lets the GitHub Pages workflow mount the site under
// /anti-othello-arena/ while local dev stays at the root.
export default defineConfig({
  base: process.env.VITE_BASE || '/',
  plugins: [react()],
  build: {
    outDir: 'dist',
    assetsDir: 'assets',
    sourcemap: false,
  },
  test: {
    environment: 'node',
    include: ['src/**/*.test.ts'],
  },
})
