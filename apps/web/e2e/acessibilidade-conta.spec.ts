/**
 * T-030 (G3): idioma pt-BR, responsividade 360 px e acessibilidade WCAG 2.2 AA
 * com axe nas telas de conta (WEB-ACS-001).
 */

import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const SENHA = "senha-acessibilidade-123";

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

test.describe("WEB-ACS-001 — Acessibilidade e responsividade das telas de conta", () => {
  test("/entrar sem violações axe A/AA e sem rolagem horizontal em 360 px", async ({ page }) => {
    const resp = await page.goto("/entrar");
    expect(resp?.status()).toBe(200);
    await expect(page.getByRole("button", { name: /entrar/i })).toBeVisible();
    await auditarPagina(page, "/entrar");
  });

  test("/cadastro sem violações axe A/AA e sem rolagem horizontal em 360 px", async ({ page }) => {
    const resp = await page.goto("/cadastro");
    expect(resp?.status()).toBe(200);
    await expect(page.getByRole("button", { name: /criar conta/i })).toBeVisible();
    await auditarPagina(page, "/cadastro");
  });

  test("/documentos e /conta/senha (autenticado) sem violações axe A/AA e sem rolagem horizontal em 360 px", async ({
    page,
  }) => {
    const email = `a11y-${Date.now()}-${Math.random().toString(16).slice(2, 8)}@example.com`;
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

    await auditarPagina(page, "/documentos");

    await page.setViewportSize({ width: 1280, height: 720 });
    await page.getByRole("link", { name: /trocar senha/i }).click();
    await expect(page).toHaveURL(/\/conta\/senha/);
    await auditarPagina(page, "/conta/senha");
  });
});
