/// <reference types="vitest" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import path from "node:path";

const backend = process.env.TUMI_BACKEND ?? "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  resolve: {
    // The design system lives one folder up (tokens.css, components/bundle.css).
    alias: { "@design": path.resolve(__dirname, "..") },
  },
  server: {
    port: 5173,
    fs: { allow: [path.resolve(__dirname, "..")] },
    proxy: {
      "/api": { target: backend, changeOrigin: false, ws: true },
      "/twilio": { target: backend, changeOrigin: false, ws: true },
    },
  },
  build: { outDir: "dist", sourcemap: false },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test-setup.ts"],
    css: false,
    include: ["src/**/*.test.tsx", "src/**/*.test.ts"],
  },
});
