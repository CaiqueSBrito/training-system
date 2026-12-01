/**
 * T-030 (G3): conferência de tipos gerados do OpenAPI (WEB-TIP-001; ADR-0013, ADR-0014).
 *
 * Cenários cobertos:
 * - apps/web/openapi.json corresponde exatamente ao OpenAPI atual de training_api.
 * - apps/web/src/api/schema.d.ts corresponde exatamente à saída do openapi-typescript.
 * - Dado um campo removido de ChatResponse no OpenAPI, regenerar os tipos e rodar tsc
 *   aponta o uso do campo como erro de compilação.
 * - O cliente HTTP (src/api/client.ts) é construído sobre openapi-fetch e os tipos gerados.
 */

import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

const here = path.dirname(fileURLToPath(import.meta.url));
const webDir = path.resolve(here, "..");
const repoRoot = path.resolve(webDir, "..", "..");

function dumpCurrentApiOpenApi(): string {
  const pythonCode = [
    "import json",
    "from training_api.app import create_app",
    "from training_api.config import ApiSettings",
    "settings = ApiSettings(",
    "    database_url='postgresql+psycopg://openapi@127.0.0.1:1/sem_banco',",
    "    attempt_key_secret='segredo-so-para-gerar-openapi',",
    ")",
    "app = create_app(settings)",
    "try:",
    "    print(json.dumps(app.openapi(), indent=2, sort_keys=True, ensure_ascii=False))",
    "finally:",
    "    app.state.lineage_engine.dispose()",
  ].join("\n");

  const out = execFileSync("uv", ["run", "--package", "training-api", "python", "-c", pythonCode], {
    cwd: repoRoot,
    encoding: "utf-8",
  });
  return out.endsWith("\n") ? out : `${out}\n`;
}

describe("WEB-TIP-001 — Tipos gerados do OpenAPI", () => {
  it("openapi.json versionado coincide com o OpenAPI atual da apps/api", () => {
    const versionado = readFileSync(path.join(webDir, "openapi.json"), "utf-8");
    const atual = dumpCurrentApiOpenApi();
    expect(JSON.parse(versionado)).toEqual(JSON.parse(atual));
  });

  it("src/api/schema.d.ts coincide com o gerado pelo openapi-typescript a partir de openapi.json", () => {
    const tmpDir = mkdtempSync(path.join(os.tmpdir(), "training-web-openapi-"));
    try {
      const geradoPath = path.join(tmpDir, "schema.d.ts");
      const bin = path.join(webDir, "node_modules", ".bin", "openapi-typescript");
      execFileSync(bin, [path.join(webDir, "openapi.json"), "-o", geradoPath], {
        cwd: webDir,
        encoding: "utf-8",
      });

      const versionado = readFileSync(path.join(webDir, "src", "api", "schema.d.ts"), "utf-8");
      const gerado = readFileSync(geradoPath, "utf-8");
      expect(versionado).toBe(gerado);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it("falha a compilação TypeScript quando um campo de ChatResponse é removido do OpenAPI", () => {
    const tmpDir = mkdtempSync(path.join(os.tmpdir(), "training-web-drift-"));
    try {
      const spec = JSON.parse(readFileSync(path.join(webDir, "openapi.json"), "utf-8"));
      const schemas = spec.components?.schemas ?? {};
      const chatResponseKey = Object.keys(schemas).find(
        (key) => key === "ChatResponse" || key.startsWith("ChatResponse-"),
      );
      expect(chatResponseKey).toBeTruthy();

      const chatSchema = schemas[chatResponseKey!];
      expect(chatSchema.properties).toHaveProperty("status");
      delete chatSchema.properties.status;
      if (Array.isArray(chatSchema.required)) {
        chatSchema.required = chatSchema.required.filter((field: string) => field !== "status");
      }

      const modifiedOpenApi = path.join(tmpDir, "openapi-drift.json");
      const modifiedTypes = path.join(tmpDir, "schema-drift.d.ts");
      const consumerFile = path.join(tmpDir, "consumer.ts");
      writeFileSync(modifiedOpenApi, JSON.stringify(spec, null, 2), "utf-8");

      const openapiBin = path.join(webDir, "node_modules", ".bin", "openapi-typescript");
      execFileSync(openapiBin, [modifiedOpenApi, "-o", modifiedTypes], {
        cwd: webDir,
        encoding: "utf-8",
      });

      writeFileSync(
        consumerFile,
        [
          `import type { components } from "./schema-drift";`,
          `type ChatResp = components["schemas"][${JSON.stringify(chatResponseKey)}];`,
          `export function lerStatus(resp: ChatResp): string {`,
          `  return resp.status;`,
          `}`,
        ].join("\n"),
        "utf-8",
      );

      const tscBin = path.join(webDir, "node_modules", ".bin", "tsc");
      let falhou = false;
      let saida = "";
      try {
        execFileSync(tscBin, ["--noEmit", "--strict", consumerFile], {
          cwd: webDir,
          encoding: "utf-8",
          stdio: "pipe",
        });
      } catch (err) {
        falhou = true;
        const e = err as { stdout?: string; stderr?: string };
        saida = `${e.stdout ?? ""}\n${e.stderr ?? ""}`;
      }
      expect(falhou).toBe(true);
      expect(saida).toContain("status");
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it("exporta cliente HTTP tipado em src/api/client.ts", async () => {
    const mod = await import("../src/api/client");
    expect(typeof mod.createApiClient).toBe("function");
    expect(mod.apiClient).toBeDefined();
  });
});
