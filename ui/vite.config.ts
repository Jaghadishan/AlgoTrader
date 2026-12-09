/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Production build goes to app/static (committed, plan D2) so running the app needs no Node.
export default defineConfig({
  plugins: [react()],
  build: { outDir: "../app/static", emptyOutDir: true },
  server: { proxy: { "/api": "http://127.0.0.1:8000" } },
  test: {
    environment: "jsdom",
    // Plain forks/threads fail with "failed to find the current suite" on this Windows setup;
    // the VM pool runs the same tests reliably.
    pool: "vmThreads",
    globals: true,
    setupFiles: ["./src/setupTests.ts"],
    
  },
});
