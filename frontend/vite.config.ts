import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [
    tailwindcss(),
    react(),
  ],
  build: {
    rolldownOptions: {
      output: {
        codeSplitting: {
          groups: [
            {
              name: 'react-vendor',
              test: /node_modules[\\/](react|react-dom|@tanstack[\\/]react-query)[\\/]/,
            },
            {
              name: 'ui-vendor',
              test: /node_modules[\\/](lucide-react|react-diff-viewer-continued|prismjs|axios)[\\/]/,
            },
          ],
        },
      },
    },
  },
})
