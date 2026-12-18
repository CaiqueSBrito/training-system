# ADR-0022 — Riscos aceitos de dependências da avaliação: `orjson` 3.13.0 e `diskcache` 5.6.3 via RAGAS

Estado: **Aceita** (humano, 2026-12-11: "A, iremos aceitar o risco formalmente, eles são depêndencias obrigatorias para o projeto."; registro em `governanca/mudancas/2026-12-01-deploy-producao/tarefas/T-046.md`, "Decisões e conflitos"). Mudança `2026-12-01-deploy-producao`, tarefa T-046, requisito DEP-SUP-001. Responde aos achados abertos da varredura R4 em `governanca/mudancas/2026-12-01-deploy-producao/evidencias/T-046/relatorio-osv-lockfiles-r4.md` e `osv-scan-lockfiles-r4.txt`.

## Contexto

A varredura R4 dos dois lockfiles (`uv.lock` e `apps/web/package-lock.json`), feita com o OSV-Scanner v2.7.1 fixado por digest OCI, terminou com **exit 1**: "Total 2 packages affected by 5 known vulnerabilities (0 Critical, 0 High, 1 Medium, 0 Low, 4 Unknown) from 1 ecosystem. 0 vulnerabilities can be fixed." As correções possíveis (`cross-spawn` 7.1.1, `minimatch` 11.0.10, `filelock` 4.3.3) já foram aplicadas nas rodadas anteriores da T-046. Sobraram dois pacotes, os dois só no `uv.lock`:

| Pacote | Aviso (aliases) | O que é | Severidade | Versões afetadas |
| --- | --- | --- | --- | --- |
| `orjson` 3.13.0 | PYSEC-2026-4403 (CVE-2026-111182, GHSA-8w9h-qcf8-jg86) | colisão de hash de chave em `orjson.loads()`: um valor pode ir para o campo errado, no mesmo documento ou num pedido seguinte do mesmo processo | sem CVSS no OSV ("Unknown" no scanner) | 2.0.10 até 3.13.0 |
| `orjson` 3.13.0 | PYSEC-2026-4404 (CVE-2026-111186, GHSA-gxwc-9pfr-x84p) | estouro de buffer no heap em `orjson.dumps()` (strings seguidas de números numa lista/tupla); queda, vazamento de dados de outro pedido, possível execução de código | sem CVSS no OSV | 3.12.0, 3.13.0 |
| `orjson` 3.13.0 | PYSEC-2026-4405 (CVE-2026-111189, GHSA-xx49-6mph-j9xm) | uso após liberação em `orjson.loads()` com `memoryview` já liberada | sem CVSS no OSV | 3.5.0 até 3.13.0 |
| `orjson` 3.13.0 | PYSEC-2026-4406 (CVE-2026-120506, GHSA-x24x-6cph-g679) | estouro de buffer no heap em `orjson.dumps()` ao fechar listas aninhadas | sem CVSS no OSV | 3.8.4–3.8.9 e 3.10.6 até 3.13.0 |
| `diskcache` 5.6.3 | PYSEC-2026-2447 / GHSA-w8v5-vhqr-4h9v (CVE-2025-69872) | desserialização `pickle` do cache: quem tem escrita no diretório do cache executa código quando a aplicação lê dele | CVSS 4.0 5.2, Média (`AV:L/PR:L/UI:A`) | 0 até 5.6.3 |

Os avisos de `orjson` foram publicados entre 2026-12-08 e 2026-12-10; a Trail of Bits os descreve como "unpatched critical vulnerabilities". Não há CVSS no registro OSV, por isso o scanner mostra "Unknown"; a ausência de nota não é prova de risco baixo.

**Sem versão corrigida.** Todos os avisos têm só `last_affected` (sem `fixed`) e o scanner mostra `FIXED VERSION: --`. Consulta ao PyPI em 2026-12-11: a última versão de `orjson` é a 3.13.0 (2026-10-07) e a de `diskcache` é a 5.6.3 (2023-08-31). A última versão do `ragas` é a 0.4.4 (2026-11-14), que exige `diskcache>=5.6.3`.

**Cadeia de dependência** (`uv tree --frozen --invert`, conferida em 2026-12-11). Os dois pacotes só entram pelo `ragas` 0.4.4, dependência direta de `training-evals` (`evals/pyproject.toml`: `ragas>=0.4,<0.5`):

```text
diskcache v5.6.3
└── ragas v0.4.4
    └── training-evals v0.1.0

orjson v3.13.0
├── langgraph-sdk v0.4.14 → langgraph v1.2.22 → langchain v1.5.0 → ragas v0.4.4 → training-evals v0.1.0
└── langsmith v0.15.0
    ├── langchain-classic v1.0.8 → langchain-community v0.4.2 → ragas v0.4.4 → training-evals
    ├── langchain-community v0.4.2 → ragas v0.4.4
    └── langchain-core v1.8.2 → (langchain, langchain-openai, langgraph, …) → ragas v0.4.4
```

Nenhum outro pacote do workspace depende de `orjson` ou de `diskcache`. Eles aparecem no `uv.lock` da raiz porque `evals/` é membro do workspace uv (ADR-0007).

Restrições que pesam:

- **RAGAS é obrigatório**: a avaliação guiada da trilha LLM depende dele (ADR-0006; `governanca/pipeline.md`, princípio 7). O humano confirmou: "eles são depêndencias obrigatorias para o projeto".
- **Sem dependência nova sem o humano e carência de 7 dias** (regra dura 4, ADR-0007): não há versão corrigida para adotar, elegível ou não.
- **Sem supressão**: a decisão humana manteve o achado visível no scanner e os dois lockfiles na varredura.

## Decisão

Os cinco avisos acima ficam **aceitos** enquanto não houver versão corrigida, com as mitigações e os gatilhos abaixo.

1. **Nada é suprimido.** Não há `osv-scanner.toml`, lista de `IgnoredVulns`, lockfile fora da varredura nem mudança no scanner ou no CI. A varredura dos lockfiles continua `Falhou` (exit 1); esta ADR explica por que o achado é tolerado, não o converte em `Passou`.
2. **Os lockfiles não mudam por causa desta ADR.** `orjson` 3.13.0 e `diskcache` 5.6.3 seguem fixados, com hash, no `uv.lock`.
3. **`training-evals` não entra em imagem de produção.** Qualquer mudança que leve o `ragas`, o `orjson` ou o `diskcache` a uma imagem de `api`, `worker`, `web` ou `backup` dispara o gatilho abaixo antes do merge.

### Mitigações vigentes

Só o que já existe no repositório. Nenhuma delas corrige as vulnerabilidades; elas limitam onde o código afetado roda.

| Mitigação | Onde | Contra o quê | Estado da prova |
| --- | --- | --- | --- |
| As imagens Python instalam só pacotes listados com `uv sync --frozen --no-dev --no-editable --package …`, **sem `training-evals`**: `api` (`training-api`, `-observability`, `-generation`, `-retrieval`, `-ingestion`, `-llm`), `worker` (`training-worker`, `-ingestion`, `-llm`, `-observability`), `web` (`training-api`, `-observability`, só para gerar o OpenAPI no estágio de build). `evals/pyproject.toml` é copiado só para o uv resolver o workspace. A imagem `backup` não instala pacotes Python do workspace | `apps/api/Dockerfile`, `apps/worker/Dockerfile`, `apps/web/Dockerfile`, `infra/backup/Dockerfile` | código afetado rodando em produção, exposto a entrada de usuários | **configuração**, não prova de imagem. Ausência de `orjson` e `diskcache` nas imagens construídas: **Não executado** |
| As imagens construídas e as candidatas publicadas passam pelo mesmo OSV-Scanner (`scan image --archive`) e falham se ele acusar algo; se `orjson` 3.13.0 ou `diskcache` 5.6.3 entrassem numa imagem, essa varredura falharia | `.github/workflows/ci.yml`, jobs `build-images` e `publish-candidates` | o pacote chegar a uma imagem sem ninguém perceber | CI remoto **Não executado** (T-046) |
| Nenhum código do projeto importa `orjson` ou `diskcache` diretamente, e o projeto não configura cache do RAGAS (nenhuma ocorrência de `cache` em `evals/*.py`). Os imports do `ragas` **não** são todos tardios: `evals/runner_ressalvas.py` (linhas 47–51) e `evals/tests/test_ressalvas_runner.py` (linhas 18–20) importam o `ragas` no topo do módulo; só `evals/runner_geracao.py` (linhas 754–755 e 790–792) importa dentro das funções. Importação tardia não é tratada aqui como mitigação | `packages/`, `apps/`, `evals/` (busca em 2026-12-11) | caminho de leitura de cache `pickle` do `diskcache` aberto pelo projeto | inspeção de código |
| Nenhuma configuração de LangSmith ou LangChain em `.env.example` e `.env.production.example` | arquivos de ambiente | `orjson` serializando dados do projeto para um serviço externo de traces | inspeção de configuração |
| A avaliação é um processo em lote, fora do tráfego da aplicação, sobre o corpus de `evals/datasets/` revisado pelo humano, não sobre pedidos de usuários. Ela **não** roda sem rede: faz chamadas reais aos juízes externos (LiteLLM/OpenRouter, ADR-0006), e o conteúdo externo que recebe (respostas dos juízes e de provedores) não é presumido seguro | ADR-0006; `evals/runner_ressalvas.py`, `evals/runner_geracao.py` | entrada de usuários da aplicação chegando ao `orjson.loads()`/`dumps()`; não protege contra conteúdo externo hostil | decisão registrada |
| Lockfile com hashes e carência de 7 dias | `uv.lock`, `pyproject.toml` (`exclude-newer = "7 days"`); ADR-0007 | troca silenciosa de versão ou versão maliciosa recém-publicada | vigente |

**O que sobra.** O `orjson` e o `diskcache` são instalados por `uv sync --all-packages --frozen` nas máquinas de desenvolvimento e nos jobs `governanca` e `python-tests` do CI, onde `uv run pytest` executa os testes de `evals/`. Ali eles rodam com os dados da avaliação e, na avaliação real, com as respostas dos juízes externos. Os avisos de `orjson` atingem os dois sentidos: no `orjson.loads()`, colisão de hash de chave (PYSEC-2026-4403) e uso após liberação de `memoryview` (PYSEC-2026-4405); no `orjson.dumps()`, estouros de buffer no heap (PYSEC-2026-4404 e 4406). Se o conteúdo lido ou serializado for controlado por um atacante, esse processo pode cair, expor memória de outro pedido ou, nos estouros de heap, executar código; o risco não fica em zero fora da produção.

### Efeito no job OSV do CI

Lido em `.github/workflows/ci.yml` e `.github/actions/osv-scan/action.yml`, sem alterá-los:

- O job `osv-scan` roda em todo `push` e `pull_request`, com `contents: read`. A action local executa a imagem `ghcr.io/google/osv-scanner-action:v2.7.1@sha256:3fa25659…` com entrypoint `/bin/sh -eu -c "set -f; exec /root/osv-scanner $1"`, sem `exit_code_redirect.sh`. O argumento é `scan source --lockfile=uv.lock --lockfile=apps/web/package-lock.json`. Não há `continue-on-error` nem arquivo de configuração do scanner.
- Com os cinco avisos abertos, o scanner devolve exit 1 (como na R4 local), e **o job `osv-scan` falha** em todo push e pull request.
- `publish-candidates` declara `needs: [governanca, python-tests, web, osv-scan, build-images]` e só roda em `push` para `main`. Com `osv-scan` falho, ele **não roda**. `promote-release` depende de `publish-candidates` e também não roda.
- Resultado: **enquanto os avisos estiverem abertos, o CI não publica imagem candidata, não promove release e não declara o conjunto dos 4 digests** que o deploy usa (`docs/operacao/deploy.md`). O job `build-images` não depende do `osv-scan` e continua construindo e varrendo as imagens.

Esta ADR **não desbloqueia** esse caminho: o aceite do risco não muda o gate. Liberar a publicação com os avisos abertos exige uma decisão separada do humano sobre o scanner ou o CI, que fica fora desta ADR e fora do escopo da T-046.

### Gatilho de revisão

Gera tarefa ou ADR nova; basta um destes:

- **versão corrigida elegível**: sai versão de `orjson` ou de `diskcache` que o OSV registre como corrigida (ou versão do `ragas` que deixe de puxar o pacote afetado) e ela completa a carência de 7 dias da ADR-0007. A atualização do lockfile então segue o rito normal da tarefa, com permissão do humano;
- **o pacote entra numa imagem de produção**: `orjson` ou `diskcache` passa a aparecer em `uv tree --frozen --invert` sob um pacote instalado por algum Dockerfile, ou a varredura de imagem do CI o acusa;
- **pedido do humano**.

## Alternativas consideradas

| Opção | Por que não |
| --- | --- |
| Suprimir os avisos no OSV-Scanner (`osv-scanner.toml`, `IgnoredVulns`) | contra a decisão humana; esconderia uma versão corrigida quando ela sair |
| Tirar o `uv.lock` da varredura | contra a decisão humana; o lockfile também cobre todas as dependências da aplicação |
| Separar `evals/` num projeto uv com lockfile próprio, fora do workspace | os avisos continuam no lockfile novo e o CI precisaria varrê-lo também; muda a estrutura do workspace (ADR-0007) sem decisão do humano; não corrige nada |
| Remover ou trocar o RAGAS | o humano declarou as dependências obrigatórias; contraria a ADR-0006 e a avaliação guiada |
| Aplicar patch ou fork local do `orjson`/`diskcache` | código de terceiros sem revisão externa e dependência nova sem aprovação (regra 4) |
| Bloquear tudo até haver correção upstream | sem data de correção; a avaliação guiada é obrigatória para a trilha LLM |

## Consequências

- O DEP-SUP-001 continua com a varredura de lockfiles `Falhou` na T-046, agora com o risco registrado. Qualquer afirmação de "varredura limpa" precisa citar esta ADR.
- O job `osv-scan` fica vermelho e impede `publish-candidates` e `promote-release` em `main` até sair uma correção ou o humano decidir outra coisa sobre o gate.
- A prova de ausência de `orjson` e `diskcache` nas imagens construídas segue **Não executado** e fica pendente. Quando executada, ela vira evidência desta ADR; não muda a decisão.
- Toda mudança em Dockerfile ou em `--package` das imagens precisa conferir que `training-evals` continua de fora.
- Configurar cache do RAGAS ou tracing do LangSmith/LangChain abre um caminho novo para o código afetado e precisa rever esta ADR.
- A revisão de segurança periódica confere se os gatilhos dispararam.

## Fontes

- OSV, PYSEC-2026-4403 / GHSA-8w9h-qcf8-jg86 / CVE-2026-111182. <https://osv.dev/vulnerability/PYSEC-2026-4403>; <https://github.com/advisories/GHSA-8w9h-qcf8-jg86>
- OSV, PYSEC-2026-4404 / GHSA-gxwc-9pfr-x84p / CVE-2026-111186. <https://osv.dev/vulnerability/PYSEC-2026-4404>; <https://github.com/advisories/GHSA-gxwc-9pfr-x84p>
- OSV, PYSEC-2026-4405 / GHSA-xx49-6mph-j9xm / CVE-2026-111189. <https://osv.dev/vulnerability/PYSEC-2026-4405>; <https://github.com/advisories/GHSA-xx49-6mph-j9xm>
- OSV, PYSEC-2026-4406 / GHSA-x24x-6cph-g679 / CVE-2026-120506. <https://osv.dev/vulnerability/PYSEC-2026-4406>; <https://www.cve.org/CVERecord?id=CVE-2026-120506>
- Trail of Bits, *Unpatched critical vulnerabilities in orjson* (2026-12-10). <https://blog.trailofbits.com/2026/12/10/unpatched-critical-vulnerabilities-in-orjson/>
- OSV, PYSEC-2026-2447 / GHSA-w8v5-vhqr-4h9v / CVE-2025-69872. <https://osv.dev/vulnerability/PYSEC-2026-2447>; <https://github.com/advisories/GHSA-w8v5-vhqr-4h9v>; <https://nvd.nist.gov/vuln/detail/CVE-2025-69872>
- PyPI (versões e datas consultadas em 2026-12-11): <https://pypi.org/project/orjson/>; <https://pypi.org/project/diskcache/>; <https://pypi.org/project/ragas/>
- Repositórios: <https://github.com/ijl/orjson>; <https://github.com/grantjenks/python-diskcache>
- OSV-Scanner, configuração e supressão de vulnerabilidades (o que esta ADR decide não usar). <https://google.github.io/osv-scanner/configuration/>
- Evidências do projeto: `governanca/mudancas/2026-12-01-deploy-producao/evidencias/T-046/relatorio-osv-lockfiles-r4.md`, `osv-scan-lockfiles-r4.txt` e `analise-osv-lockfiles.md`.
