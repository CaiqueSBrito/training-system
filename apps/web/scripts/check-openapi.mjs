import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const webDir = path.resolve(here, "..");
const repoRoot = path.resolve(webDir, "..", "..");

function parseArgs(argv) {
  let openapiPath = path.join(webDir, "openapi.json");
  let schemaPath = path.join(webDir, "src", "api", "schema.d.ts");
  for (let i = 0; i < argv.length; i++) {
    if (argv[i] === "--openapi" && argv[i + 1]) {
      openapiPath = path.resolve(argv[++i]);
    } else if (argv[i] === "--schema" && argv[i + 1]) {
      schemaPath = path.resolve(argv[++i]);
    }
  }
  return { openapiPath, schemaPath };
}

function dumpCurrentApiOpenApi() {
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

  const stdout = execFileSync("uv", ["run", "--package", "training-api", "python", "-c", pythonCode], {
    cwd: repoRoot,
    encoding: "utf-8",
    env: {
      ...process.env,
      API_CSRF_SECRET: process.env.API_CSRF_SECRET || "segredo-so-para-gerar-openapi-com-32-bytes-minimo",
    },
  });
  return stdout.endsWith("\n") ? stdout : `${stdout}\n`;
}

const { openapiPath, schemaPath } = parseArgs(process.argv.slice(2));

const currentJson = dumpCurrentApiOpenApi();
const versionedJson = readFileSync(openapiPath, "utf-8");

const canonicalCurrent = JSON.stringify(JSON.parse(currentJson));
const canonicalVersioned = JSON.stringify(JSON.parse(versionedJson));

if (canonicalVersioned !== canonicalCurrent) {
  console.error(
    `Erro (WEB-TIP-001): ${openapiPath} diverge do OpenAPI atual da apps/api. Rode "npm run openapi:generate" e revise os tipos.`,
  );
  process.exit(1);
}

const tmpDir = mkdtempSync(path.join(os.tmpdir(), "training-web-check-schema-"));
try {
  const generatedSchemaPath = path.join(tmpDir, "schema.d.ts");
  const openapiBin = path.join(webDir, "node_modules", ".bin", "openapi-typescript");
  execFileSync(openapiBin, [openapiPath, "-o", generatedSchemaPath], {
    cwd: webDir,
    encoding: "utf-8",
    stdio: "pipe",
  });

  const versionedSchema = readFileSync(schemaPath, "utf-8");
  const generatedSchema = readFileSync(generatedSchemaPath, "utf-8");
  if (versionedSchema !== generatedSchema) {
    console.error(
      `Erro (WEB-TIP-001): ${schemaPath} diverge da saída do openapi-typescript. Rode "npm run openapi:generate".`,
    );
    process.exit(1);
  }
} finally {
  rmSync(tmpDir, { recursive: true, force: true });
}

console.log("OpenAPI e src/api/schema.d.ts conferidos com a apps/api.");
