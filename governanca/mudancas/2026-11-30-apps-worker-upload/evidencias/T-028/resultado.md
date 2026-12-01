# T-028 — fase 1 entregue para o G3

- Esqueleto/workspace e instalação: **Passou**. pyproject novo e __init__ apenas
  documental; lock sem atualização de versões existentes. `ambiente.txt` registra
  dependências e datas de publicação; carência de sete dias preservada.
- Casos: **Falhou** (esperado antes da construção). Execução única de
  `uv run pytest apps/worker/tests packages/lineage/tests/test_worker_migrations_t028.py -q --tb=short`,
  exit 1, 62 casos: 32 failed e 30 errors, em 7,97 s de pytest (9,53 s total).
  Saída integral em `g3-falhando.txt`; SHA-256 de quatro arquivos de testes,
  incluindo conftest/fixtures e runner dentro do teste, em `g3-casos.txt`.
- Causas verificadas: 13 falhas por training_worker.config ausente, uma falha de
  startup também por config ausente, 30 erros de fixture por training_worker.app
  ausente, uma falha de head ainda 0006 em vez de 0008 e 17 falhas por revisão
  explícita 0007/0008 ainda inexistente. Nenhuma falha de infraestrutura nem erro
  de coleta/sintaxe. Os corpos de cenário ainda não rodaram além desses pontos;
  não há alegação de comportamento de produto validado.
- Postgres real: bancos descartáveis criados e migrados até 0006; Qdrant real:
  container descartável iniciou e respondeu readyz. Recursos próprios removidos
  ao final; `limpeza.txt`. Infra compartilhada preservada.
- Governança: **Passou**, 8 mudanças, 29 tarefas, 28 requisitos na spec viva.
- Interface e matriz de DOC-ARM-001, WRK-JOB-001, WRK-ING-001, WRK-REC-001 e
  DOC-ENV-003 em `interface.md`; contém nomes públicos e concretização das
  assinaturas locais do worker que o design não nomeava.
- G3 humano: **Não executado**; aguarda aprovação dos arquivos/hashes. Produto,
  migrações, comando training-worker e nova dependência declarada em lineage:
  **Não executado**, aguardando G3. Nenhum frontmatter, contrato, ingestão,
  migração 0001–0006 ou caso congelado foi alterado; nenhum commit foi feito.

Observação para a fase de construção: o caso congelado
`packages/lineage/tests/test_auth_migration.py::test_auth_head_is_0006_and_occupied_downgrade_preserves_data`
exige head global 0006. Uma nova head 0008 conflita com essa asserção histórica;
o arquivo foi preservado e não foi executado nesta fase. O orquestrador deverá
tratar essa incompatibilidade com o humano antes de alterar casos já aprovados.

A prova do escopo de chat usa a função real versions da T-025 e os payloads reais
com owner/versão; a prova HTTP completa (cadastro/envio/worker/chat/fontes) pertence
à T-029 e está **Não executado** nesta entrega.
