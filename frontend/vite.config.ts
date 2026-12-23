import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  base: "/model-compass/",
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    proxy: {
      "/model-compass/api": "http://127.0.0.1:8000",
      "/model-compass/healthz": "http://127.0.0.1:8000",
      "/model-compass/openapi.json": "http://127.0.0.1:8000",
      "/model-compass/docs": "http://127.0.0.1:8000",
    },
  },
  build: {
    sourcemap: true,
  },
});
