"""Diagnóstico T-028 offline: worker e barreiras reais, modelos externos dublês."""
import json
from pathlib import Path

from sqlalchemy import text
from training_contracts.agentes import Classification, SearchPlan
from training_contracts.comum import Intent, RetrievalMode
from training_ingestion.indexing import IndexingPipeline, QdrantIndex
from training_ingestion.retrieval.eligibility import SafeRetriever
from training_llm import ModelSettings
from training_retrieval import RetrievalScope, RetrievalService

from test_worker_documentos import ExternalModels, product, create_request, execute, assert_terminal
from run_worker_real import CONTENT

EVIDENCE = Path('governanca/mudancas/2026-11-30-apps-worker-upload/evidencias/T-028')
MESSAGE = 'Crie um flashcard sobre a função da membrana celular.'
QUERIES = ['Qual é a função da membrana celular?', MESSAGE,
           'membrana celular bicamada de fosfolipídios barreira seletiva transporte sinais']


class OfflineEmbeddingJudge(ExternalModels):
    def embed_query(self, value):
        return [1.0] + [0.0]*3071


class ControlledReranker:
    cutoff = 0.48544316837251245

    def __init__(self, value):
        self.value = value

    def score(self, queries, chunks):
        return [self.value] * len(chunks)


def test_T028_worker_chunk_authorized_and_reranker_isolates_empty_context(database, isolated_index, product, qdrant_url, tmp_path):
    request_id, job_id = create_request(database, data=CONTENT, filename='membrana.md')
    execute(product, request_id, job_id)
    row = assert_terminal(database, request_id, 'pronto', data=CONTENT)
    version = row['document_version_id']
    client, collection = isolated_index
    settings = ModelSettings(qdrant_url=qdrant_url)
    processor = IndexingPipeline(OfflineEmbeddingJudge(settings), QdrantIndex(client, settings))
    safe = SafeRetriever(database, processor)
    found = safe.search('owner-a', QUERIES[0])
    assert len(found) == 1 and found[0].document_version_id == version
    assert safe.search('owner-b', QUERIES[0]) == []
    chunk = found[0]
    points = client.retrieve(collection, [processor.index.point_id(chunk.chunk_id)], with_payload=True)
    with database.connect() as conn:
        state = dict(conn.execute(text('SELECT phase,error_code FROM ingestion_reservation WHERE document_version_id=:v'), {'v': version}).mappings().one())
        decision = dict(conn.execute(text('SELECT decision_event_id,revision,allowed FROM effective_chunk_decision WHERE chunk_id=:c'), {'c': chunk.chunk_id}).mappings().one())
        receipt = dict(conn.execute(text('SELECT decision_event_id,decision_revision,input_id FROM index_ack WHERE chunk_id=:c'), {'c': chunk.chunk_id}).mappings().one())
    assert state['phase'] == 'ready' and state['error_code'] is None
    assert decision['allowed'] is True
    assert decision['decision_event_id'] == receipt['decision_event_id'] == points[0].payload['decision_event_id']
    assert decision['revision'] == receipt['decision_revision'] == points[0].payload['decision_revision']
    assert receipt['input_id']
    classification = Classification(intencao=Intent.GERAR_FLASHCARDS, modo=RetrievalMode.CONSULTA)
    plan = SearchPlan(objetivos=['Compreender a função da membrana celular'], bloom_level='compreender', consultas=[QUERIES[0]])
    results = {}
    for label, score in [('acima', .9), ('igual', ControlledReranker.cutoff), ('abaixo', .1)]:
        service = RetrievalService(database, processor.index, processor.model_client,
            ControlledReranker(score), chat_turn_id='offline-'+label)
        result = service.retrieve('owner-a', plan, classification, RetrievalScope((version,)), 1)
        results[label] = dict(contexto=result.context is not None, candidatos=len(result.run.candidates),
                             selecionados=len(result.chunks), score=score, cutoff=result.run.cutoff)
        assert len(result.run.candidates) == 1
        assert (result.context is not None) is (label == 'acima')
    # Cobertura é percurso canônico: o mesmo material não depende de relevância
    # temática nem do cutoff. Sem substituir a lógica de recuperação/escopo.
    coverage = RetrievalService(database, processor.index, processor.model_client,
        ControlledReranker(.1), chat_turn_id='offline-cobertura').retrieve(
            'owner-a', plan, Classification(intencao=Intent.GERAR_FLASHCARDS,
            modo=RetrievalMode.COBERTURA), RetrievalScope((version,)), 1)
    assert coverage.context is not None and len(coverage.chunks) == 1
    assert coverage.run.cutoff is None
    results['cobertura'] = dict(contexto=True, candidatos=len(coverage.run.candidates),
                              selecionados=1, cutoff=None)
    payload = dict(status='Passou', rede_modelos=False, documento_bytes=len(CONTENT),
        mensagem=MESSAGE, versao=version, chunk=chunk.chunk_id, texto_canonico=chunk.text,
        reserva=state, decisao=decision, recibo=receipt, safe_retriever_mesmo_dono=len(found),
        safe_retriever_outro_dono=0, resultados=results,
        limite='Queries/flags montadas offline; não se afirma recuperar o plano histórico descartado')
    (tmp_path/'diagnostico-chat-offline.json').write_text(json.dumps(payload, ensure_ascii=False, indent=2)+'\n')
