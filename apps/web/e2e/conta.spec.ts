/**
 * T-030 (G3): testes ponta a ponta de conta contra a apps/api real (WEB-CTA-001; ADR-0017).
 *
 * Executado em http://localhost (contexto seguro) para exercitar o cookie
 * __Host-training_session (HttpOnly, Secure, SameSite=Lax, Path=/) e X-CSRF-Token
 * através do rewrite /api/* do Next.js contra Postgres descartável real.
 */

import { expect, test, type Page } from "@playwright/test";

const SENHA_INICIAL = "senha-segura-e2e-123";
const SENHA_NOVA = "nova-senha-segura-e2e-456";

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

test.describe("WEB-CTA-001 — Conta (ponta a ponta contra API real)", () => {
  test("cadastro e entrada levam à tela de documentos com sessão válida e CSRF só em memória", async ({
    page,
    context,
  }) => {
    const email = emailUnico("alice");
    await cadastrarEEntrar(page, email, SENHA_INICIAL);

    await expect(page.getByText(email)).toBeVisible();

    const cookies = await context.cookies("http://localhost");
    const sessionCookie = cookies.find((c) => c.name === "__Host-training_session");
    expect(sessionCookie).toBeDefined();
    expect(sessionCookie?.httpOnly).toBe(true);
    expect(sessionCookie?.secure).toBe(true);

    const storage = await page.evaluate(() => ({
      local: Object.keys(window.localStorage),
      session: Object.keys(window.sessionStorage),
      docCookie: document.cookie,
    }));
    expect(storage.local).toHaveLength(0);
    expect(storage.session).toHaveLength(0);
    expect(storage.docCookie).not.toContain("__Host-training_session");
  });

  test("saída volta à tela de entrada e bloqueia rotas protegidas", async ({ page }) => {
    const email = emailUnico("bob");
    await cadastrarEEntrar(page, email, SENHA_INICIAL);

    await page.getByRole("button", { name: /sair/i }).click();
    await expect(page).toHaveURL(/\/entrar/);

    await page.goto("/documentos");
    await expect(page).toHaveURL(/\/entrar/);

    await page.goto("/conta/senha");
    await expect(page).toHaveURL(/\/entrar/);
  });

  test("falha de entrada mostra exatamente a mesma mensagem para e-mail inexistente e senha errada", async ({
    page,
  }) => {
    const email = emailUnico("carol");
    await page.goto("/cadastro");
    await page.getByLabel(/e-mail/i).fill(email);
    await page.getByLabel(/^senha$/i).fill(SENHA_INICIAL);
    await page.getByLabel(/confirmar senha/i).fill(SENHA_INICIAL);
    await page.getByRole("button", { name: /criar conta/i }).click();
    await expect(page).toHaveURL(/\/entrar/);

    await page.getByLabel(/e-mail/i).fill(emailUnico("nao-existe"));
    await page.getByLabel(/senha/i).fill("qualquer-senha-123");
    await page.getByRole("button", { name: /entrar/i }).click();
    const msgInexistente = (await page.getByRole("main").getByRole("alert").textContent())?.trim();

    await page.goto("/entrar");
    await page.getByLabel(/e-mail/i).fill(email);
    await page.getByLabel(/senha/i).fill("senha-errada-123456");
    await page.getByRole("button", { name: /entrar/i }).click();
    const msgSenhaErrada = (await page.getByRole("main").getByRole("alert").textContent())?.trim();

    expect(msgInexistente).toBeTruthy();
    expect(msgInexistente).toBe(msgSenhaErrada);
  });

  test("429 da API na entrada informa para tentar mais tarde sem revelar se a conta existe", async ({
    page,
  }) => {
    const email = emailUnico("limite");
    await page.goto("/entrar");

    // Limite por conta configurado na API E2E = 3 tentativas; a 4ª retorna 429.
    for (let i = 0; i < 4; i++) {
      await page.getByLabel(/e-mail/i).fill(email);
      await page.getByLabel(/senha/i).fill(`senha-incorreta-${i}-12345`);
      await Promise.all([
        page.waitForResponse(
          (resp) => resp.url().includes("/api/auth/login") && resp.request().method() === "POST",
        ),
        page.getByRole("button", { name: /entrar/i }).click(),
      ]);
      await expect(page.getByRole("main").getByRole("alert")).toBeVisible();
    }

    const texto = (await page.getByRole("main").getByRole("alert").textContent()) ?? "";
    expect(texto).toMatch(/mais tarde|tentativas/i);
    expect(texto).not.toMatch(/não existe|cadastrad|encontrad/i);
  });

  test("troca de senha exige CSRF, revoga a sessão atual e exige login com a nova senha", async ({
    page,
  }) => {
    const email = emailUnico("diana");
    await cadastrarEEntrar(page, email, SENHA_INICIAL);

    await page.getByRole("link", { name: /trocar senha/i }).click();
    await expect(page).toHaveURL(/\/conta\/senha/);

    await page.getByLabel(/senha atual/i).fill(SENHA_INICIAL);
    await page.getByLabel(/^nova senha$/i).fill(SENHA_NOVA);
    await page.getByLabel(/confirmar nova senha/i).fill(SENHA_NOVA);
    await page.getByRole("button", { name: /alterar senha/i }).click();

    await expect(page).toHaveURL(/\/entrar/);

    await page.goto("/documentos");
    await expect(page).toHaveURL(/\/entrar/);

    // Senha antiga não entra mais.
    await page.getByLabel(/e-mail/i).fill(email);
    await page.getByLabel(/senha/i).fill(SENHA_INICIAL);
    await page.getByRole("button", { name: /entrar/i }).click();
    await expect(page.getByRole("main").getByRole("alert")).toBeVisible();

    // Nova senha entra com sucesso.
    await page.getByLabel(/e-mail/i).fill(email);
    await page.getByLabel(/senha/i).fill(SENHA_NOVA);
    await page.getByRole("button", { name: /entrar/i }).click();
    await expect(page).toHaveURL(/\/documentos/);
  });

  test("rotas protegidas redirecionam para /entrar quando sem sessão", async ({ page }) => {
    await page.goto("/documentos");
    await expect(page).toHaveURL(/\/entrar/);

    await page.goto("/conta/senha");
    await expect(page).toHaveURL(/\/entrar/);
  });
});
