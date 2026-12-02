"""R5-1/T-028: classificação causal de transporte, sem I/O nem mensagens."""
import errno

import httpx
import pytest
from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse

from training_ingestion.protocol import DurableIngestionProtocol

PRIVATE = 'private-document-and-token-must-not-be-inspected'


def wrapped(source):
    return ResponseHandlingException(source)


def caused(error, cause):
    error.__cause__ = cause
    return error


def contextual(error, context, *, suppressed=False):
    error.__context__ = context
    error.__suppress_context__ = suppressed
    return error


def status_error(status):
    request = httpx.Request('GET', 'https://unused.invalid/?token='+PRIVATE)
    return httpx.HTTPStatusError(PRIVATE, request=request,
                                 response=httpx.Response(status, request=request, text=PRIVATE))


@pytest.mark.parametrize('source', [
    httpx.ConnectError(PRIVATE), httpx.ReadError(PRIVATE), httpx.WriteError(PRIVATE),
    httpx.CloseError(PRIVATE), httpx.ConnectTimeout(PRIVATE), httpx.ReadTimeout(PRIVATE),
    httpx.WriteTimeout(PRIVATE), httpx.PoolTimeout(PRIVATE), httpx.RemoteProtocolError(PRIVATE),
    ConnectionRefusedError(PRIVATE), ConnectionResetError(PRIVATE), BrokenPipeError(PRIVATE),
    TimeoutError(PRIVATE), OSError(errno.ENETUNREACH, PRIVATE), OSError(errno.EHOSTUNREACH, PRIVATE),
])
def test_R6_qdrant_network_cause_is_storage_retryable(source):
    result = DurableIngestionProtocol._failure_category(wrapped(source))
    assert result == ('storage', None, True)
    assert PRIVATE not in repr(result)


@pytest.mark.parametrize('source', [
    httpx.ConnectError(PRIVATE), httpx.ReadTimeout(PRIVATE), httpx.RemoteProtocolError(PRIVATE),
])
def test_R6_direct_httpx_transport_is_storage_retryable(source):
    assert DurableIngestionProtocol._failure_category(source) == ('storage', None, True)


@pytest.mark.parametrize('source', [
    TypeError(PRIVATE), ValueError(PRIVATE), KeyError(PRIVATE), AttributeError(PRIVATE),
    AssertionError(PRIVATE), RuntimeError(PRIVATE), httpx.InvalidURL(PRIVATE),
    httpx.LocalProtocolError(PRIVATE), httpx.UnsupportedProtocol(PRIVATE),
    httpx.DecodingError(PRIVATE), httpx.TooManyRedirects(PRIVATE),
    OSError(errno.ENOENT, PRIVATE), OSError(errno.EINVAL, PRIVATE),
    OSError(errno.EIO, PRIVATE), httpx.TransportError(PRIVATE),
])
def test_R6_programming_or_unproven_wrapper_is_definitive(source):
    assert DurableIngestionProtocol._failure_category(wrapped(source)) == ('internal', None, False)


@pytest.mark.parametrize('status', [400,401,403,404,408,409,422,429,500,503])
@pytest.mark.parametrize('qdrant', [False,True])
def test_R6_http_responses_are_not_reclassified_as_transport(status, qdrant):
    error = (UnexpectedResponse(status, PRIVATE, PRIVATE.encode(), httpx.Headers())
             if qdrant else status_error(status))
    # Uma causa/contexto de rede mais antigo não deve esconder resposta HTTP real.
    error.__cause__ = httpx.ConnectError(PRIVATE)
    assert DurableIngestionProtocol._failure_category(wrapped(error)) == ('internal', None, False)


def test_R6_source_and_explicit_cause_chain_are_followed():
    error = wrapped(caused(RuntimeError(PRIVATE), httpx.ReadTimeout(PRIVATE)))
    assert DurableIngestionProtocol._failure_category(error) == ('storage', None, True)
    error = caused(wrapped(RuntimeError(PRIVATE)), httpx.ConnectError(PRIVATE))
    assert DurableIngestionProtocol._failure_category(error) == ('storage', None, True)


def test_R6_context_is_used_only_without_explicit_or_suppressed_cause():
    error = wrapped(contextual(RuntimeError(PRIVATE), httpx.ReadTimeout(PRIVATE)))
    assert DurableIngestionProtocol._failure_category(error) == ('storage', None, True)
    error = wrapped(contextual(RuntimeError(PRIVATE), httpx.ReadTimeout(PRIVATE), suppressed=True))
    assert DurableIngestionProtocol._failure_category(error) == ('internal', None, False)
    inner = contextual(RuntimeError(PRIVATE), httpx.ReadTimeout(PRIVATE))
    inner.__cause__ = RuntimeError('not-network')
    assert DurableIngestionProtocol._failure_category(wrapped(inner)) == ('internal', None, False)


def test_R6_programming_error_vetoes_older_network_cause():
    error = wrapped(caused(TypeError(PRIVATE), httpx.ConnectError(PRIVATE)))
    assert DurableIngestionProtocol._failure_category(error) == ('internal', None, False)
    error = wrapped(caused(httpx.LocalProtocolError(PRIVATE), httpx.ConnectError(PRIVATE)))
    assert DurableIngestionProtocol._failure_category(error) == ('internal', None, False)


def test_R6_cycles_and_malformed_sources_fail_closed():
    error = wrapped(RuntimeError(PRIVATE))
    error.source = error
    assert DurableIngestionProtocol._failure_category(error) == ('internal', None, False)
    assert DurableIngestionProtocol._failure_category(wrapped(None)) == ('internal', None, False)


def test_R6_long_cause_chain_is_bounded():
    error = httpx.ConnectError(PRIVATE)
    for _ in range(80):
        error = caused(RuntimeError(PRIVATE), error)
    assert DurableIngestionProtocol._failure_category(wrapped(error)) == ('internal', None, False)


class NoMessageConnect(httpx.ConnectError):
    def __str__(self):
        raise AssertionError('mensagem não deve ser consultada')


def test_R6_does_not_read_or_log_exception_messages(caplog):
    assert DurableIngestionProtocol._failure_category(wrapped(NoMessageConnect(PRIVATE))) == ('storage', None, True)
    assert PRIVATE not in caplog.text
    assert not caplog.records
