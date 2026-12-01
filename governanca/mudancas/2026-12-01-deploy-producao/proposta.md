---
id: 2026-12-01-deploy-producao
titulo: empacotamento, topologia de produção, CI e runbook de deploy
trilha: padrao
estado: aprovada
aprovacao: { por: humano, em: 2026-12-01, palavras: "Continue a implementação em loop, ate ter uma aplicação pronta para deploy, caso precise tomar decisões, considere as regras de negócio busque na internet algo e resolva de forma autônoma" }
---

## Por quê

A aplicação (API, worker, web) roda só em desenvolvimento, com `uv run` e `npm run dev`, e a infraestrutura local (`infra/compose.yaml`) foi feita para testes. Para o produto ficar pronto para deploy faltam: imagens das apps, uma topologia de produção decidida, TLS e proxy que não bufferize o SSE (ADR-0011), migrações aplicadas de forma controlada, separação de privilégios no banco (achado S8 da revisão de segurança da T-028), CI que barre regressão (decisão de 2026-11-24: GitHub Actions), backup e um runbook verificado.

## O que muda

1. **ADR-0019 — topologia de produção**: uma VM Linux única, em região no Brasil, com Docker Compose; Caddy na borda (TLS automático, `/api/*` para a API sem buffer de resposta, demais rotas para a web); serviços `web`, `api`, `worker`, `migrate` (execução única antes de subir as apps), Postgres da aplicação e Qdrant em volumes; Langfuse em perfil opcional. Dimensionamento mínimo e critério para sair da VM única.
2. **ADR-0020 — papéis do banco**: papel de migração (dono do esquema) separado do papel de execução da API e do worker (sem DDL, sem `DISABLE TRIGGER`), com as funções da fila liberadas só para o que a aplicação usa.
3. **Imagens** de `api`, `worker` e `web` (multi-stage, usuário não root, só o necessário em runtime, versões fixadas; pesos do reranker baixados no build com revisão fixa), `compose.prod.yaml`, `Caddyfile`, variáveis documentadas em `.env.production.example` sem segredo.
4. **Backup e restauração**: `pg_dump` do Postgres da aplicação e snapshot do Qdrant, com script de restauração testado.
5. **CI no GitHub Actions**: validador da governança, testes Python com Postgres/Qdrant de serviço, lint/teste/build da web, build das imagens; publicação das imagens no GHCR só em `main`.
6. **Runbook** (`docs/operacao/deploy.md`): provisionar a VM, segredos, primeira subida, migração, verificação de saúde, atualização sem perda, reversão, backup/restauração, rotação de chaves.
7. **Prova**: subir o `compose.prod.yaml` localmente (sem domínio público, TLS interno do Caddy) e rodar a jornada completa no navegador (cadastro, envio, ingestão, chat com fontes) através do Caddy, incluindo o SSE sem buffer.

## Fora do escopo

- Executar o deploy em infraestrutura paga, registrar domínio ou contratar provedor: depende de credenciais e contrato do humano. Tudo fica pronto para isso.
- Kubernetes, alta disponibilidade, múltiplas regiões, CDN.
- Cláusulas-padrão da ANPD com os provedores de LLM (Google e OpenRouter): é contrato do controlador; o runbook registra a exigência (Resolução CD/ANPD nº 19/2024).

## Riscos

- **Memória da VM**: Docling/torch e o reranker BGE no worker e na API, Postgres, Qdrant e, se ligado, Langfuse (ClickHouse). Mitigação: limites por serviço e dimensionamento medido na prova local.
- **SSE atrás do proxy**: buffer ou timeout corta o stream; coberto pela prova através do Caddy.
- **Migração em produção**: falha deixa o esquema intermediário; mitigação: serviço `migrate` único, downgrade conhecido, backup antes.
- **Dependências de build** (imagens base, Caddy): versões fixadas e publicadas há 7 dias ou mais.

## Esclarecido (por delegação do humano, 2026-12-01)

- Provedor: neutro no código; o runbook indica requisitos (VM x86-64, 8 vCPU, 16 GiB, 100 GiB SSD, região São Paulo) e exemplos. Motivo: dados de usuários brasileiros (LGPD), sem prender a um provedor.
- Proxy: Caddy (TLS automático e SSE com `flush_interval -1`), não Nginx.
- Registro de imagens: GHCR do repositório `CaiqueSBrito/training-system`.
