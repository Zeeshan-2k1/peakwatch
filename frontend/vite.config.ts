// Vite dev server on 5400 (5173 clashes with another local project).
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: { port: 5400, strictPort: true },
});
