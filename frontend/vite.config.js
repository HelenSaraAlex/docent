import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";

// Mock vs live is selected by the Vite MODE, not by a `VITE_MOCK=1 npm run dev`
// prefix — that prefix isn't portable to PowerShell, and the flag has to work on
// every machine on the team:
//
//   npm run dev        -> mode "mock"  -> VITE_MOCK=1  fixtures only, no backend
//   npm run dev:live   -> mode "live"  -> VITE_MOCK=0  real API on :8000
//   npm run build      -> mode "live"
//
// An explicit .env / .env.local still wins, so you can point at another backend
// with VITE_API_BASE=... without touching this file.
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "VITE_");
  const mock = env.VITE_MOCK ?? (mode === "mock" ? "1" : "0");
  const apiBase = env.VITE_API_BASE ?? "http://localhost:8000/api";

  return {
    plugins: [react()],
    define: {
      "import.meta.env.VITE_MOCK": JSON.stringify(mock),
      "import.meta.env.VITE_API_BASE": JSON.stringify(apiBase),
    },
    server: { port: 5173, strictPort: false },
  };
});
