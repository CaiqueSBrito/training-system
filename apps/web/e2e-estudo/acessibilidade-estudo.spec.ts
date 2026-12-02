/**
 * T-031 (G3): idioma pt-BR, responsividade 360 px e acessibilidade WCAG 2.2 AA
 * com axe nas telas de documentos e chat de estudo (WEB-ACS-001).
 */

import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const SENHA = "senha-acessibilidade-estudo-123";

async function auditarPagina(page: Page, nome: string) {
  const lang = await page.locator("html").getAttribute("lang");
  expect(lang, `${nome}: <html lang>`).toBe("pt-BR");

  const resultado = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
    .analyze();
  expect(resultado.violations, `${nome}: violações axe`).toEqual([]);

  await page.setViewportSize({ width: 360, height: 740 });
  const semRolagemHorizontal = await page.evaluate(
    () => document.documentElement.scrollWidth <= window.innerWidth,
  );
  expect(semRolagemHorizontal, `${nome}: sem rolagem horizontal em 360 px`).toBe(true);
}

test.describe("WEB-ACS-001 — Acessibilidade e responsividade de /documentos e /chat", () => {
  test("/documentos (com envio e lista) e /chat sem violações axe A/AA e sem rolagem horizontal em 360 px", async ({
    page,
  }) => {
    const email = `a11y-estudo-${Date.now()}-${Math.random().toString(16).slice(2, 8)}@example.com`;
    await page.goto("/cadastro");
    await page.getByLabel(/e-mail/i).fill(email);
    await page.getByLabel(/^senha$/i).fill(SENHA);
    await page.getByLabel(/confirmar senha/i).fill(SENHA);
    await page.getByRole("button", { name: /criar conta/i }).click();
    await expect(page).toHaveURL(/\/entrar/);

    await page.getByLabel(/e-mail/i).fill(email);
    await page.getByLabel(/senha/i).fill(SENHA);
    await page.getByRole("button", { name: /entrar/i }).click();
    await expect(page).toHaveURL(/\/documentos/);

    // Exige que o formulário real de envio de documentos exista antes de auditar
    await expect(page.getByLabel(/selecionar documento|arquivo/i)).toBeVisible();
    await auditarPagina(page, "/documentos");

    await page.setViewportSize({ width: 1280, height: 720 });
    await page.getByRole("link", { name: /chat/i }).click();
    await expect(page).toHaveURL(/\/chat/);
    await expect(page.getByLabel(/mensagem/i)).toBeVisible();
    await auditarPagina(page, "/chat");
  });
});
