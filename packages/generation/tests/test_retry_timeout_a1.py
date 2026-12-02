"""T-039 A1: resposta saudável lenta mantém timeout normal, sem fatiamento."""
import asyncio
import time

import pytest
from training_generation import GenerationError
from training_llm import GeminiModels, ModelSettings
from training_llm.retry import RetryPolicy,call_budget,request_http_options,turn_budget
from test_retry_t039 import transport,service,invoke


@pytest.mark.parametrize('attempts',[1,3])
def test_A1_request_timeout_is_not_divided_by_retry_count(attempts):
    with turn_budget(180),call_budget(60):
        options=request_http_options(RetryPolicy(attempts=attempts))
        assert 59000<options.timeout<=60000
    with turn_budget(9),call_budget(60):
        options=request_http_options(RetryPolicy(attempts=attempts))
        assert 8000<options.timeout<=9000
    with turn_budget(180),call_budget(24):
        assert 23000<request_http_options(RetryPolicy(attempts=attempts)).timeout<=24000


@pytest.mark.parametrize('kind',['adk','embedding'])
def test_A1_healthy_fifteen_second_response_uses_one_attempt(transport,kind):
    transport['codes']=[200];transport['delay']=15
    with turn_budget(90):
        if kind=='adk':
            product,exporter=service()
            result=asyncio.run(invoke(product,'adk'))
            assert result.consultas
            assert exporter.get_finished_spans()[-1].attributes['training.provider.attempts']==1
        else:
            model=GeminiModels(ModelSettings(api_key='test',judge_model='gemini/test'))
            try:
                assert len(model.embed_query('Membrana?'))==3072
                assert model.last_attempts==1
            finally: model.client.close()
    assert len(transport['times'])==1


@pytest.mark.parametrize('kind',['adk','embedding'])
def test_A1_remaining_turn_deadline_cuts_inflight_request_without_retry(transport,kind):
    transport['codes']=[200];transport['delay']=2
    if kind=='adk': product,_=service()
    else: model=GeminiModels(ModelSettings(api_key='test',judge_model='gemini/test'))
    started=time.monotonic()
    try:
        with turn_budget(.15):
            if kind=='adk':
                with pytest.raises(GenerationError): asyncio.run(invoke(product,'adk'))
            else:
                with pytest.raises(TimeoutError): model.embed_query('Membrana?')
        assert time.monotonic()-started<.8
        assert len(transport['times'])<=1
    finally:
        if kind=='embedding': model.client.close()


def test_A1_native_embedding_does_not_sleep_past_remaining_turn(transport):
    transport['codes']=[503]
    model=GeminiModels(ModelSettings(api_key='test',judge_model='gemini/test'))
    started=time.monotonic()
    try:
        with turn_budget(.15):
            with pytest.raises(TimeoutError): model.embed_query('Membrana?')
        assert time.monotonic()-started<.8
        assert len(transport['times'])==1
    finally: model.client.close()


def test_A1_embedding_normal_timeout_is_configurable(monkeypatch):
    monkeypatch.setenv('LLM_TIMEOUT_SECONDS','24')
    settings=ModelSettings.from_env('/nonexistent-a1.env')
    assert settings.timeout_seconds==24
