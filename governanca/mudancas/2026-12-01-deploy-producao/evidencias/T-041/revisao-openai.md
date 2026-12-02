# Revisão OpenAI — T-041

Data: 2026-12-02. Autor: google; revisor: openai. Snapshot: `43ba73830b4cada68a95dceebcb4b27f4217409b`.

**Veredito: reprovada por lacuna na prova de confidencialidade dos logs.** A configuração de memória, o isolamento e o provisionamento de projeto/chaves estão coerentes. Não é aceite G4 nem conclusão integral de DEP-OBS-001; exportação/máscara de traces pertence à T-040.

## Achados

### R1 — P2 — A prova não verifica logs e a evidência R1 contém credenciais efêmeras codificadas

Referências: `infra/tests/test_dep_obs_langfuse.py:123`, `:299`, `:313`, `:320`; `pytest-focal-r1.txt:172` nesta pasta.

O teste verifica ausência de três segredos somente nas mensagens de erro de `compose config` quando faltam variáveis. Não lê nem examina os logs dos seis serviços após o provisionamento. Portanto, as evidências existentes não sustentam a afirmação de que a senha inicial e as chaves não ficam nos logs do Langfuse.

Há também um vazamento concreto no artefato de falha: a representação de `CompletedProcess` gravada pelo pytest contém `LF_AUTH_B64` com o par público/privado completo, reversível de base64. São credenciais aleatórias do ambiente descartável de teste, não evidência de comprometimento de produção; seu valor não é reproduzido neste parecer. O caminho atual continua colocando esse material nos argumentos de subprocesso e permite a mesma exposição em falhas/timeouts.

Correção necessária: testar a ausência dos valores-canário da senha e das chaves nos logs reais dos serviços e nas saídas de inicialização, antes do teardown, sem imprimir os canários ao falhar; retirar a credencial dos argumentos da sonda (ela já pode ler as variáveis de inicialização dentro do contêiner); impedir sua reprodução pelos diagnósticos do pytest. Sanitizar a cópia da evidência R1 preservando o erro histórico e documentando a sanitização. Não é necessário usar credenciais reais nem remover a falha histórica.

### R2 — P2 — A existência do usuário não demonstra a configuração da senha nem o papel administrador

Referências: `infra/tests/test_dep_obs_langfuse.py:332`; `docs/operacao/deploy.md:153`.

A consulta SQL só confere organização, nome e e-mail de um membro. Não confere o papel de administrador nem autentica com `LANGFUSE_INIT_USER_PASSWORD`; a sonda HTTP usa chaves do projeto, não a senha. Logo, a alegação de usuário administrador com a senha fornecida é mais ampla que o comprovado. Complementar com verificação do papel e autenticação real (incluindo rejeição de senha incorreta), ou prova equivalente do hash com o mecanismo real, sem registrar senha/hash. Este complemento não invalida a prova existente de projeto e chaves.

## Conferências

| Item | Status | Resultado |
| --- | --- | --- |
| Governança inicial | Passou | `uv run validar-governanca`: 10 mudanças, 41 tarefas, 65 requisitos. |
| Casos e hashes | Passou | SHA-256 do teste `649cc7937c94127c3cfd8c73cf173c0b159e78c7ab72d7042a86eaf06de4038a`; conftest `5c2f28e1f6218cd10781c7e8ad8f23d1fb361784cd6d2fe5782c11ad8683a58e`, iguais aos registrados. Li a autorização da alteração sintética no conftest. |
| Configuração e memória | Passou | Dois testes sem marca stack executados nesta revisão: 2 passaram, 1 desmarcado, em 1,32 s; somente `compose config`, sem iniciar containers. Nove avisos de limpeza de diretórios temporários antigos, sem falha dos testes. |
| Limites e heap | Passou | Web: 3072 MiB / old-space 2048 MiB; worker: 2048 / 1536 MiB; margens respectivas de 1024 e 512 MiB para outras alocações. Coerentes com os picos observados, sem tratar old-space como limite de toda a memória do processo. |
| Medições preservadas | Passou | Recalculados os máximos dos JSONL: web 41,74% (R1) e 40,48% (R2); worker 23,61% e 22,69%; ClickHouse 16,43% e 6,55%. Cada captura tem 44 registros, cobrindo 28/29 s. São amostras de inicialização/ociosidade, não ensaio de carga nem p95 de produção. |
| Soma na VM de 32 GiB | Passou | Básica contínua 13,75 + Langfuse 11 = 24,75 GiB; folga aritmética 7,25 GiB. `migrate` e `backup`, transitórios de 0,5 GiB cada, deixariam 6,25 GiB se simultâneos. A ADR-0019 continua compatível; o runbook registra o orçamento atualizado e o limite da conclusão para baixo volume. |
| Inicialização obrigatória | Passou | Nove campos headless com `${VAR:?}`, incluindo mapeamento das mesmas chaves usadas pela aplicação. Senha/chaves sem valor no exemplo; valores sintéticos ficam em testes/evidências de testes. Sem segredo de produção identificado nos arquivos revisados. |
| Sem porta pública | Passou | Nenhum dos seis serviços tem `ports`; rede `observability` interna. Overlay não publica portas. |
| Saúde sem reinício e projeto/chaves | Passou | Pela inspeção do teste e da prova R2 existente: `up --wait`, seis running/healthy, RestartCount zero e OOMKilled false; GET de projetos autenticado com as chaves recém-geradas, ID/nome conferidos; organização e membro confirmados no banco. R1 falha por conexão da sonda e está preservada. |
| Confidencialidade de logs | Falhou | R1 acima: ausência de verificação dos logs dos serviços e credencial efêmera reversível no diagnóstico histórico. |
| Senha e papel do usuário inicial | Não executado | R2 acima: nenhum caso autentica a senha nem confere papel administrador. |
| Reexecução com containers nesta revisão | Não executado | Não autorizada neste despacho; avaliação operacional baseada nos artefatos existentes, sem nova subida. |

Li AGENTS.md, progresso, pipeline, papel, tarefa, delta DEP-OBS-001, todos os artefatos desta pasta, ambos os Composes, exemplo de ambiente, runbook §3.2/§4.5 e ADR-0019. Nenhum arquivo de aplicação, configuração ou tarefa foi alterado; somente este parecer foi criado. Ajustes de casos aprovados e novas provas devem ser encaminhados ao coordenador conforme a governança.
