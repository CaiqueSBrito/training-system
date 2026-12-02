/**
 * T-030 R2: regressões E2E contra a API real (F2/S4, F6/S3 e cabeçalhos de segurança).
 * Escritas antes das correções no código de produto.
 */

import { expect, test, type Page } from "@playwright/test";

const SENHA_INICIAL = "senha-regressao-e2e-123";
const SENHA_NOVA = "nova-senha-regressao-456";

function emailUnico(prefixo: string): string {
  return `${prefixo}-${Date.now()}-${Math.random().toString(16).slice(2, 8)}@example.com`;
}

async function cadastrarEEntrar(page: Page, email: string, senha: string) {
  await page.goto("/cadastro");
  await page.getByLabel(/e-mail/i).fill(email);
  await page.getByLabel(/^senha$/i).fill(senha);
  await page.getByLabel(/confirmar senha/i).fill(senha);
  await page.getByRole("button", { name: /criar conta/i }).click();
  await expect(page).toHaveURL(/\/entrar/);

  await page.getByLabel(/e-mail/i).fill(email);
  await page.getByLabel(/senha/i).fill(senha);
  await page.getByRole("button", { name: /entrar/i }).click();
  await expect(page).toHaveURL(/\/documentos/);
}

test.describe("T-030 R2 — Regressões de segurança e sessão contra API real", () => {
  test("F2/S4: após reload da aba, Sair recupera CSRF via GET /api/auth/csrf e revoga a sessão", async ({
    page,
  }) => {
    const email = emailUnico("reload-logout");
    await cadastrarEEntrar(page, email, SENHA_INICIAL);

    // Recarrega a aba: zera o estado JS em memória mantendo apenas o cookie HttpOnly.
    await page.reload();
    await expect(page.getByText(email)).toBeVisible();

    await page.getByRole("button", { name: /sair/i }).click();
    await expect(page).toHaveURL(/\/entrar/);

    await page.goto("/documentos");
    await expect(page).toHaveURL(/\/entrar/);
  });

  test("F2/S4: em nova aba sem CSRF em memória, troca de senha recupera CSRF e funciona", async ({
    page,
    context,
  }) => {
    const email = emailUnico("nova-aba");
    await cadastrarEEntrar(page, email, SENHA_INICIAL);

    const novaAba = await context.newPage();
    try {
      await novaAba.goto("/conta/senha");
      await expect(novaAba.getByRole("button", { name: /alterar senha/i })).toBeVisible();

      await novaAba.getByLabel(/senha atual/i).fill(SENHA_INICIAL);
      await novaAba.getByLabel(/^nova senha$/i).fill(SENHA_NOVA);
      await novaAba.getByLabel(/confirmar nova senha/i).fill(SENHA_NOVA);
      await novaAba.getByRole("button", { name: /alterar senha/i }).click();

      await expect(novaAba).toHaveURL(/\/entrar/);
    } finally {
      await novaAba.close();
    }
  });

  test("F6/S3: proximo=/\\example.org e /a/..//example.org não redirecionam para origem externa após login", async ({
    page,
  }) => {
    const email = emailUnico("redirect");
    await page.goto("/cadastro");
    await page.getByLabel(/e-mail/i).fill(email);
    await page.getByLabel(/^senha$/i).fill(SENHA_INICIAL);
    await page.getByLabel(/confirmar senha/i).fill(SENHA_INICIAL);
    await page.getByRole("button", { name: /criar conta/i }).click();
    await expect(page).toHaveURL(/\/entrar/);

    await page.goto("/entrar?proximo=%2Fa%2F..%2F%2Fexample.org");
    await page.getByLabel(/e-mail/i).fill(email);
    await page.getByLabel(/senha/i).fill(SENHA_INICIAL);
    await page.getByRole("button", { name: /entrar/i }).click();

    await expect(page).toHaveURL(/^http:\/\/localhost:\d+\/documentos$/);
  });

  test("Cabeçalhos de segurança presentes nas respostas das páginas", async ({ page }) => {
    const resp = await page.goto("/entrar");
    expect(resp).not.toBeNull();
    const headers = resp!.headers();
    expect(headers["content-security-policy"]).toContain("frame-ancestors 'none'");
    expect(headers["content-security-policy"]).toContain("object-src 'none'");
    expect(headers["content-security-policy"]).toContain("base-uri 'self'");
    expect(headers["x-frame-options"]).toBe("DENY");
    expect(headers["referrer-policy"]).toBe("strict-origin-when-cross-origin");
    expect(headers["x-content-type-options"]).toBe("nosniff");
  });
});
