Revisor: subagente `security-reviewer` (papel `seguranca-llm`), somente leitura, HEAD 003855a, 2026-12-02.

**Veredito: Passou.** N-M1, N-B1 e N-B2 estão corrigidos no HEAD atual e não achei regressão nova nesse escopo. Revisei só esses três achados e a nova validação de nome de coleção. Foi tudo só leitura: não li `.env`, não executei nada e não editei nada.

| Achado | Status | Evidência (arquivo:linha) |
|---|---|---|
| **N-M1** instalação do estágio `models` | **Passou** | Detalhes abaixo. |
| **N-B1** `PGPASSWORD` fora da linha de comando | **Passou** | Detalhes abaixo. |
| **N-B2** falha fechada ao apagar volumes | **Passou** | Detalhes abaixo. |
| Validação de coleção (backup e restauração) | **Passou** | Detalhes abaixo. |

**N-M1, instalação do estágio `models`**
- A instalação usa `--require-hashes --no-deps -r models-requirements.txt` na api (`apps/api/Dockerfile:14, 18-21`) e no worker (`apps/worker/Dockerfile:15, 19-25`).
- Todas as entradas dos dois arquivos de requisitos têm hash, e nenhum deles traz opção de índice (`--index-url`, `--extra-index-url` etc.).
- As versões diretas batem com o `uv.lock`. Conferi uma amostra de hashes: os do `huggingface-hub==1.33.0` (`apps/api/models-requirements.txt:50-52`) aparecem no `uv.lock:1245, 1247`, com upload em 2026-09-24, dentro da carência.
- Torch e torchvision usam `+cpu` com hash (`apps/worker/models-requirements.txt:722-727, 739-742`).
- `unsafe-best-match` saiu. Ficou `unsafe-first-match`, com o índice da PyTorch como `--index` e o PyPI como `--default-index` (`apps/worker/Dockerfile:22-24`). Com hash obrigatório, um pacote que viesse do índice errado só faria o build falhar; não entra código diferente na imagem.
- Com `--no-deps`, se faltar alguma dependência, o build falha.

**N-B1, `PGPASSWORD` fora da linha de comando**
- `infra/backup/restaurar-host.sh:93-99` faz `export PGPASSWORD`, passa só `-e PGPASSWORD`, sem valor, e depois dá `unset`.
- O `trap` também faz `unset` ao sair.
- Na linha de comando sobra só o nome do usuário (`PGUSER`), que não é segredo.

**N-B2, falha fechada ao apagar volumes**
- `restaurar-host.sh:68-78`: o `docker volume rm` não tem mais `|| true`, então qualquer erro para o script (`set -e`).
- Depois da remoção, `docker volume inspect` confere o volume de novo. Se ele ainda existir, o script sai com erro antes do `up` e antes de mexer no Qdrant.

**Validação de coleção (backup e restauração)**
- A mesma função está em `backup.sh:55-66` e `restaurar.sh:52-63`:
  - recusa nome vazio, `..`, `/` e `\`;
  - exige `^[A-Za-z0-9][A-Za-z0-9_.@-]*$`, o que recusa controles, espaço, `;`, `,` e `-` no início. Isso também protege o `curl -F "snapshot=@..."` (`restaurar.sh:115`).
- Os nomes são lidos uma linha por vez com `while IFS= read -r` (`backup.sh:90-128`, `restaurar.sh:91-98, 110-120`). Um `\n` vindo do manifesto vira duas linhas, e cada uma passa pela validação e pela conferência de hash separadamente.
- Os nomes de coleção e de snapshot vão codificados com `jq '@uri'` em todas as URLs (`backup.sh:96, 101, 42, 120`, `restaurar.sh:111, 117`).
- O `pipefail` cobre a escrita da lista de coleções (`backup.sh:85`, `restaurar.sh:90`).
- Nenhum comando dentro dos laços lê a entrada padrão: `curl` sem `-d @-`, `age` e `sha256sum` com arquivo como argumento, `jq -n`. Então a leitura da lista não é consumida por engano.

**Observação (não é achado):** o `trap 'unset PGPASSWORD'` em `restaurar-host.sh:94` só tem efeito dentro do próprio processo do script. Não causa nenhum problema.