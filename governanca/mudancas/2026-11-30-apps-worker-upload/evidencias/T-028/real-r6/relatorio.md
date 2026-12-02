# T-028 — real-r6 no snapshot com retry T-039

Executor: openai / rag-backend. Dispatch `ctx_f44177b048a8`. Commit observado na execução: `6fb4910b258480e9e0185491af257d1e35e70e61`. Uma execução, sem retry manual, dublê, alteração de produto/roteiro ou commit.

| Verificação | Status | Evidência |
| --- | --- | --- |
| API real com sessão/CSRF/HTTPS | Passou | Cadastro 201, login 200 e único POST /documents 202; cookie Secure e certificado efêmero verificado |
| Worker/filho e limites padrão | Passou | Worker exit 0, pedido pronto, job succeeded/attempts=1, requeues=0, bytes ausentes; limites completos no manifesto |
| Índice e autorização do mesmo dono | Passou | Um chunk/um ponto, decisão efetiva allowed e ack correspondente, reserva ready; autorizacao.json |
| WRK-ING-001, caminho final até chat com fontes | Passou | Um turno, chat ok, uma citação e fontes da versão ingerida; chat exit 0 |
| Tentativas por etapa | Passou | chat-diagnostico.json e resumo anexado a ../real-r6-execucao.txt |
| OpenRouter | Passou | E10 concluiu; nenhum 402 observado |
| Preservação real-r4 e real-r5 | Passou | Todos os hashes anteriores e posteriores idênticos, em verificacao.json; falhas 503 históricas preservadas |
| Limpeza e sigilo | Passou | API parada; TLS/temporários, banco e Qdrant exclusivos removidos; valores sensíveis do .env ausentes dos artefatos após conferência local |
| Governança inicial | Passou | uv run validar-governanca: 10 mudanças, 39 tarefas, 48 requisitos |
| Outra execução, pytest/build/lint ou commit | Não executado | Despacho limitado à prova única; nenhum produto/teste modificado |

Comando executado uma única vez, com stdout/stderr em `../real-r6-execucao.txt`:

```sh
uv run python governanca/mudancas/2026-11-30-apps-worker-upload/evidencias/T-028/roteiro-real-r4.py --output-dir governanca/mudancas/2026-11-30-apps-worker-upload/evidencias/T-028/real-r6
```

Mesmo roteiro usado na real-r5, SHA256 `fdb4b0a2bd5f0dc1928d11324a5bc8e76d2aac74e99dc7f20c3fb5c4480bd528`, sem modificação. Mesmo Markdown de quatro parágrafos sobre membrana celular (sem dados pessoais), mesmo pedido de um flashcard em cobertura, modelos e prompts preservados, Langfuse desligado. Chaves somente do .env, sem impressão. O roteiro preserva o prefixo r4 nos nomes dos recursos, com UUID exclusivo novo; não reutiliza o banco/container de provas anteriores.

Run `f41e609f17d044feaa05636fd92efcdc`; pedido `a87b8ec8-49d7-428a-9741-f9f500fea11b`; versão `10e3e410-5877-4e30-874d-ec2706900365`; dono sintético `761a8794-3c68-4d99-9f61-b49f8ef8f221`. Turno `778ff635f28d46dbb89a30326e5e355a`; trace `95d4294b600a03aa50b2a6d86918319f`. Início 2026-12-02T13:57:10Z, fim 13:58:20Z.

Tentativas de transporte registradas no chat: E3=2, E2=2, E4=1, E8 primeira chamada=1, E8 segunda chamada=1, E10=1. São oito requisições de transporte registradas em seis admissões lógicas. As duas chamadas E8 pertencem ao caminho automático de geração/reparo existente; não são retry manual da prova nem duas tentativas de transporte da mesma chamada. Não se infere qual status intermediário gerou as repetições de E2/E3 a partir da contagem; não foram capturadas mensagens brutas do provedor.

O pedido foi criado pela API, sem enqueue direto; GET autenticado confirmou pronto. O chat foi a CLI confiável training-chat, com o mesmo UUID de dono e a versão explícita, conforme roteiro da real-r5; esta prova não testa o endpoint HTTP /chat. Consultas, registros de recuperação, citações e autorização foram capturados antes da limpeza. O resultado observa este documento/turno e não afirma disponibilidade geral dos provedores ou aceite G4. Revisão e aceite seguem com a coordenação.
