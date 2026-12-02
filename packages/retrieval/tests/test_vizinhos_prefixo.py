"""RAG-REC-005 revised cases, written before the prefix implementation.

Real canonical parsing, disposable PG/Qdrant and real authorization/injection
judge. Embeddings and reranker remain the only test doubles.
"""
from pathlib import Path
from types import SimpleNamespace

import pytest
from training_ingestion import Ingestor, DoclingParser, ChunkConfig
from training_ingestion.indexing import IndexingPipeline
from training_ingestion.reconciliation import Reconciler
from training_retrieval import RetrievalScope, RetrievalService, RetrievalSettings

from test_vizinhos_subsecao import neighbors, engine, qdrant_url, SeedScores, PLAN, QUERY


@pytest.fixture(scope='module')
def prefix_corpus(engine, neighbors):
    pipeline = IndexingPipeline(neighbors.model, neighbors.index)
    result = Ingestor(engine, parser=DoclingParser(), processor=pipeline,
        config=ChunkConfig(target_tokens=120, max_tokens=260, overlap_tokens=25)).ingest(
            Path(__file__).resolve().parents[3] / 'evals/datasets/ressalvas/docs/sistemas_distribuidos.md',
            'prefix-owner')
    assert Reconciler(engine, pipeline).reconcile_version(
        'prefix-owner', result.version.document_version_id)['state'] == 'complete'
    primary = next(c for c in result.chunks if (c.start_offset, c.end_offset) == (1252, 1852))
    child = next(c for c in result.chunks if (c.start_offset, c.end_offset) == (1852, 1946))
    assert child.section_path[:len(primary.section_path)] == primary.section_path
    assert child.section_path != primary.section_path
    return SimpleNamespace(result=result, primary=primary, child=child)


@pytest.mark.parametrize('direction', ['parent_to_child', 'child_to_parent'])
def test_RAG_REC_005_canonical_prefix_neighbor_both_directions(engine, neighbors, prefix_corpus, direction):
    a, b = prefix_corpus.primary, prefix_corpus.child
    seed, expected_neighbor = (a, b) if direction == 'parent_to_child' else (b, a)
    result = RetrievalService(engine, neighbors.index, neighbors.model, SeedScores({seed.chunk_id: .9}),
        chat_turn_id='turn-t038-prefix', settings=RetrievalSettings()).retrieve(
            'prefix-owner', PLAN, QUERY,
            RetrievalScope((prefix_corpus.result.version.document_version_id,)), 8)
    assert result.chunks[0] == seed
    assert expected_neighbor.chunk_id in result.run.selected
    assert result.run.cutoff == .5
    ref = next(c for c in result.context.chunks if c.chunk_id == expected_neighbor.chunk_id)
    assert (ref.text, ref.section_path, ref.page) == (
        expected_neighbor.text, expected_neighbor.section_path, expected_neighbor.page)
    assert all(c.document_version_id == seed.document_version_id for c in result.chunks)


@pytest.fixture(scope='module')
def sibling_corpus(engine, neighbors, tmp_path_factory):
    source = tmp_path_factory.mktemp('t038-siblings') / 'siblings.md'
    source.write_text('# Biologia\n\n## Membrana\n\n' + '\n\n'.join(
        f'A membrana delimita a célula e controla a passagem de substâncias pelo mecanismo {i}.'
        for i in range(6)) + '\n\n## Energia\n\n' + '\n\n'.join(
        f'A mitocôndria produz ATP e mantém o metabolismo celular pela reação bioquímica {i}.'
        for i in range(6)), encoding='utf-8')
    pipeline = IndexingPipeline(neighbors.model, neighbors.index)
    result = Ingestor(engine, parser=DoclingParser(), processor=pipeline,
        config=ChunkConfig(target_tokens=32, max_tokens=40, overlap_tokens=0)).ingest(source, 'sibling-owner')
    assert Reconciler(engine, pipeline).reconcile_version(
        'sibling-owner', result.version.document_version_id)['state'] == 'complete'
    ordered = sorted(result.chunks, key=lambda c: c.start_offset)
    seed, sibling = next((a, b) for a, b in zip(ordered, ordered[1:])
        if a.section_path == ['Biologia', 'Membrana'] and b.section_path == ['Biologia', 'Energia'])
    position=ordered.index(seed)
    previous=ordered[position-1]
    assert previous.section_path==seed.section_path
    return SimpleNamespace(result=result, seed=seed, sibling=sibling, previous=previous)


def test_RAG_REC_005_sibling_with_common_parent_is_excluded(engine, neighbors, sibling_corpus):
    seed, sibling = sibling_corpus.seed, sibling_corpus.sibling
    assert seed.section_path[:-1] == sibling.section_path[:-1]
    assert seed.section_path[-1] != sibling.section_path[-1]
    result = RetrievalService(engine, neighbors.index, neighbors.model, SeedScores({seed.chunk_id: .9}),
        chat_turn_id='turn-t038-siblings', settings=RetrievalSettings()).retrieve(
            'sibling-owner', PLAN, QUERY,
            RetrievalScope((sibling_corpus.result.version.document_version_id,)), 8)
    # Positive control: exclusion alone would also pass with expansion disabled.
    assert result.chunks[0] == seed
    assert sibling_corpus.previous.chunk_id in result.run.selected
    assert sibling.chunk_id not in result.run.selected
    assert all(c.section_path == seed.section_path for c in result.chunks)
