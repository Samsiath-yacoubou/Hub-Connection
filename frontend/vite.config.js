import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Le relais renvoie les appels vers le hub FastAPI : pas besoin de CORS.
const HUB = process.env.HUB_URL || "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/admin": { target: HUB, ws: true },
      "/v1": { target: HUB, ws: true },
      "/sante": HUB,
      "/donnees": HUB,
      "/ambassadrices": HUB,
      "/oauth": HUB,
    },
  },
});
