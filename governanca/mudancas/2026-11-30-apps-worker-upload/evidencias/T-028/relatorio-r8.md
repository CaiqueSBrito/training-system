# T-028 — R8: ordem dos limites da ingestão

Executor: openai / rag-backend. Achado: R7-2 da revisão seguranca-llm R7. Sem commit, sem chamadas reais a modelos, sem alteração dos quatro casos congelados.

## Implementação

`WorkerSettings.__post_init__` passa a exigir `cpu_seconds < wall_seconds < LEASE_SECONDS`, reutilizando a constante da ingestão (900 s), sem copiar o valor para o produto. CPU igual ou superior ao prazo gera ValueError com os nomes WORKER_CPU_SECONDS e WORKER_WALL_SECONDS. Prazo igual ou superior à lease gera ValueError com WORKER_WALL_SECONDS, lease e seu valor. Defaults e demais limites não foram alterados; nenhuma alteração em ingestion/contracts/Dockerfiles.

Os 12 casos novos de `test_worker_r8_config_limites.py` foram escritos antes da implementação e cobrem defaults, fronteiras válidas (1 < 2 e 898 < 899), rejeição de igualdade/inversão por construtor, rejeição por ambiente/arquivo e precedência de ambiente válido sobre arquivo válido. A configuração congelada continua válida: usa CPU=300, wall=600 e lease=900; seus overrides tratam apenas concorrência e limites DOCX. Seus 14 casos passaram.

## Provas, com status exato

| Verificação | Status | Evidência |
| --- | --- | --- |
| Focal inicial única | Falhou | pytest-r8.txt: 5 failed, 57 passed in 71.49s; exit 1 |
| Causa dos cinco casos novos falhos | Falhou | Pré-condição da fixture ausente: APP_POSTGRES_DB/USER/PASSWORD não são carregados do .env ao usar arquivo temporário. Falha antes da validação de limites; asserções foram preservadas |
| Complemento autorizado, só cinco casos | Passou | pytest-r8-env-r2.txt: 5 passed, 7 deselected in 0.03s; exit 0 |
| Configuração congelada e cenários reais R4/R7 | Passou | Passaram na focal inicial, inclusive os ramos de timeout, CPU, memória e término; não foram repetidos após a correção restrita à fixture nova |
| Quatro congelados | Passou | casos-intactos-r8.txt idêntico aos quatro hashes de casos-intactos-r7.txt, inclusive test_worker_config.py |
| Governança | Passou | validador-r8.txt: governança OK, 10 mudanças, 38 tarefas, 48 requisitos |
| Suíte focal completa após ajuste da fixture | Não executado | Coordenação autorizou somente o complemento dos cinco casos; não se declara uma suíte inteira verde no snapshot final |
| Build/lint/formatters/chamadas reais/commit | Não executado | Fora do escopo / sem autorização de commit |

Focal inicial:

```sh
GEMINI_API_KEY='' OPENROUTER_API_KEY='' HF_HUB_OFFLINE=1 uv run pytest apps/worker/tests/test_worker_config.py apps/worker/tests/test_worker_r8_config_limites.py apps/worker/tests/test_worker_security_r4.py apps/worker/tests/test_worker_r7_semantica_limites.py -q
```

Complemento único autorizado:

```sh
GEMINI_API_KEY='' OPENROUTER_API_KEY='' HF_HUB_OFFLINE=1 uv run pytest apps/worker/tests/test_worker_r8_config_limites.py -k 'environment_cannot_bypass_order or env_file_cannot_bypass_order or valid_env_overrides_valid_file' -q
```

A fixture nova agora fornece valores locais de configuração APP_POSTGRES_DB/USER/PASSWORD; esses cinco casos não abrem conexão com banco. Nenhuma asserção foi abrandada nem produto modificado entre as execuções. A saída original permanece intacta. Os cenários R4/R7 usam filhos reais e os recursos descartáveis das fixtures existentes, sem derrubar infraestrutura compartilhada.

## Autorizações e diff dos parâmetros não congelados

A nova regra tornava inválidas as combinações anteriores dos testes R4/R7. Após consulta, a coordenação autorizou por delegação humana ajustar somente seus parâmetros e incluí-los na focal única (mensagem `msg_fcdaa9f33897`). O caso wall de baixo nível agora usa CPU=4 < wall=5, com sleep de 30/60 s; não se converteu em teste de CPU. Os casos de CPU continuam com CPU=1, memória/FSIZE mantêm os tetos, e nenhuma asserção foi alterada. O caso de timeout posterior ao parse mantém wall=12, com CPU=11; demais casos usam CPU=59 < wall=60.

Após a falha de fixture, a mensagem `msg_95198ed86c98` autorizou corrigir só a fixture e executar uma única focal dos cinco casos, preservando a primeira falha. Ambas as decisões e as evidências são registradas sem atribuir aprovação individual ao humano.

```diff
diff --git a/apps/worker/tests/test_worker_r7_semantica_limites.py b/apps/worker/tests/test_worker_r7_semantica_limites.py
index 7029ef1..cf3dab8 100644
--- a/apps/worker/tests/test_worker_r7_semantica_limites.py
+++ b/apps/worker/tests/test_worker_r7_semantica_limites.py
@@ -45,9 +45,9 @@ def probe(kind, filename):
 
 @pytest.mark.parametrize('kind', ['wall', 'memory', 'cpu', 'file', 'death', 'empty', 'ipc', 'parse'])
 def test_R7_real_child_distinguishes_budget_from_content(tmp_path, kind):
-    settings = WorkerSettings(database_url='unused', wall_seconds=1 if kind == 'wall' else 30,
+    settings = WorkerSettings(database_url='unused', wall_seconds=5 if kind == 'wall' else 30,
         memory_bytes=64*1024**2 if kind == 'memory' else 4*1024**3,
-        cpu_seconds=1 if kind == 'cpu' else 30,
+        cpu_seconds=1 if kind == 'cpu' else (4 if kind == 'wall' else 29),
         file_bytes=128 if kind == 'file' else 20*1024**2)
     with pytest.raises(Exception) as raised:
         run_bounded('test_worker_r7_semantica_limites:probe', (kind, str(tmp_path/'large')), settings)
@@ -91,7 +91,7 @@ def budget_app(database, product, monkeypatch, tmp_path, kind):
     monkeypatch.setenv('R7_OUTPUT', str(tmp_path/'large'))
     settings = WorkerSettings(database_url=database.url, env_file='/nonexistent-t028.env',
         tmpdir=str(tmp_path/'worker'), wall_seconds=12 if kind == 'wall' else 60,
-        cpu_seconds=1 if kind == 'cpu' else 300,
+        cpu_seconds=1 if kind == 'cpu' else (11 if kind == 'wall' else 59),
         file_bytes=128 if kind == 'file' else 20*1024**2)
     return create_worker_app(settings, engine=database)
 
diff --git a/apps/worker/tests/test_worker_security_r4.py b/apps/worker/tests/test_worker_security_r4.py
index 5ee9006..5ab7294 100644
--- a/apps/worker/tests/test_worker_security_r4.py
+++ b/apps/worker/tests/test_worker_security_r4.py
@@ -74,9 +74,9 @@ def test_R4_attempt_fencing_and_content_repr(database, product):
 def test_R4_resource_limits_remain_enforced(database, isolated_index, product, tmp_path, kind):
     from training_worker.isolation import run_bounded, ResourceRejected
     settings = WorkerSettings(database_url=database.url, tmpdir=str(tmp_path/'worker'),
-        wall_seconds=1 if kind == 'wall' else 10,
+        wall_seconds=5 if kind == 'wall' else 10,
         memory_bytes=64*1024*1024 if kind == 'memory' else 4*1024**3,
-        cpu_seconds=1 if kind == 'cpu' else 30,
+        cpu_seconds=1 if kind == 'cpu' else (4 if kind == 'wall' else 9),
         file_bytes=128 if kind == 'file' else 20*1024**2)
     with pytest.raises(ResourceRejected):
         run_bounded('test_worker_security_r4:resource_probe', (kind, str(tmp_path/'large')), settings)
```

SHA256 do arquivo novo final: `93f450a0752eec7f28b30f0b7e42b3f6b241e7304417d564245fb7e36338bd45`.

Arquivos de produto: `apps/worker/src/training_worker/config.py`. Testes: arquivo R8 novo e somente parâmetros nos dois arquivos acima. Evidências novas: pytest-r8.txt, pytest-r8-env-r2.txt, casos-intactos-r8.txt, validador-r8.txt e este relatório. Permanecem pendentes revisão independente e registro de aceite pela coordenação; não há nova falha de produto demonstrada nesta rodada.
