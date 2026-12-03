"""DEP-LLM-001: casos G3 escritos antes da implementação (delegação da T-045).

Transportes externos dublados; Runner, agentes, configuração e contratos reais.
"""
import asyncio
from dataclasses import replace
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from training_contracts import Classification, Flashcard, InputVerdict, Question
from training_generation.agents import GenerationError, GenerationService, _event_error, generation_response_schema
from training_generation.settings import ConfiguracaoInvalida, GenerationSettings


@pytest.mark.parametrize('stage', ['E2', 'E3', 'E4', 'E10'])
def test_small_stage_limits_configurable_and_positive(make_env, stage):
    key = f'GENERATION_{stage}_MAX_OUTPUT_TOKENS'
    settings = GenerationSettings.from_mapping(make_env(**{key: '777'}))
    assert settings.max_output_tokens(stage) == 777
    assert 0 < GenerationSettings.from_mapping(make_env()).max_output_tokens(stage) <= 4096
    for value in ('0', '-1', 'invalid'):
        with pytest.raises(ConfiguracaoInvalida, match=key):
            GenerationSettings.from_mapping(make_env(**{key: value}))
    with pytest.raises(ConfiguracaoInvalida):
        replace(settings, **{f'{stage.lower()}_max_output_tokens': 0})


def test_e8_budget_scales_with_max_items(make_env):
    settings = GenerationSettings.from_mapping(make_env(CHAT_MAX_ITEMS='3', GENERATION_MAX_ITEM_OUTPUT_TOKENS='8192'))
    assert settings.max_output_tokens('E8') == 3 * 8192
    assert replace(settings, max_items=6).max_output_tokens('E8') == 6 * 8192
    for value in ('0', '-1', 'invalid'):
        with pytest.raises(ConfiguracaoInvalida):
            GenerationSettings.from_mapping(make_env(GENERATION_MAX_ITEM_OUTPUT_TOKENS=value))
    with pytest.raises(ConfiguracaoInvalida):
        replace(settings, max_item_output_tokens=0)


@pytest.mark.parametrize('key,stage', [('E3', 'E3'), ('E4', 'E4'), ('E8_flashcard', 'E8'), ('E8_question', 'E8')])
def test_adk_request_preserves_stage_budget(settings, monkeypatch, key, stage):
    from google.adk.models.google_llm import Gemini
    from google.adk.models.llm_response import LlmResponse
    from google.genai import types
    seen = []
    async def transport(self, llm_request, stream=False):
        seen.append(llm_request.config.max_output_tokens)
        yield LlmResponse(content=types.Content(role='model', parts=[types.Part(text='{}')]))
    monkeypatch.setattr(Gemini, 'generate_content_async', transport)
    service = GenerationService(settings)
    assert service._agents[key].generate_content_config.max_output_tokens == settings.max_output_tokens(stage)
    asyncio.run(service._traced(stage, service._run_agent(stage, key, '{}')))
    assert seen == [settings.max_output_tokens(stage)]


@pytest.mark.parametrize('stage', ['E2', 'E10'])
@pytest.mark.parametrize('reason', ['stop', 'length', 'MAX_TOKENS'])
def test_litellm_budget_and_truncation_even_with_valid_json(settings, monkeypatch, stage, reason):
    import litellm
    calls = []
    async def transport(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(choices=[SimpleNamespace(finish_reason=reason, message=SimpleNamespace(content='{}'))])
    monkeypatch.setattr(litellm, 'acompletion', transport)
    service = GenerationService(settings)
    call = service._traced(stage, service._completion(stage, settings.input_judge_model if stage == 'E2' else settings.output_judge_model, 'system', 'user', 'verdict', InputVerdict))
    if reason == 'stop':
        assert asyncio.run(call) == '{}'
    else:
        with pytest.raises(GenerationError) as caught:
            asyncio.run(call)
        assert (caught.value.kind, caught.value.stage) == ('invalid_output', stage)
    assert len(calls) == 1
    assert calls[0]['max_tokens'] == settings.max_output_tokens(stage)


@pytest.mark.parametrize('stage,key', [('E3', 'E3'), ('E4', 'E4'), ('E8', 'E8_flashcard'), ('E8', 'E8_question')])
@pytest.mark.parametrize('error_code', [None, 'MAX_TOKENS'])
def test_adk_truncation_never_returns_partial_content(settings, monkeypatch, stage, key, error_code):
    from google.adk.models.google_llm import Gemini
    from google.adk.models.llm_response import LlmResponse
    from google.genai import types
    calls = []
    async def transport(self, llm_request, stream=False):
        calls.append(llm_request)
        yield LlmResponse(content=types.Content(role='model', parts=[types.Part(text='{}')]),
                          finish_reason=types.FinishReason.MAX_TOKENS, error_code=error_code)
    monkeypatch.setattr(Gemini, 'generate_content_async', transport)
    service = GenerationService(settings)
    with pytest.raises(GenerationError) as caught:
        asyncio.run(service._traced(stage, service._run_agent(stage, key, '{}')))
    assert (caught.value.kind, caught.value.stage) == ('invalid_output', stage)
    assert caught.value.provider_code == 'MAX_TOKENS'
    assert len(calls) == 1
    assert _event_error('MAX_TOKENS', stage).kind == 'invalid_output'


@pytest.mark.parametrize('model,field,limit', [
    (Flashcard, 'front', 2000), (Flashcard, 'back', 4000),
    (Question, 'stem', 2000), (Question, 'explanation', 4000),
    (Question, 'options', 1000), (Flashcard, 'evidence', 1000),
])
def test_item_text_boundaries_in_validation_and_schema(model, field, limit):
    item = {'tipo': 'flashcard', 'front': 'Pergunta?', 'back': 'Resposta.', 'bloom_level': 'lembrar',
            'citations': [{'chunk_ref': 'C1', 'evidence': 'Fonte'}]}
    if model is Question:
        item = {'tipo': 'question', 'stem': 'Pergunta?', 'options': ['A', 'B'], 'correct_index': 0,
                'explanation': 'Razão.', 'bloom_level': 'lembrar', 'citations': item['citations']}
    def set_text(text):
        if field == 'options':
            item['options'][0] = text
        elif field == 'evidence':
            item['citations'][0]['evidence'] = text
        else:
            item[field] = text
    set_text('x' * limit)
    model.model_validate(item)
    set_text('x' * (limit + 1))
    with pytest.raises(ValidationError):
        model.model_validate(item)
    schema = generation_response_schema(item['tipo'])
    props = schema['$defs'][model.__name__]['properties']
    node = schema['$defs']['Citation']['properties']['evidence'] if field == 'evidence' else props[field]
    if field == 'options':
        node = node['items']
    assert node['maxLength'] == limit


def test_context_text_is_outside_item_limits(context):
    chunk = context.chunks[0].model_copy(update={'text': 'x' * 10001})
    assert len(type(chunk).model_validate(chunk.model_dump()).text) == 10001
