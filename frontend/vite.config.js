import path from "path"
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

const proxy = Object.fromEntries([
  '/api/', '/aulas/', '/frequencias-aulas/', '/turmas/', '/recorrencias-aulas/',
  '/horarios-professores/', '/excecoes-disponibilidade/',
].map(prefix => [prefix, { target: 'http://127.0.0.1:8000', changeOrigin: false }]))

export default defineConfig({
  server: { proxy },
  preview: { proxy },
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      "@": path.resolve(import.meta.dirname, "./src"),
    },
  },
})