"""T-028: tabela de decisões do adaptador, antes da implementação."""
import pytest
import psycopg
from sqlalchemy.exc import OperationalError
from training_ingestion import IngestionError
from training_ingestion.protocol import IngestionStageError, IngestionBusy, IngestionLeaseLost


@pytest.mark.parametrize('exc,state,reason,retry', [
    (IngestionBusy(), None, None, True),
    (IngestionLeaseLost(), None, None, True),
    (TimeoutError(), None, None, True),
    (OSError(), 'falhou', 'erro_interno', False),
    (psycopg.OperationalError(), None, None, True),
    (OperationalError('sql', {}, RuntimeError()), None, None, True),
    (PermissionError(), 'falhou', 'erro_interno', False),
    (RuntimeError('private'), 'falhou', 'erro_interno', False),
    (IngestionStageError('internal', retryable=False), 'falhou', 'erro_interno', False),
    (IngestionStageError('provider'), None, None, True),
    (IngestionStageError('timeout'), None, None, True),
    (IngestionStageError('storage'), None, None, True),
    (IngestionStageError('provider', retryable=False), 'falhou', 'erro_interno', False),
    *[(IngestionStageError(code), 'falhou', 'erro_interno', False) for code in
      ('configuration','invalid_output','conflict','legacy_insufficient','stale_generation','index_divergent')],
    (IngestionStageError('invalid_output', retryable=True), None, None, True),
    (IngestionError('formato_nao_suportado: private'), 'recusado', 'formato_nao_suportado', False),
    (IngestionError('arquivo_vazio'), 'recusado', 'arquivo_vazio', False),
    (IngestionError('falha_no_parse: private'), 'recusado', 'arquivo_invalido', False),
    (IngestionError('documento_sem_texto'), 'recusado', 'documento_sem_texto', False),
    (IngestionError('tabela_excede_teto'), 'recusado', 'conteudo_nao_suportado', False),
    (IngestionError('teto_menor_que_codepoint'), 'recusado', 'conteudo_nao_suportado', False),
    (IngestionError('dono_invalido'), 'falhou', 'erro_interno', False),
    (IngestionError('tamanho_excedido'), 'falhou', 'erro_interno', False),
    (IngestionError('unrecognized'), 'falhou', 'erro_interno', False),
])
def test_T028_worker_failure_table(exc, state, reason, retry):
    from training_worker.jobs import classificar_falha
    decision = classificar_falha(exc)
    assert decision.state == state
    assert decision.reason == reason
    assert decision.retryable is retry
    assert 'private' not in decision.category

# Reutiliza fixtures G3 sem alterar o arquivo congelado; dublê só da API externa.
from test_worker_documentos import product, create_request, execute, assert_terminal


def test_T028_internal_is_persisted_without_repeating(database, isolated_index, product, monkeypatch):
    from sqlalchemy import text
    monkeypatch.setenv('T028_MODEL_FAILURE', 'bug')
    request_id, job_id = create_request(database)
    execute(product, request_id, job_id)
    assert_terminal(database, request_id, 'falhou', 'erro_interno')
    with database.connect() as conn:
        reservation = conn.execute(text('SELECT phase,error_code FROM ingestion_reservation')).one()
        assert reservation.phase == 'failed' and reservation.error_code == 'internal'
        assert conn.scalar(text('SELECT error_code FROM reconciliation_job ORDER BY created_at DESC LIMIT 1')) == 'internal'
