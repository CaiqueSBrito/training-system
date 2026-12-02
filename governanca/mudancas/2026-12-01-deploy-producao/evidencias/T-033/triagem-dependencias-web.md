# Triagem de dependências da imagem `web` (ressalvas OpenAI — T-033)

Data: 2026-12-02  
Referência: `evidencias/T-033/reavaliacao-standalone-openai.md` e `msg_8dc380712ea6`.  
Nenhuma dependência foi adicionada ou atualizada (lockfile e `package.json` intactos).

## 1. Carência `.npmrc` no `builder` (`ADR-0007`)

- `apps/web/.npmrc` define `before=2026-11-24`.
- `apps/web/Dockerfile` foi ajustado para copiar `apps/web/.npmrc` junto com `package.json` e `package-lock.json` **antes** do `RUN npm ci`:
  `COPY apps/web/package.json apps/web/package-lock.json apps/web/.npmrc ./`
- Assim, a política de carência de 7 dias fica ativa também durante a instalação no estágio `builder`.

## 2. Vulnerabilidade crítica reportada pelo `npm ci`

- Comando executado sobre o lock atual (sem instalar nada novo):
  - `npm audit --omit=dev` → **`found 0 vulnerabilities`**.
  - `npm audit --json` → **`cross-spawn@7.0.6`** (severidade `critical`, indireta: `cross-spawn: Command injection on Windows when spawning batch files`).
- Origem na árvore de dependências (`npm ls cross-spawn --depth=4`):
  - `eslint@9.39.5` → `cross-spawn@7.0.6` (exclusivamente `devDependency`, ferramenta de lint).
- Chega ao runtime standalone? **Não.** Inspeção direta da camada final da imagem `ghcr.io/caiquesbrito/training-system/web:t033-local-test` (`find /app/node_modules -maxdepth 3 -name 'cross-spawn'`) retornou vazio.
- Ação: nenhuma atualização aplicada (exigiria aprovação humana e conferência de carência ADR-0007).

## 3. Avisos `EBADENGINE` (`jsdom`, `undici`, `w3c-xmlserializer`) no Node `22.15.0`

- Comando `npm ls jsdom undici w3c-xmlserializer --omit=dev --depth=5` → **`(empty)`** (nenhum dos três é dependência de produção).
- Origem na árvore de desenvolvimento (`npm ls ... --depth=4`):
  - `jsdom@31.0.1` (e `vitest@5.1.1` → `jsdom@31.0.1 deduped`)
    - `undici@8.13.1`
    - `w3c-xmlserializer@6.0.0`
- Chegam ao runtime standalone? **Não.** Inspeção direta em `/app/node_modules` da imagem `web` (`find /app/node_modules -maxdepth 3 \( -name 'jsdom' -o -name 'undici' -o -name 'w3c-xmlserializer' \)`) retornou vazio.
- Conclusão: são exclusivamente `devDependencies` de teste (`vitest`/`jsdom`), fora do runtime standalone.
