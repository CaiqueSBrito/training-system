# T-046 — Correção documental R4: atualização de `filelock` para `4.3.3`, logs brutos da verificação focal e varredura OSV R4

- **Data:** 2026-12-11T15:51:31-03:00 (`2026-12-11T18:51:31Z`)
- **Dispatch Orca:** `ctx_fe31fd6fabde` (worker Google, papel `avaliacao-observabilidade`; revisão independente pendente: OpenAI)
- **Origem:** reprovação da seleção `filelock 4.3.0` na revisão independente OpenAI `ctx_47f2f20ca784`.

## 1. Correção documental explícita sobre a R3 (histórico preservado)

Os artefatos históricos da R3 permanecem **intactos** e sem edição:
- `evidencias/T-046/relatorio-osv-lockfiles-r3.md` (SHA-256 `05c82ab6e0558d1a692a5bfae7c781404c8bbbd3307116b039fca9e57a448254`)
- `evidencias/T-046/osv-scan-lockfiles-r3.txt` (SHA-256 `0b1834deabd226bf7f9a85efd63964011d68dbe1a58e57e2b579eac0862ddd9b`)

**Correção:** na R3, `filelock 4.3.0` foi escolhido com base apenas nos avisos OSV/PyPI/GHSA, afirmando incorretamente que `4.3.3` continha apenas correções de bug sem impacto de segurança. Revalidação direta do changelog oficial (`https://py-filelock.readthedocs.io/en/latest/changelog.html`) confirma que `4.3.3 (2026-12-04)` possui seção explícita **Security**:

> **Security:** On Unix, when creating the lock file is denied, `FileLock` no longer follows a symlink at the lock path to decide whether the file exists. Another account that swaps one in can no longer learn from how `acquire()` fails whether the symlink’s target exists for the locking account. Such a symlink now fails with `ELOOP` whatever it points to (PR #1144).

Como `filelock 4.3.3` completou os 7 dias completos de carência em `2026-12-11T18:20:48.789635Z` (já elegível antes do preflight da R3), `4.3.3` é a versão corretiva elegível adequada para o bloco `filelock` em `uv.lock`.

## 2. Revalidação de fontes oficiais, carência de 7 dias e integridade (`filelock 4.3.3`)

Relógio UTC verificado na revalidação R4: `2026-12-11T18:50:15Z` (corte de 7 dias completos: `2026-12-04T18:50:15Z`).

- **Fontes consultadas:**
  - Changelog oficial: `https://py-filelock.readthedocs.io/en/latest/changelog.html` (seção `4.3.3 (2026-12-04)` → `Security`, PR #1144).
  - PyPI Simple API v1 (`https://pypi.org/simple/filelock/`) e PyPI JSON API (`https://pypi.org/pypi/filelock/4.3.3/json`): `yanked = false`, `requires_python = ">=3.11"`, `requires_dist = None`, `vulnerabilities = []` (0).
  - OSV API (`https://api.osv.dev/v1/query` para `PyPI/filelock==4.3.3`): `0 vulns`.
- **Carência de 7 dias:**
  - `filelock-4.3.3-py3-none-any.whl`: upload `2026-12-04T18:20:47.249748Z` → elegível desde `2026-12-11T18:20:47.249748Z`.
  - `filelock-4.3.3.tar.gz`: upload `2026-12-04T18:20:48.789635Z` → elegível desde `2026-12-11T18:20:48.789635Z`.
- **Integridade verificada por download direto do PyPI:**
  - `filelock-4.3.3.tar.gz`: tamanho `746439` bytes, SHA-256 `91d2427a74e2a5e78a1c94fc348dc8803b5f3f64dc5d6e6bab10bad29278650f` (100% compatível com PyPI Simple/JSON).
  - `filelock-4.3.3-py3-none-any.whl`: tamanho `245561` bytes, SHA-256 `a03c1dac54ffe24bd0e8478b37aa19d8f89186a9ccc90e2acac88ad809deb3b3` (100% compatível com PyPI Simple/JSON).
- **Compatibilidade com dependentes no workspace:** `datasets==5.2.0` (`filelock`), `huggingface-hub==1.33.0` (`filelock>=3.10.0`), `litellm==1.109.1` (`filelock>=3.16.1,<5`), `torch==2.15.0+cpu` (`filelock`) — todos satisfeitos por `4.3.3` sem dependência nova.

## 3. Edição aplicada (somente bloco `filelock` em `uv.lock`)

Aplicada exclusivamente via ferramenta de edição em `uv.lock` (linhas 877–884); `apps/web/package-lock.json` permaneceu inalterado em relação à R3 (`minimatch` `11.0.10` em `typescript-estree`, cópias `3.1.5` e `5.1.9`, e `cross-spawn` `7.1.1` preservados):

```diff
 [[package]]
 name = "filelock"
-version = "4.2.11"
+version = "4.3.3"
 source = { registry = "https://pypi.org/simple" }
-sdist = { url = "https://files.pythonhosted.org/packages/bf/9d/7ec738e68764703d07eb4da4b43aabf0ae6f969f34cb3792a88af400abc5/filelock-4.2.11.tar.gz", hash = "sha256:0cb84119fb8dce17898e1f69c974d5019daa59c4d7656be390a5fa59ccced912", size = 680235, upload-time = "2026-11-17T06:35:26.056Z" }
+sdist = { url = "https://files.pythonhosted.org/packages/40/b8/a74f3f881abc18a1c5a79db682eeaef2913703dc9c1b7abb39b880285f5b/filelock-4.3.3.tar.gz", hash = "sha256:91d2427a74e2a5e78a1c94fc348dc8803b5f3f64dc5d6e6bab10bad29278650f", size = 746439, upload-time = "2026-12-04T18:20:48.789Z" }
 wheels = [
-    { url = "https://files.pythonhosted.org/packages/ed/50/efc158a54b0046104b546f24b28ca1bf25b72969adb960032252a1687a96/filelock-4.2.11-py3-none-any.whl", hash = "sha256:020e229e4bb9d410fc799c07ddf45fa217cba970278f40b30751d94f309b69e2", size = 222003, upload-time = "2026-11-17T06:35:24.668Z" },
+    { url = "https://files.pythonhosted.org/packages/89/27/26e0ff3ad56081f0b33527ca308ff7ca75bbb6783013f63ba4f1f6cfa894/filelock-4.3.3-py3-none-any.whl", hash = "sha256:a03c1dac54ffe24bd0e8478b37aa19d8f89186a9ccc90e2acac88ad809deb3b3", size = 245561, upload-time = "2026-12-04T18:20:47.249Z" },
 ]
```

### Conferência de hashes (SHA-256)

| Arquivo | SHA-256 antes da R4 (pós-R3) | SHA-256 após R4 | Estado |
| --- | --- | --- | --- |
| `uv.lock` | `001e87aecefd26a141e41ed994382e6df51a251031ea7e7dc27b6cd265aeff7e` | `5f9affd20e40032241f23a0788bddd11cb7d13f5f8f2f77461d123607e776cf8` | Alterado (somente bloco `filelock` → `4.3.3`) |
| `apps/web/package-lock.json` | `05d2568886626a6eb8bf2dacd52878ebacd0cb3d158c3c9edd3006c9cb4deb5a` | `05d2568886626a6eb8bf2dacd52878ebacd0cb3d158c3c9edd3006c9cb4deb5a` | Inalterado nesta rodada |
| `apps/web/.npmrc` | `f9b8d772bc0fdfb202f5d11cd1b93c94a7a1d074104c4347b846267e60fd8cd0` | `f9b8d772bc0fdfb202f5d11cd1b93c94a7a1d074104c4347b846267e60fd8cd0` | Inalterado |
| `apps/web/package.json` | `95b022879e45a011eca48432dcf7561b5d76bfda174039a8a0f21787a21c1591` | `95b022879e45a011eca48432dcf7561b5d76bfda174039a8a0f21787a21c1591` | Inalterado |
| `pyproject.toml` | `37897ebd23bb65103758c8171579804c6fc1c78c1a64b59ab3f35da4a5c3703c` | `37897ebd23bb65103758c8171579804c6fc1c78c1a64b59ab3f35da4a5c3703c` | Inalterado |
| `.github/actions/osv-scan/action.yml` | `0b1d762cfd2c0a9610827ca5c054c8b5c446c718f7933ad7fdb40760e7079a27` | `0b1d762cfd2c0a9610827ca5c054c8b5c446c718f7933ad7fdb40760e7079a27` | Inalterado |
| `.github/workflows/ci.yml` | `061940c087b8e6c3e76e9a02848b28995fcdf7dffeb8865d14a9d0ca3e58b5ba` | `061940c087b8e6c3e76e9a02848b28995fcdf7dffeb8865d14a9d0ca3e58b5ba` | Inalterado |
| `evidencias/T-046/relatorio-osv-lockfiles-r3.md` | `05c82ab6e0558d1a692a5bfae7c781404c8bbbd3307116b039fca9e57a448254` | `05c82ab6e0558d1a692a5bfae7c781404c8bbbd3307116b039fca9e57a448254` | Preservado intacto |
| `evidencias/T-046/osv-scan-lockfiles-r3.txt` | `0b1834deabd226bf7f9a85efd63964011d68dbe1a58e57e2b579eac0862ddd9b` | `0b1834deabd226bf7f9a85efd63964011d68dbe1a58e57e2b579eac0862ddd9b` | Preservado intacto |

## 4. Logs brutos da verificação focal isolada

Captura integral preservada em **`evidencias/T-046/verificacao-focal-r4.txt`** (`EXIT_CODE_VERIFICACAO_FOCAL_R4=0`):
- Parse TOML (`uv.lock`: `filelock = 4.3.3`) e JSON (`apps/web/package-lock.json`: `minimatch` `11.0.10`, `3.1.5`, `5.1.9`; `cross-spawn` `7.1.1`) OK.
- `uv lock --check` → exit 0 (`Resolved 243 packages in 28ms`).
- `uv sync --all-packages --frozen --dry-run` → exit 0 (`- filelock==4.3.0`, `+ filelock==4.3.3`, sem alterar `.venv`).
- Instalação isolada descartável `UV_PROJECT_ENVIRONMENT=/tmp/t046-verif-r4-7pJHs1/venv uv sync --frozen --package training-llm` → exit 0 (72 pacotes instalados, `filelock==4.3.3` importado em runtime como `UnixFileLock`).
- Instalação isolada descartável `npm ci --ignore-scripts` com `apps/web/.npmrc` intacto → exit 0 (`added 457 packages in 10s`; runtime Node validou `minimatch@11.0.10`, cópias `3.1.5` e `5.1.9`, e `cross-spawn@7.1.1`). Diretório temporário removido ao final.

## 5. Varredura OSV-Scanner OCI R4 (execução única)

- **Captura integral:** **`evidencias/T-046/osv-scan-lockfiles-r4.txt`**
- **Imagem OCI:** `ghcr.io/google/osv-scanner-action:v2.7.1@sha256:3fa25659351c9a5527b30d73b6f3c2ee0bcac106d6220948211d87379d08f243`
- **Comando:** `docker run --rm --mount "type=bind,source=$(pwd),target=/work,readonly" --workdir /work --entrypoint /root/osv-scanner <IMG> scan source --lockfile=uv.lock --lockfile=apps/web/package-lock.json`
- **Pacotes varridos:** 243 em `uv.lock` e 525 em `apps/web/package-lock.json`.
- **Exit code:** `1` (`EXIT_CODE_OSV_SCAN=1`).
- **Resumo do scanner:** `Total 2 packages affected by 5 known vulnerabilities (0 Critical, 0 High, 1 Medium, 0 Low, 4 Unknown) from 1 ecosystem. 0 vulnerabilities can be fixed.`
- **Resultado por pacote:**
  - `filelock` `4.3.3` (`uv.lock`): **0 achados** (cobre os 30 avisos OSV anteriores e a correção Security Unix symlink/oráculo PR #1144 do changelog oficial).
  - `minimatch` `11.0.10` e `cross-spawn` `7.1.1` (`apps/web/package-lock.json`): **0 achados** em todos os 525 pacotes.
  - `diskcache` `5.6.3` (`uv.lock`): **aberto e não resolvido** (`PYSEC-2026-2447` / `GHSA-w8v5-vhqr-4h9v`, CVSS 5.2 Medium, `FIXED VERSION: --`, sem supressão).
  - `orjson` `3.13.0` (`uv.lock`): **aberto e não resolvido** (`PYSEC-2026-4403`, `PYSEC-2026-4404`, `PYSEC-2026-4405`, `PYSEC-2026-4406`, severidade `Unknown`, `FIXED VERSION: --`, sem correção upstream reportada pelo OSV e sem supressão).

## 6. Status exatos de evidência

- **Revalidação de changelog oficial, PyPI, OSV, integridade por download direto e carência de 7 dias (`filelock 4.3.3`):** `Passou`
- **Atualização mínima do bloco `filelock` em `uv.lock` para `4.3.3` e preservação dos artefatos históricos R3 e de `apps/web/package-lock.json`:** `Passou`
- **Verificação focal isolada de instalação/compatibilidade (`evidencias/T-046/verificacao-focal-r4.txt`):** `Passou`
- **Eliminação dos achados de `filelock` e `minimatch` na varredura OSV R4 (`evidencias/T-046/osv-scan-lockfiles-r4.txt`):** `Passou`
- **Varredura OSV-Scanner agregada dos dois lockfiles (`uv.lock` + `apps/web/package-lock.json`):** `Falhou` (`EXIT_CODE_OSV_SCAN=1`; `diskcache` 5.6.3 e `orjson` 3.13.0 seguem abertos sem versão corretiva upstream; `0 vulnerabilities can be fixed`)
- **Correção upstream de `diskcache` e `orjson`:** `Bloqueado` (sem versão corrigida upstream reportada no OSV; não declarados resolvidos nem suprimidos)
- **Validador de governança (`uv run --no-sync validar-governanca`):** `Passou`
- **Suíte completa Python/web, build de imagens, CI remoto, varredura dos 4 digests e deploy:** `Não executado` (fora do escopo desta correção)

## 7. Restrições respeitadas

- Nenhuma alteração em código de produto, pins de modelos, dependências novas, casos de teste, scanner, política de carência (`pyproject.toml`, `apps/web/.npmrc`), `.env`, frontmatter de `T-046.md`, commit, push ou deploy.
- Encaminhado para revisão independente OpenAI.
