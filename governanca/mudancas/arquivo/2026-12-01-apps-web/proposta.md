---
id: 2026-12-01-apps-web
titulo: apps/web com conta, documentos e chat de estudo
trilha: padrao
estado: concluida
aprovacao: { por: humano, em: 2026-12-01, palavras: "Continue a implementação em loop, ate ter uma aplicação pronta para deploy, caso precise tomar decisões, considere as regras de negócio busque na internet algo e resolva de forma autônoma" }
---

## Por quê

A API já autentica, recebe o chat por SSE e expõe a linhagem; a mudança `2026-11-30-apps-worker-upload` traz o envio de documentos. Falta a interface que o usuário final usa: sem ela, o produto não está pronto para deploy. A ADR-0013 decidiu Next.js, React e TypeScript com tipos gerados do OpenAPI, e a ADR-0018 exige renderizar o conteúdo gerado só como texto.

## O que muda

1. **`apps/web`** (Next.js 16 com App Router, React 19, TypeScript estrito), fora do workspace Python, em português do Brasil, responsiva e com acessibilidade WCAG 2.2 AA nas telas novas.
2. **Tipos e cliente gerados do OpenAPI** da `apps/api` (`openapi-typescript` + `openapi-fetch`); nenhum tipo de contrato escrito à mão; o arquivo gerado é versionado e um teste falha se divergir do OpenAPI atual.
3. **Conta**: cadastro, entrada, saída e troca de senha, usando o cookie `__Host-training_session` da API e o cabeçalho `X-CSRF-Token` nas requisições que alteram estado; erros da API mostrados sem revelar se a conta existe.
4. **Documentos**: envio de PDF, DOCX ou Markdown com validação de tamanho no cliente (20 MiB) antes do envio, lista com o estado da ingestão atualizada periodicamente enquanto houver pedido pendente ou em processamento, e o motivo em linguagem simples quando recusado ou falho.
5. **Chat de estudo**: sessão de conversa, envio da mensagem, progresso por etapa lido do stream SSE (`fetch`, porque o POST não cabe em `EventSource`), e o resultado final:
   - flashcards com frente e verso (virar o cartão);
   - questionário com alternativas, correção após a resposta e explicação;
   - fontes de cada item (documento, página, seção, trecho) com a consulta de linhagem;
   - recusa, conteúdo insuficiente e erro mostrados com a mensagem da API, nunca como tela vazia.
6. **Conteúdo gerado só como texto** (ADR-0018): nenhum `dangerouslySetInnerHTML`, nenhum renderizador de markdown/HTML no conteúdo vindo da API; regra conferida por teste e por lint.
7. **Mesma origem**: o Next.js encaminha `/api/*` para a `apps/api` (rewrites), para que cookie `__Host-` e CSRF funcionem sem CORS.
8. Testes: unidade/componente com Vitest e Testing Library; ponta a ponta com Playwright contra a API real em ambiente descartável.

## Fora do escopo

- Recuperação de senha por e-mail, conta social, MFA, perfil, exclusão de conta e de documento.
- Painel de administração, métricas de uso, avaliação online.
- Imagens de produção e deploy (mudança de deploy).

## Riscos

- **Dependências novas** (Node 22, Next.js, React, TypeScript, openapi-typescript, openapi-fetch, Vitest, Testing Library, Playwright e o que puxarem). Resolução com a carência de 7 dias da ADR-0007, aplicada no npm.
- **XSS** pelo conteúdo gerado ou pelo nome do arquivo: mitigado pela regra de texto puro e revisão `seguranca-llm`.
- **CSRF e cookie `__Host-`** exigem mesma origem e HTTPS fora de `localhost`; o desenvolvimento usa `localhost` (contexto seguro no navegador).
- **SSE atrás de proxy**: o rewrite do Next.js não pode bufferizar o stream; conferido no teste ponta a ponta.

## Esclarecido (por delegação do humano, 2026-12-01)

- Gerenciador de pacotes: **npm** (já instalado com Node 22; sem novo gerenciador), lockfile versionado, carência de 7 dias por `before` na resolução.
- Atualização do estado dos documentos: consulta periódica (a cada 3 s com pedido ativo, parando quando todos terminam), sem WebSocket.
- Idioma e acessibilidade: pt-BR e WCAG 2.2 AA, por ser o público do produto.
