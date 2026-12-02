"""DEP-RES-001: SDK/ADK reais contra transporte HTTP local descartável."""
import asyncio
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from training_generation import GenerationSettings, GenerationService, GenerationError
from training_llm import GeminiModels, ModelSettings
from training_llm.retry import RetryPolicy, turn_budget
from conftest import env

PLAN={'consultas':['membrana celular'], 'objetivos':['Explicar a membrana'], 'bloom_level':'compreender'}


@pytest.fixture
def transport(monkeypatch):
    state={'codes':[503,200], 'times':[], 'embedding':False, 'delay':0, 'full':False}
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            request=json.loads(self.rfile.read(int(self.headers.get('Content-Length',0))))
            properties=request.get('generationConfig',{}).get('responseSchema',{}).get('properties',{})
            if not properties: properties=request.get('generationConfig',{}).get('responseJsonSchema',{}).get('properties',{})
            stage='plan' if 'consultas' in properties else ('classifier' if 'intencao' in properties else 'generation')
            state['times'].append(time.monotonic())
            time.sleep(state['delay'])
            code=200 if state['full'] and (stage!='plan' or '/chat/completions' in self.path) else (state['codes'].pop(0) if len(state['codes'])>1 else state['codes'][0])
            if code!=200:
                data={'error':{'code':code,'message':'private-provider-message','status':'UNAVAILABLE' if code==503 else 'INVALID_ARGUMENT'}}
            elif 'embedcontent' in self.path.casefold():
                data={'embeddings':[{'values':[1.0]+[0.0]*3071}]}
            elif '/chat/completions' in self.path:
                data={'id':'test','object':'chat.completion','model':'test','choices':[{'index':0,'message':{'role':'assistant','content':json.dumps({'malicioso':False,'motivo':'Pedido de estudo','categoria':None})},'finish_reason':'stop'}], 'usage':{'prompt_tokens':1,'completion_tokens':1,'total_tokens':2}}
            else:
                data={'candidates':[{'content':{'role':'model','parts':[{'text':json.dumps(PLAN)}]},'finishReason':'STOP'}], 'usageMetadata':{'promptTokenCount':1,'candidatesTokenCount':1,'totalTokenCount':2}}
            if state['full'] and code==200:
                if '/chat/completions' in self.path:
                    schema=request.get('response_format',{}).get('json_schema',{}).get('name')
                    value=({'vereditos':[{'item_index':0,'fundamentado':True,'conforme_rubrica':True,'motivo':None}]} if schema=='output_judge_result' else {'malicioso':False,'motivo':'Pedido de estudo','categoria':None})
                    data['choices'][0]['message']['content']=json.dumps(value)
                else:
                    value=({'intencao':'gerar_flashcards','modo':'cobertura','escopo':None} if stage=='classifier' else PLAN if stage=='plan' else {'itens':[{'tipo':'flashcard','front':'Qual é a função da membrana celular?','back':'Controlar a entrada de substâncias.','bloom_level':'lembrar','citations':[{'chunk_ref':'C1','evidence':'A membrana celular controla a entrada de substâncias.'}]}]})
                    data['candidates'][0]['content']['parts'][0]['text']=json.dumps(value)
            body=json.dumps(data).encode()
            self.send_response(code);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(body)));self.end_headers()
            try: self.wfile.write(body)
            except (BrokenPipeError,ConnectionResetError): pass
        def log_message(self,*args): pass
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    base=f'http://127.0.0.1:{server.server_port}'
    monkeypatch.setenv('GOOGLE_GEMINI_BASE_URL',base)
    monkeypatch.setenv('OPENROUTER_API_BASE',base+'/v1')
    monkeypatch.setenv('NO_PROXY','127.0.0.1');monkeypatch.setenv('no_proxy','127.0.0.1')
    yield state
    server.shutdown();server.server_close()


def service():
    exporter=InMemorySpanExporter();provider=TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    settings=GenerationSettings.from_mapping(env(INPUT_JUDGE_MODEL='openrouter/anthropic/claude-haiku-5.5',LLM_RETRY_ATTEMPTS='3',LLM_RETRY_INITIAL_DELAY='0.01',LLM_RETRY_MAX_DELAY='0.03',LLM_RETRY_JITTER='0.01'))
    return GenerationService(settings,tracer_provider=provider),exporter


def invoke(product,kind):
    if kind=='judge': return product.input_verdict('Gere flashcards')
    from training_contracts import Classification
    classification=Classification(intencao='gerar_flashcards',modo='cobertura')
    return product.plan('Gere um flashcard',classification)


@pytest.mark.parametrize('kind',['adk','judge'])
@pytest.mark.parametrize('codes,count', [([503,200],2),([429,200],2),([429,429,429],3),([503,503,503],3),([400],1),([402],1),([403],1),([503,402],2)])
def test_T039_transport_attempts_and_span(transport,kind,codes,count,caplog):
    transport['codes']=list(codes)
    product,exporter=service()
    if codes[-1]==200:
        asyncio.run(invoke(product,kind))
    else:
        with pytest.raises(GenerationError) as caught: asyncio.run(invoke(product,kind))
        assert caught.value.attempts==count
        assert 'private-provider-message' not in str(caught.value)+repr(caught.value)+caplog.text
    assert len(transport['times'])==count
    spans=exporter.get_finished_spans()
    assert spans[-1].attributes['training.provider.attempts']==count
    if count>1: assert transport['times'][1]>transport['times'][0]


@pytest.mark.parametrize('kind',['adk','judge'])
def test_T039_turn_deadline_caps_attempts_and_wait(transport,kind):
    transport['codes']=[503];transport['delay']=.02
    product,_=service()
    async def run():
        with turn_budget(.06):
            await invoke(product,kind)
    started=time.monotonic()
    with pytest.raises(GenerationError): asyncio.run(run())
    assert time.monotonic()-started<.5
    assert len(transport['times'])<=3


def test_T039_jitter_and_configuration():
    policy=RetryPolicy.from_mapping({})
    assert (policy.attempts,policy.initial_delay,policy.max_delay)==(3,1,8)
    native=policy.native()
    assert native.jitter>0 and native.exp_base==2
    assert set(native.http_status_codes)=={408,429,500,502,503,504}
    assert len({policy.delay(1) for _ in range(20)})>1
    for mapping in ({'LLM_RETRY_ATTEMPTS':'0'},{'LLM_RETRY_MAX_DELAY':'nan'},{'LLM_RETRY_JITTER':'-1'}):
        with pytest.raises(ValueError): RetryPolicy.from_mapping(mapping)


def test_T039_embedding_uses_native_retries_and_records_attempts(transport):
    model=GeminiModels(ModelSettings(api_key='test',judge_model='gemini/test',retry=RetryPolicy(initial_delay=.01,max_delay=.03,jitter=.01)))
    try:
        assert len(model.embed_query('Membrana?'))==3072
        assert len(transport['times'])==2
        assert model.last_attempts==2
    finally: model.client.close()


def test_T039_connection_retry_and_insufficient_deadline():
    from training_llm.retry import call_budget,retry_async
    calls=[]
    async def connection(remaining):
        calls.append(remaining)
        if len(calls)==1: raise ConnectionError('private-detail')
        return 'ok'
    async def run():
        with call_budget(1) as budget:
            assert await retry_async(connection,RetryPolicy(initial_delay=.01,max_delay=.02,jitter=.01),budget)=='ok'
            assert budget.attempts==2
        calls.clear()
        with call_budget(.01) as budget:
            with pytest.raises(TimeoutError): await retry_async(connection,RetryPolicy(),budget)
            assert budget.attempts==1
    asyncio.run(run())


from test_chat_integration import sandbox,qdrant_url


def test_DEP_RES_001_e4_503_then_success_completes_real_turn(sandbox,transport):
    from training_generation.chat import ChatPipeline
    from training_retrieval import LocalReranker
    transport['full']=True
    product,exporter=service()
    pipeline=ChatPipeline(sandbox.engine,product,sandbox.index,sandbox.embeddings,
        LocalReranker('packages/retrieval/calibration/bge-v1.json'))
    response=asyncio.run(pipeline.run('owner','t039','Gere um flashcard em cobertura',
        document_version_ids=[sandbox.version],count=1))
    assert response.status.value=='ok' and response.fontes
    stage=[s for s in exporter.get_finished_spans() if s.name=='E4_pedagogico'][-1]
    assert stage.attributes['training.provider.attempts']==2
