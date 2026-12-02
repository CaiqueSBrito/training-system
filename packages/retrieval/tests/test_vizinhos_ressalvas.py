"""T-038 review regressions: preserve seeds, bounded roots and stable lineage order.

Cases written before the review correction; integration storage and judge are real.
"""
import pytest

from training_retrieval.service import _same_canonical_section
from test_vizinhos_subsecao import (
    neighbors, engine, qdrant_url, retrieve, context_cost,
)


@pytest.mark.parametrize(('left', 'right', 'expected'), [
    ([], [], False),
    ([], ['Livro', 'Capítulo'], False),
    (['Livro'], [], False),
    ([''], ['', 'Capítulo'], False),
    (['  '], ['  ', 'Capítulo'], False),
    (['Livro'], ['Outro'], False),
    (['Livro'], ['Outro', 'Capítulo'], False),
    (['Livro', 'Capítulo'], ['Outro'], False),
    (['Livro'], ['Livro'], True),
    (['Livro'], ['Livro', 'Capítulo'], True),
    (['Livro', 'Capítulo'], ['Livro'], True),
    (['Livro', 'Capítulo'], ['Livro', 'Capítulo', 'Subseção'], True),
    (['Livro', 'Capítulo', 'Subseção'], ['Livro', 'Capítulo'], True),
    (['Livro', 'Capítulo'], ['Livro', 'Capítulo'], True),
    (['Livro', 'Capítulo'], ['Livro', 'Capítulo extra'], False),
    (['Livro', 'A'], ['Livro', 'B'], False),
])
def test_short_paths_need_the_same_nonempty_root(left, right, expected):
    assert _same_canonical_section(left, right) is expected


@pytest.mark.parametrize('budget', ['smaller_than_every_seed', 'only_first_seed_fits'])
def test_budget_never_discards_selected_seeds_for_neighbors(engine, neighbors, budget):
    a, b = neighbors.group[1], neighbors.group[3]
    cap = 1 if budget == 'smaller_than_every_seed' else context_cost([a])
    result = retrieve(engine, neighbors, {a.chunk_id: .95, b.chunk_id: .9}, context_token_budget=cap)
    assert result.chunks == [a, b]
    assert [c.text for c in result.context.chunks] == [a.text, b.text]
    assert context_cost(result.chunks) > cap
    assert result.run.cutoff == .5
    assert set(result.run.selected) == {a.chunk_id, b.chunk_id}
    assert sum(a.count for a in result.allocations) == 8


def test_candidates_keep_E5_order_when_context_ranking_changes(engine, neighbors):
    initial = retrieve(engine, neighbors, {})
    ids = [c.chunk_id for c in initial.run.candidates]
    assert len(ids) > 2
    seeds = {ids[-1]: .95, ids[0]: .9}
    result = retrieve(engine, neighbors, seeds)
    assert [c.chunk_id for c in result.run.candidates] == ids
    assert [c.chunk_id for c in result.chunks[:2]] == [ids[-1], ids[0]]
    assert set(result.run.selected) == {c.chunk_id for c in result.chunks}
    assert len(result.run.candidates) == len({c.chunk_id for c in result.run.candidates})
