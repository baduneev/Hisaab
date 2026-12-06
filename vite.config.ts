import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
export default defineConfig({
  plugins: [react()],
  // HISAAB_API_URL points the dev server at an API on another port (default: the usual 8008).
  server: { proxy: { '/api': process.env.HISAAB_API_URL ?? 'http://127.0.0.1:8008' } },
  build: { outDir: 'dist' },
});
