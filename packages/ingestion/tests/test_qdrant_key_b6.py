"""B6: chave opcional chega ao cliente real sem aparecer em repr/log."""
import pytest
from training_llm import ModelSettings
from training_ingestion.indexing import IndexingPipeline


@pytest.mark.parametrize('key',[None,'private-qdrant-secret'])
def test_B6_key_reaches_client_and_is_not_represented(monkeypatch,caplog,key,qdrant_b6):
    import qdrant_client
    import training_ingestion.indexing as indexing
    from types import SimpleNamespace
    received=[]
    real=qdrant_client.QdrantClient
    def client(**kwargs):
        received.append(kwargs)
        return real(**kwargs)
    # Dublê somente do modelo externo. Cliente Qdrant real, sem chamadas a serviço.
    monkeypatch.setattr(indexing,'GeminiModels',lambda settings:SimpleNamespace(settings=settings))
    monkeypatch.setattr(indexing,'QdrantClient',client)
    monkeypatch.setenv('QDRANT_URL',qdrant_b6)
    if key is None: monkeypatch.delenv('QDRANT_API_KEY',raising=False)
    else: monkeypatch.setenv('QDRANT_API_KEY',key)
    settings=ModelSettings.from_env('/nonexistent-b6.env')
    product=IndexingPipeline.from_env('/nonexistent-b6.env')
    try:
        assert received[0]['api_key']==key
        assert settings.qdrant_api_key==key
        assert 'private-qdrant-secret' not in repr(settings)+caplog.text
    finally: product.index.client.close()


@pytest.mark.parametrize('key',[None,'private-qdrant-secret'])
def test_B6_client_sends_optional_key_only_in_header(key,caplog):
    import httpx
    from qdrant_client import QdrantClient
    received=[]
    def transport(request):
        received.append(request.headers.get('api-key'))
        return httpx.Response(200,json={'result':{'collections':[]},'status':'ok','time':0})
    client=QdrantClient(url='https://qdrant.test',api_key=key,
        transport=httpx.MockTransport(transport),check_compatibility=False)
    try:
        client.get_collections()
        assert received==[key]
        assert 'private-qdrant-secret' not in caplog.text
    finally: client.close()


@pytest.fixture(scope='module')
def qdrant_b6():
    import subprocess,time
    from urllib.request import urlopen
    from uuid import uuid4
    name='test-b6-'+uuid4().hex
    subprocess.run(['docker','run','--pull=never','--rm','-d','--name',name,'-p','127.0.0.1::6333','-e','QDRANT__TELEMETRY_DISABLED=true','qdrant/qdrant:v1.20.2'],check=True,capture_output=True)
    try:
        url='http://'+subprocess.check_output(['docker','port',name,'6333/tcp'],text=True).strip()
        deadline=time.monotonic()+30
        while True:
            try:
                with urlopen(url+'/readyz',timeout=1) as response: assert response.status==200
                break
            except OSError:
                if time.monotonic()>deadline: raise RuntimeError('Qdrant B6 indisponível') from None
                time.sleep(.2)
        yield url
    finally:
        subprocess.run(['docker','rm','-f',name],check=True,capture_output=True)
