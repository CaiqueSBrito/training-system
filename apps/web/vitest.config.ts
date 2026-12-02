import path from "node:path";
import { fileURLToPath } from "node:url";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

const rootDir = path.dirname(fileURLToPath(import.meta.url));

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      "@": path.resolve(rootDir, "src"),
    },
  },
  test: {
    environment: "jsdom",
    // Testes que executam subprocessos (eslint, tsc, openapi-typescript, uv) levam ~2-3s
    // em máquina ociosa e podem ultrapassar o padrão de 5s sob carga concorrente.
    testTimeout: 15_000,
    env: {
      API_CSRF_SECRET: process.env.API_CSRF_SECRET || "segredo-so-para-gerar-openapi-com-32-bytes-minimo",
    },
    setupFiles: ["./tests/setup.ts"],
    include: ["tests/**/*.test.{ts,tsx}"],
    exclude: ["e2e/**", "node_modules/**", ".next/**"],
  },
});
