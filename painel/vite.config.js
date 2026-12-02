import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Em desenvolvimento, PAINEL_API aponta para a API (ex.: http://127.0.0.1:8090).
export default defineConfig({
  plugins: [react()],
  server: process.env.PAINEL_API ? { proxy: { "/api": process.env.PAINEL_API } } : {},
  build: { sourcemap: false },
});
