import { execFileSync } from "node:child_process";
import { writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const webDir = path.resolve(here, "..");
const repoRoot = path.resolve(webDir, "..", "..");
const outputPath = path.join(webDir, "openapi.json");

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

writeFileSync(outputPath, stdout.endsWith("\n") ? stdout : `${stdout}\n`, "utf-8");
console.log(`OpenAPI exportado para ${outputPath}`);
