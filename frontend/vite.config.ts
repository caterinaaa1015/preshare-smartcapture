import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
export default defineConfig({
  plugins: [react()],
  build: {
    rollupOptions: { output: { manualChunks(id: string) {
      if (/node_modules\/(react|react-dom|scheduler)\//.test(id)) return 'react'
      if (id.includes('/node_modules/recharts/')) return 'charts'
    } } },
  },
  server: {
    host: "127.0.0.1",
    strictPort: true,
    proxy: {
      "/api": "http://127.0.0.1:8000",
      "/ws": { target: "ws://127.0.0.1:8000", ws: true },
    },
  },
});
