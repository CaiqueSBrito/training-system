# Dependências — T-030 (`apps/web`)

## Critério de resolução (ADR-0007)

- **Data da resolução**: `2026-12-01`
- **Data limite aplicada (carência de 7 dias)**: `2026-11-24`
- **Comando executado**: `npm install --before=2026-11-24` em `apps/web/`
- **Ambiente**: Node `v22.22.1`, npm `9.2.0`
- **Lockfile versionado**: `apps/web/package-lock.json`

## Dependências de produção (`dependencies`)

| Pacote | Versão resolvida | Papel |
| --- | --- | --- |
| `next` | `16.4.6` | Framework App Router e proxy/rewrite `/api/*` |
| `react` | `19.3.1` | Biblioteca de interface |
| `react-dom` | `19.3.1` | Renderização React no DOM |
| `openapi-fetch` | `0.17.0` | Cliente HTTP tipado a partir do OpenAPI |

## Dependências de desenvolvimento (`devDependencies`)

| Pacote | Versão resolvida | Papel |
| --- | --- | --- |
| `typescript` | `5.9.3` | Compilador TypeScript em modo estrito |
| `openapi-typescript` | `7.13.0` | Geração de `src/api/schema.d.ts` a partir de `openapi.json` |
| `eslint` | `9.39.5` | Lint e regra de proibição de `dangerouslySetInnerHTML` |
| `eslint-config-next` | `16.4.6` | Presets oficiais do Next.js (inclui `eslint-plugin-react`, `jsx-a11y`, `typescript-eslint`) |
| `vitest` | `5.1.1` | Runner de testes unitários e de componente |
| `@testing-library/react` | `16.3.3` | Testes de componente React |
| `@testing-library/dom` | `10.4.2` | Queries DOM da Testing Library |
| `@testing-library/jest-dom` | `8.0.0` | Matchers DOM para asserções |
| `@testing-library/user-event` | `14.6.13` | Simulação de interação de usuário nos testes de componente |
| `@playwright/test` | `1.65.1` | Testes ponta a ponta em navegador real |
| `@axe-core/playwright` | `4.14.0` | Auditoria automatizada WCAG 2.2 A/AA via axe no Playwright |
| `@vitejs/plugin-react` | `6.3.0` | Auxiliar necessário para transformar TSX/React 19 no Vitest |
| `jsdom` | `31.0.1` | Auxiliar necessário como ambiente DOM (`environment: "jsdom"`) para Vitest + Testing Library |
| `@types/node` | `22.20.5` | Definições de tipos TypeScript para APIs do Node 22 |
| `@types/react` | `19.3.0` | Definições de tipos TypeScript para React 19 |
| `@types/react-dom` | `19.3.0` | Definições de tipos TypeScript para React DOM 19 |

## Observações

- Os pacotes auxiliares (`@vitejs/plugin-react`, `jsdom`, `@types/node`, `@types/react`, `@types/react-dom`) são estritamente necessários para executar TypeScript estrito e Vitest + Testing Library com React 19.
- O `npm install --before=2026-11-24` registrou avisos `EBADENGINE` apenas para subdependências transitivas/dev (`jsdom@31.0.1` pede `^22.22.2`, instalado `v22.22.1`; `@redocly/openapi-core` pede `npm >=9.5.0`, instalado `9.2.0`), sem impedir o funcionamento.
