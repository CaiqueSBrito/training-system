/**
 * T-031 (complemento WEB-ACS-001 da revisão OpenAI):
 * auditoria axe WCAG 2.2 A/AA e largura 360 px nos estados dinâmicos de /documentos e /chat
 * (erro de validação, lista preenchida com pronto e recusado, flashcard frente/verso,
 * questão corrigida com explicação, fontes abertas e alerta de erro com Reenviar).
 */

import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const SENHA = "senha-a11y-dinamico-123";

async function auditarEstado(page: Page, nome: string) {
  await page.setViewportSize({ width: 1280, height: 720 });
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

test.describe("WEB-ACS-001 — Acessibilidade nos estados dinâmicos de /documentos e /chat", () => {
  test("estados dinâmicos de /documentos (erro + lista preenchida) e /chat (flashcard, questão, fontes abertas e erro) passam axe A/AA e 360 px", async ({
    page,
  }) => {
    const email = `a11y-dyn-${Date.now()}-${Math.random().toString(16).slice(2, 8)}@example.com`;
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

    // Estado dinâmico 1 (/documentos): lista populada (pronto + recusado) + erro de validação no cliente
    await page.route("**/api/documents", async (route) => {
      if (route.request().method() === "GET") {
        await route.fulfill({
          status: 200,
          headers: { "content-type": "application/json" },
          body: JSON.stringify({
            documentos: [
              {
                pedido_id: "11111111-1111-4111-8111-111111111111",
                nome_arquivo: "membrana-celular.md",
                formato: "markdown",
                tamanho_bytes: 1024,
                estado: "pronto",
                motivo: null,
                document_version_id: "ver-1",
                criado_em: "2026-12-02T01:00:00Z",
                atualizado_em: "2026-12-02T01:00:05Z",
              },
              {
                pedido_id: "22222222-2222-4222-8222-222222222222",
                nome_arquivo: "bloqueado.md",
                formato: "markdown",
                tamanho_bytes: 512,
                estado: "recusado",
                motivo: "injecao_detectada",
                document_version_id: null,
                criado_em: "2026-12-02T01:01:00Z",
                atualizado_em: "2026-12-02T01:01:05Z",
              },
            ],
          }),
        });
        return;
      }
      await route.continue();
    });

    await page.reload();
    await expect(page.getByText("membrana-celular.md")).toBeVisible();
    await expect(page.getByText("bloqueado.md")).toBeVisible();

    const input = page.getByLabel(/selecionar documento/i);
    await input.setInputFiles({
      name: "invalido.txt",
      mimeType: "text/plain",
      buffer: Buffer.from("formato invalido", "utf-8"),
    });
    await expect(page.getByRole("main").getByRole("alert")).toBeVisible();
    await auditarEstado(page, "/documentos (lista + erro)");
    await page.unroute("**/api/documents");

    // Estado dinâmico 2 (/chat): flashcard virado + questão corrigida + fontes abertas + erro com Reenviar
    await page.setViewportSize({ width: 1280, height: 720 });
    await page.getByRole("link", { name: /chat/i }).click();
    await expect(page).toHaveURL(/\/chat/);

    let chatCall = 0;
    await page.route("**/api/chat", async (route) => {
      chatCall += 1;
      if (chatCall === 1) {
        const sseBody = `event: final\ndata: ${JSON.stringify({
          status: "ok",
          mensagem: "Itens gerados para auditoria de acessibilidade.",
          itens: [
            {
              item_id: "item-a11y-fc",
              conteudo: {
                tipo: "flashcard",
                front: "Qual é a função da membrana celular?",
                back: "Regular a entrada e a saída de substâncias.",
                bloom_level: "compreender",
                citations: [{ chunk_ref: "C1", evidence: "Regula a entrada e a saída." }],
              },
            },
            {
              item_id: "item-a11y-q",
              conteudo: {
                tipo: "question",
                stem: "Qual estrutura forma a base da membrana?",
                options: ["Parede rígida", "Bicamada de fosfolipídios"],
                correct_index: 1,
                explanation: "A membrana é formada por uma bicamada de fosfolipídios.",
                bloom_level: "lembrar",
                citations: [{ chunk_ref: "C2", evidence: "Bicamada de fosfolipídios." }],
              },
            },
          ],
          omissoes: [],
          fontes: [],
          motivo_recusa: null,
          chat_turn_id: "turn-a11y",
          trace_id: "trace-a11y",
        })}\n\n`;
        await route.fulfill({
          status: 200,
          headers: { "content-type": "text/event-stream; charset=utf-8" },
          body: sseBody,
        });
        return;
      }
      await route.abort("failed");
    });

    await page.route("**/api/lineage/items/**", async (route) => {
      await route.fulfill({
        status: 200,
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          lineage: {
            item_id: "item-a11y-fc",
            chat_turn_id: "turn-a11y",
            trace_id: "trace-a11y",
            content: {
              tipo: "flashcard",
              front: "Qual é a função da membrana celular?",
              back: "Regular a entrada e a saída de substâncias.",
              bloom_level: "compreender",
              citations: [{ chunk_ref: "C1", evidence: "Regula a entrada e a saída." }],
            },
            citations: [
              {
                citation_id: "cit-a11y-1",
                chunk_ref: "C1",
                chunk_id: "chunk-1",
                document_id: "doc-biologia",
                document_version_id: "ver-1",
                page: 2,
                section_path: ["Biologia", "Membrana celular"],
                evidence: "Regula a entrada e a saída de substâncias.",
              },
            ],
          },
          spans: {},
        }),
      });
    });

    await page.getByLabel(/mensagem/i).fill("Gere flashcard e questão");
    await page.getByRole("button", { name: /enviar/i }).click();

    await page.getByRole("button", { name: /virar cartão/i }).click();
    await expect(page.getByText("Regular a entrada e a saída de substâncias.")).toBeVisible();

    await page.getByRole("button", { name: "Parede rígida" }).click();
    await expect(page.getByText(/incorreto/i)).toBeVisible();

    await page.getByRole("button", { name: /ver fontes/i }).first().click();
    await expect(page.getByText(/doc-biologia/)).toBeVisible();

    // Dispara 2º turno com falha de rede para auditar estado de erro + botão Reenviar
    await page.getByLabel(/mensagem/i).fill("Turno com erro de conexão");
    await page.getByRole("button", { name: /enviar/i }).click();
    await expect(page.getByRole("button", { name: /reenviar/i })).toBeVisible();

    await auditarEstado(page, "/chat (cards, questão corrigida, fontes abertas e erro)");
  });
});
