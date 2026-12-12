import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5180,
    strictPort: true,
    // Same-origin in dev too: the refresh cookie (Path=/api/v1/auth, SameSite=Strict) just works.
    proxy: { '/api': 'http://localhost:8000', '/healthz': 'http://localhost:8000', '/readyz': 'http://localhost:8000' },
  },
  preview: { port: 5180, strictPort: true },
});
