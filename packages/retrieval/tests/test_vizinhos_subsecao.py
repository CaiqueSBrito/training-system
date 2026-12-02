"""RAG-REC-005: cases first; disposable PG/Qdrant, real parser and injection judge.

Only embeddings and reranking are doubled. No application service is replaced.
"""
from dataclasses import replace
from types import SimpleNamespace

import pytest
from qdrant_client import QdrantClient, models
from training_contracts.geracao import ContextChunk, NumberedContext
from training_ingestion import ChunkConfig, DoclingParser, Ingestor, count_tokens
from training_ingestion.indexing import IndexingPipeline, QdrantIndex
from training_ingestion.reconciliation import Reconciler
from training_llm import GeminiModels, ModelSettings
from training_retrieval import RetrievalService, RetrievalSettings, RetrievalScope

from test_retrieval import engine, qdrant_url, PLAN, QUERY, COVERAGE  # reusable disposable fixtures


class EmbeddingsOnly(GeminiModels):
    def embed_document(self, title, section_path, value):
        return [1.] + [0.] * 3071

    def embed_query(self, query):
        return [1.] + [0.] * 3071


class SeedScores:
    cutoff = .5

    def __init__(self, seeds):
        self.seeds = seeds

    def score(self, queries, chunks):
        return [self.seeds.get(c.chunk_id, .1) for c in chunks]


@pytest.fixture(scope='module')
def neighbors(engine, qdrant_url, tmp_path_factory):
    if not ModelSettings.from_env().api_key:
        pytest.skip('sem GEMINI_API_KEY: neighbors requer o juiz de injeção real')
    client = QdrantClient(url=qdrant_url, cloud_inference=True)
    model = EmbeddingsOnly(replace(ModelSettings.from_env(), qdrant_url=qdrant_url))
    index = QdrantIndex(client, model.settings)
    processor = IndexingPipeline(model, index)
    ingestor = Ingestor(engine, parser=DoclingParser(), processor=processor,
                        config=ChunkConfig(target_tokens=32, max_tokens=40, overlap_tokens=0))
    root = tmp_path_factory.mktemp('t038')
    versions = []
    try:
        for suffix in ('primeira', 'segunda'):
            source = root / (suffix + '.md')
            source.write_text('# Biologia\n\n## Membrana\n\n' + '\n\n'.join(
                f'A membrana celular controla a passagem de substâncias e delimita a célula no mecanismo {i}.'
                for i in range(6)) + f'\n\n## Energia\n\nA mitocôndria produz ATP na versão {suffix}.\n',
                encoding='utf-8')
            result = ingestor.ingest(source, 'neighbors-owner')
            assert Reconciler(engine, processor).reconcile_version(
                'neighbors-owner', result.version.document_version_id)['state'] == 'complete'
            versions.append(result)
        ordered = sorted(versions[0].chunks, key=lambda c: c.start_offset)
        group = [c for c in ordered if c.section_path == ['Biologia', 'Membrana']]
        assert len(group) >= 4
        yield SimpleNamespace(index=index, model=model, versions=versions, group=group, ordered=ordered)
    finally:
        client.delete_collection(index.collection_name)
        client.close()
        model.client.close()


def retrieve(engine, corpus, seeds, *, mode=QUERY, **settings):
    return RetrievalService(engine, corpus.index, corpus.model, SeedScores(seeds),
        chat_turn_id='turn-t038', settings=RetrievalSettings(**settings)).retrieve(
            'neighbors-owner', PLAN, mode,
            RetrievalScope(tuple(v.version.document_version_id for v in corpus.versions)), 8)


def context_cost(chunks):
    return count_tokens(NumberedContext(chunks=[ContextChunk(ref=f'C{i}', chunk_id=c.chunk_id,
        page=c.page, section_path=c.section_path, text=c.text)
        for i, c in enumerate(chunks, 1)]).model_dump_json())


def test_RAG_REC_005_short_neighbors_exact_citations_order_and_dedup(engine, neighbors):
    a, b, c, d = neighbors.group[:4]
    # Two adjacent seeds, in reverse reading order: expansion cannot reorder them.
    result = retrieve(engine, neighbors, {c.chunk_id: .95, b.chunk_id: .9}, top_n=5)
    expected = [c, b, d, a]
    assert [x.chunk_id for x in result.chunks] == [x.chunk_id for x in expected]
    assert result.run.cutoff == .5
    assert set(result.run.selected) == {x.chunk_id for x in expected}
    for ref, source in zip(result.context.chunks, expected):
        assert (ref.chunk_id, ref.text, ref.page, ref.section_path) == (
            source.chunk_id, source.text, source.page, source.section_path)
    # Existing contract records actual below-cutoff scores, so neighborhood is auditable.
    assert {x.chunk_id for x in result.run.candidates if x.selected and x.rerank_score <= .5} == {
        a.chunk_id, d.chunk_id}
    assert sum(a.count for a in result.allocations) == 8
    # Coverage still traverses canonical content without thematic expansion.
    covered = retrieve(engine, neighbors, {}, mode=COVERAGE, top_n=1)
    assert covered.run.cutoff is None
    assert all(x.rerank_score is None for x in covered.run.candidates)
    assert len(covered.chunks) <= 8


def test_RAG_REC_005_reject_other_section_version_and_unauthorized_neighbor(engine, neighbors):
    seed = neighbors.group[-1]
    previous = neighbors.group[-2]
    page = neighbors.index.client.scroll(neighbors.index.collection_name, scroll_filter=models.Filter(must=[
        models.FieldCondition(key='chunk_id', match=models.MatchValue(value=previous.chunk_id))]),
        limit=1, with_payload=True)[0]
    point = page[0]
    original = dict(point.payload)
    try:
        # Real Qdrant tampering must fail the actual PG/ack/input-hash barrier.
        neighbors.index.client.set_payload(neighbors.index.collection_name,
            {'input_sha256': 'f' * 64}, points=[point.id])
        result = retrieve(engine, neighbors, {seed.chunk_id: .9})
        assert [c.chunk_id for c in result.chunks] == [seed.chunk_id]
        assert all(c.document_version_id == seed.document_version_id and
                   c.section_path == seed.section_path for c in result.chunks)
    finally:
        neighbors.index.client.overwrite_payload(neighbors.index.collection_name, original, points=[point.id])


@pytest.mark.parametrize('limit', ['exact', 'too_small', 'item_limit'])
def test_RAG_REC_005_exhausted_budget_does_not_break_context(engine, neighbors, limit):
    seed = neighbors.group[2]
    cost = context_cost([seed])
    settings = {'context_token_budget': cost if limit == 'exact' else 1 if limit == 'too_small' else 8192,
                'top_n': 1 if limit == 'item_limit' else 5}
    result = retrieve(engine, neighbors, {seed.chunk_id: .9}, **settings)
    assert result.chunks == [seed]
    assert result.context.chunks[0].ref == 'C1'
    if limit == 'too_small':
        # R1: preserve the pre-T038 selected chunk even if it alone exceeds budget.
        assert context_cost(result.chunks) > settings['context_token_budget']
    else:
        assert context_cost(result.chunks) <= settings['context_token_budget']
