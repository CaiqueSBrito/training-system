# T-028 — prova real r5, execução única

Executor: openai / rag-backend. Autorização: dispatch `ctx_5c8d5a8eac10`, após sonda HTTP 200 do coordenador. Base `171ed6cb2bc4d023df21ddec44f60eb58f118b4f`. Sem alteração de produto, roteiro, modelos, prompts ou limites. Sem commit.

| Verificação | Status | Evidência |
| --- | --- | --- |
| Execução única no mesmo roteiro | Passou | Um upload, um worker, um chat; sem retry nem dublê; manifesto e real-r5-execucao.txt |
| API real/autenticação/upload | Passou | Cadastro 201, login 200, upload 202; HTTPS loopback verificado, cookie Secure e CSRF reais |
| Ingestão pelo worker | Passou | Filho spawn e limites padrão; pedido pronto; job succeeded, attempts=1, requeues=0, bytes removidos |
| Índice e autorização | Passou | Um chunk e um ponto; versão no escopo do mesmo dono, decisão efetiva allowed com ack correspondente e reserva ready |
| Chat E2/E3 | Passou | Juiz de entrada aceitou a mensagem; classificador escolheu gerar_flashcards/cobertura, em chat-registros.json |
| Chat E4 e conclusão com fontes | Bloqueado | Gemini HTTP 503, provider_code UNAVAILABLE em E4; chat_status erro, zero citações/fontes. Diagnóstico e stderr preservam código e etapa |
| Consultas e recuperação | Não executado | Plano E4 não concluiu; consultas.json=[] e plano/recuperacao null, sem fabricar dados |
| OpenRouter/402 | Não executado | E10 não alcançada; nenhum HTTP 402 observado nesta prova |
| Limpeza | Passou | API parada; temporários/TLS, banco e container Qdrant exclusivos removidos; sem derrubar infraestrutura compartilhada |
| Real-r4 preservada | Passou | Todos os hashes antes/depois idênticos, registrados em verificacao.json; prova anterior mantém o 503 de E2 |
| Sigilo | Passou | Chaves lidas do .env sem impressão; captura com redação; verificação local sem valores sensíveis nos artefatos |
| Governança inicial | Passou | uv run validar-governanca: 10 mudanças, 38 tarefas, 48 requisitos |
| Outra prova/pytest/build/lint/commit | Não executado | Fora deste despacho, limitado a uma prova real |

O manifesto original mantém `status=Falhou` e a execução retorna exit 1 porque o critério funcional do chat com fontes não foi alcançado. `verificacao.json` registra o bloqueio externo comprovado, sem transformar a execução integral em Passou. A sonda prévia bem-sucedida não garante disponibilidade das chamadas seguintes: nesta execução E2/E3 passaram, mas E4 recebeu 503.

Comando executado **uma única vez**, com saída stdout/stderr em `../real-r5-execucao.txt`:

```sh
uv run python governanca/mudancas/2026-11-30-apps-worker-upload/evidencias/T-028/roteiro-real-r4.py --output-dir governanca/mudancas/2026-11-30-apps-worker-upload/evidencias/T-028/real-r5
```

Roteiro SHA256 `fdb4b0a2bd5f0dc1928d11324a5bc8e76d2aac74e99dc7f20c3fb5c4480bd528` (igual à real-r4). Os nomes dos recursos preservam o prefixo r4 do roteiro, com UUID novo exclusivo, sem reutilizar recursos antigos. Documento de quatro parágrafos sobre membrana celular, sem dados pessoais, e solicitação de um flashcard em cobertura permanecem os mesmos. Langfuse desligado; prompts offline versionados; reranker e modelos originais preservados.

Run `b9a3e53584f64bc6a01e9da393586e18`; pedido `2e739e73-9886-4f37-8c6c-4a51b6789509`; versão `a8dd437f-24c7-4a8a-8280-b38c649711a4`; turno `2d23f65daf734e02b65c77994a314484`. Worker exit 0; chat exit 1. Os limites usados estão integralmente no manifesto (CPU 300 < prazo 600 < lease 900).

WRK-ING-001 permanece sem a prova final do chat com fontes, por indisponibilidade externa em E4. Não há evidência de falha de autorização nem de crédito OpenRouter nesta rodada. Nenhuma nova chamada será feita sem outra decisão da coordenação. A mensagem B6 da T-033 foi recebida durante esta execução e ficou para depois do encerramento/reporte desta prova, conforme sua ordem; nenhum código B6 foi alterado neste despacho.
