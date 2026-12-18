import path from "node:path";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const rootDir = path.dirname(fileURLToPath(import.meta.url));

// https://vitejs.dev/config/
export default defineConfig(async () => ({
  plugins: [react()],

  // Mirrors the "@/*" -> "src/*" mapping in tsconfig.json. tsconfig's
  // `paths` only affects type-checking — Vite needs its own alias to
  // actually resolve these imports at dev/build time.
  resolve: {
    alias: {
      "@": path.resolve(rootDir, "./src"),
    },
  },

  server: {
    host: "0.0.0.0",
    port: 3000,
    allowedHosts: true,
    watch: {
      // Don't reload the frontend when the Rust shell or Python backend/data changes.
      ignored: ["**/src-tauri/**", "**/backend/**", "**/data/**"],
    },
  },

  build: {
    // Tauri needs a known, stable output target.
    target: process.env.TAURI_ENV_PLATFORM === "windows" ? "chrome105" : "safari13",
    minify: !process.env.TAURI_ENV_DEBUG ? "esbuild" : false,
    sourcemap: !!process.env.TAURI_ENV_DEBUG,
  },
}));
