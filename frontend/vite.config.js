import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/auth": { target: "http://localhost:8000", changeOrigin: true },
      "/admin": { target: "http://localhost:8000", changeOrigin: true },
      "/metrics": { target: "http://localhost:8000", changeOrigin: true },
      "/businesses": { target: "http://localhost:8000", changeOrigin: true },
      "/dashboard": { target: "http://localhost:8000", changeOrigin: true },
      "/analytics": { target: "http://localhost:8000", changeOrigin: true },
      "/forecasts": { target: "http://localhost:8000", changeOrigin: true },
      "/anomalies": { target: "http://localhost:8000", changeOrigin: true },
      "/categories": { target: "http://localhost:8000", changeOrigin: true },
      "/products": { target: "http://localhost:8000", changeOrigin: true },
      "/inventory": { target: "http://localhost:8000", changeOrigin: true },
      "/sales": { target: "http://localhost:8000", changeOrigin: true },
      "/suppliers": { target: "http://localhost:8000", changeOrigin: true },
      "/purchases": { target: "http://localhost:8000", changeOrigin: true },
      "/expenses": { target: "http://localhost:8000", changeOrigin: true },
      "/invoices": { target: "http://localhost:8000", changeOrigin: true },
      "/jobs": { target: "http://localhost:8000", changeOrigin: true },
      "/audit": { target: "http://localhost:8000", changeOrigin: true },
      "/ai_insights": { target: "http://localhost:8000", changeOrigin: true },
      "/health": { target: "http://localhost:8000", changeOrigin: true },
    },
  },
});
