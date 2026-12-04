import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// Em desenvolvimento, PAINEL_API aponta para a API (ex.: http://127.0.0.1:8090). O servidor fica só no loopback.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    host: "127.0.0.1",
    ...(process.env.PAINEL_API ? { proxy: { "/api": process.env.PAINEL_API } } : {}),
  },
  build: { sourcemap: false },
});
