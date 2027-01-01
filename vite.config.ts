import { readFileSync, readdirSync } from 'node:fs'
import { join } from 'node:path'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [
    react(),
    {
      name: 'pdf-cmaps',
      apply: 'build',
      generateBundle() {
        // PDF.js requests a CMap by its original filename only if a font needs it.
        const directory = 'node_modules/pdfjs-dist/cmaps'
        for (const name of readdirSync(directory)) {
          if (!name.endsWith('.bcmap') && name !== 'LICENSE') continue
          this.emitFile({
            type: 'asset',
            fileName: 'cmaps/' + name,
            source: readFileSync(join(directory, name)),
          })
        }
      },
    },
  ],
  build: { rollupOptions: { output: { manualChunks: { katex: ['katex'] } } } },
  server: { port: 5173, proxy: { '/api': 'http://127.0.0.1:3000' } },
})
