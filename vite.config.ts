import { fileURLToPath } from 'node:url'
import { defineConfig, normalizePath } from 'vite'
import react from '@vitejs/plugin-react'

const apiProxy = {
  '/api': { target: 'http://127.0.0.1:8000', changeOrigin: true },
}

const privateDirectories = ['backend', '.synora-audit', '.codex', '.agents', '.aws', '.ssh', 'models']
  .map((directory) => `${normalizePath(fileURLToPath(new URL(directory, import.meta.url)))}/**`)

export default defineConfig({
  plugins: [react()],
  optimizeDeps: { entries: ['index.html'] },
  server: {
    port: 5173,
    strictPort: true,
    proxy: apiProxy,
    watch: { ignored: [...privateDirectories, '**/.venv/**'] },
    fs: {
      // Retain Vite's secret-file defaults when extending its deny list.
      deny: [
        '.env', '.env.*', '*.{crt,pem,key,p12,pfx,cer,der}',
        '.npmrc', '.yarnrc.yml', '**/.git/**',
        ...privateDirectories,
      ],
    },
  },
  preview: {
    strictPort: true,
    proxy: apiProxy,
  },
})
