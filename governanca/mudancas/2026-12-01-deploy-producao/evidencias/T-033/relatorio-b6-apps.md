# T-033 B6 — chave opcional do Qdrant nas aplicações

Status: **Passou** no recorte implementado e provado, pendente de revisão independente. Detalhamento completo, decisões, snapshot e comandos em `../T-039/relatorio.md`.

ModelSettings lê QDRANT_API_KEY de ambiente/.env, repr=False, default None. A chave chega a IndexingPipeline.from_env, ChatRuntime e ingest_child, preservando o caminho sem variável. Teste novo: packages/ingestion/tests/test_qdrant_key_b6.py; composição com Qdrant descartável real, passagem da chave e ausência em repr/log; teste do header com dublê apenas do transporte HTTP. Sem dependência nova ou commit.

Histórico preservado: pytest-b6-apps.txt falhou no setup (1 passou/6 erros, segredo CSRF não fornecido). Complementar autorizada com segredo sintético: pytest-b6-apps-r2.txt, 6 passaram/1 desmarcado. Os quatro casos B6 foram exercitados junto da focal T-039: observação do header passou na r2; dois casos de composição falharam porque QdrantLocal não mantém os índices exigidos, foram ajustados para Qdrant Docker real e passaram na última complementar T-039/pytest-r3.txt. Nenhuma asserção foi abrandada ou caso congelado alterado; não se declara nova suíte integral verde.

A prova única T-039/real também percorreu API e worker reais até pronto e chat ok com fonte da versão, em servidor descartável sem autenticação, comprovando compatibilidade quando a variável não existe. Não é apresentada como prova de um deploy Qdrant autenticado. O envio de api-key é verificado pelo cliente real no teste de transporte.
