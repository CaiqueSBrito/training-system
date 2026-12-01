/**
 * T-030 (G3): renderização somente como texto e proibição no lint (WEB-TXT-001; ADR-0018).
 *
 * Cenários cobertos:
 * - ESLint proíbe dangerouslySetInnerHTML e innerHTML no código da apps/web.
 * - Mensagem vinda da API contendo `<img src=x onerror=alert(1)>` é exibida literalmente
 *   como texto e nenhum elemento HTML injetado é criado no DOM.
 */

import { execFileSync } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

const here = path.dirname(fileURLToPath(import.meta.url));
const webDir = path.resolve(here, "..");

afterEach(() => {
  vi.restoreAllMocks();
});

describe("WEB-TXT-001 — Conteúdo gerado só como texto", () => {
  it("ESLint proíbe dangerouslySetInnerHTML no código JSX", () => {
    const eslintBin = path.join(webDir, "node_modules", ".bin", "eslint");
    const codigoProibido = [
      "export function Inseguro({ html }: { html: string }) {",
      "  return <div dangerouslySetInnerHTML={{ __html: html }} />;",
      "}",
    ].join("\n");

    let falhou = false;
    let saida = "";
    try {
      execFileSync(eslintBin, ["--stdin", "--stdin-filename", "src/components/inseguro.tsx"], {
        cwd: webDir,
        input: codigoProibido,
        encoding: "utf-8",
        stdio: ["pipe", "pipe", "pipe"],
      });
    } catch (err) {
      falhou = true;
      const e = err as { stdout?: string; stderr?: string };
      saida = `${e.stdout ?? ""}\n${e.stderr ?? ""}`;
    }

    expect(falhou).toBe(true);
    expect(saida).toMatch(/dangerouslySetInnerHTML|react\/no-danger/);
  });

  it("renderiza mensagem com HTML/XSS vinda da API literalmente como texto, sem criar elementos", async () => {
    const payloadXss = "<img src=x onerror=alert(1)>";
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          detail: {
            code: "REGISTER_INVALID_PASSWORD",
            reason: `Senha inválida: ${payloadXss}`,
          },
        }),
        { status: 400, headers: { "content-type": "application/json" } },
      ),
    );

    const { RegisterForm } = await import("../src/components/auth/RegisterForm");
    const user = userEvent.setup();
    const { container } = render(<RegisterForm />);

    await user.type(screen.getByLabelText(/e-mail/i), "alice@example.com");
    await user.type(screen.getByLabelText(/^senha$/i), "senha-segura-12345");
    await user.type(screen.getByLabelText(/confirmar senha/i), "senha-segura-12345");
    await user.click(screen.getByRole("button", { name: /criar conta/i }));

    const alerta = await screen.findByRole("alert");
    expect(alerta.textContent).toContain(payloadXss);
    expect(container.querySelector("img")).toBeNull();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});
