"""Orçamento de transporte por chamada/turno, sem conteúdo ou credenciais."""
import asyncio
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import math
import random
import time

TRANSIENT = (408, 429, 500, 502, 503, 504)
_DEADLINE = ContextVar('provider_turn_deadline', default=None)
_RECORDS = ContextVar('provider_attempt_records', default=None)
_CURRENT = ContextVar('provider_call_budget', default=None)


@dataclass(frozen=True)
class RetryPolicy:
    attempts: int = 3
    initial_delay: float = 1.0
    max_delay: float = 8.0
    jitter: float = 1.0

    def __post_init__(self):
        if type(self.attempts) is not int or not 1 <= self.attempts <= 10:
            raise ValueError('LLM_RETRY_ATTEMPTS deve estar entre 1 e 10')
        if any(not math.isfinite(v) or v <= 0 for v in (self.initial_delay,self.max_delay,self.jitter)):
            raise ValueError('Esperas e jitter de retry devem ser finitos e positivos')
        if self.initial_delay > self.max_delay:
            raise ValueError('LLM_RETRY_INITIAL_DELAY deve ser <= LLM_RETRY_MAX_DELAY')

    @classmethod
    def from_mapping(cls, values):
        try:
            return cls(int(values.get('LLM_RETRY_ATTEMPTS',3)),
                float(values.get('LLM_RETRY_INITIAL_DELAY',1)),float(values.get('LLM_RETRY_MAX_DELAY',8)),
                float(values.get('LLM_RETRY_JITTER',1)))
        except (ValueError,TypeError):
            raise ValueError('Configuração LLM_RETRY inválida') from None

    def delay(self, attempt):
        return min(self.max_delay, self.initial_delay * 2**(attempt-1)+random.uniform(0,self.jitter))

    def native(self, remaining=None):
        from google.genai import types
        # O prazo limita a espera, sem reservar frações para outras tentativas.
        cap=self.max_delay if remaining is None else min(self.max_delay,max(.001,remaining))
        return types.HttpRetryOptions(attempts=self.attempts,initial_delay=min(self.initial_delay,cap),
            max_delay=cap,exp_base=2,jitter=min(self.jitter,cap),http_status_codes=list(TRANSIENT))


@dataclass
class CallBudget:
    deadline: float
    attempts: int = 0
    request_timeout: float = 60.0

    def remaining(self):
        return max(0.,self.deadline-time.monotonic())


@contextmanager
def turn_budget(seconds):
    deadline=time.monotonic()+seconds
    previous=_DEADLINE.get()
    token=_DEADLINE.set(min(previous,deadline) if previous is not None else deadline)
    records=[]
    record_token=_RECORDS.set(records)
    try: yield records
    finally:
        _RECORDS.reset(record_token)
        _DEADLINE.reset(token)


@contextmanager
def call_budget(seconds):
    deadline=time.monotonic()+seconds
    parent=_DEADLINE.get()
    value=CallBudget(parent if parent is not None else deadline, request_timeout=seconds)
    token=_CURRENT.set(value)
    try: yield value
    finally: _CURRENT.reset(token)


def record_attempts(stage, attempts):
    records=_RECORDS.get()
    if records is not None: records.append({'stage':stage,'attempts':attempts})
    from opentelemetry import trace
    trace.get_current_span().set_attribute('training.provider.attempts',attempts)


def request_hook(request):
    budget=_CURRENT.get()
    if budget is None: return
    remaining=budget.remaining()
    if remaining<=0: raise TimeoutError('Prazo do provedor esgotado')
    budget.attempts+=1
    timeout=request.extensions.get('timeout',{})
    request.extensions['timeout']={key:min(value,remaining) if value is not None else remaining
        for key,value in timeout.items()}


async def async_request_hook(request):
    request_hook(request)


def _check_native_retry_room(policy):
    budget=_CURRENT.get()
    if budget is None: return
    remaining=budget.remaining()
    if remaining<=0: raise TimeoutError('Prazo do provedor esgotado') from None
    if budget.attempts>=policy.attempts: return
    next_wait=min(policy.max_delay,policy.initial_delay*2**max(0,budget.attempts-1)+policy.jitter)
    if next_wait>=remaining:
        raise TimeoutError('Prazo insuficiente para nova tentativa') from None


def client_http_options(policy, timeout=60):
    import httpx
    from google.genai import types

    class DeadlineStream(httpx.SyncByteStream):
        def __init__(self,inner,status): self.inner,self.status=inner,status
        def __iter__(self):
            try:
                for chunk in self.inner:
                    budget=_CURRENT.get()
                    if budget is not None and budget.remaining()<=0:
                        raise TimeoutError('Prazo do provedor esgotado') from None
                    yield chunk
                if self.status in TRANSIENT: _check_native_retry_room(policy)
            except httpx.TransportError:
                _check_native_retry_room(policy)
                raise
        def close(self): self.inner.close()

    class DeadlineTransport(httpx.HTTPTransport):
        def handle_request(self,request):
            try:
                response=super().handle_request(request)
            except httpx.TransportError:
                # Não deixar o retry síncrono dormir depois do prazo expirado.
                _check_native_retry_room(policy)
                raise
            response.stream=DeadlineStream(response.stream,response.status_code)
            return response

    # Transporte HTTPX real; o SDK continua dono das retentativas nativas.
    return types.HttpOptions(timeout=max(1,int(timeout*1000)),retry_options=policy.native(),
        client_args={'transport':DeadlineTransport(retries=0),'event_hooks':{'request':[request_hook]}},
        async_client_args={'transport':httpx.AsyncHTTPTransport(retries=0),
                          'event_hooks':{'request':[async_request_hook]}})


def request_http_options(policy):
    from google.genai import types
    budget=_CURRENT.get()
    remaining=budget.remaining() if budget is not None else 60
    if remaining<=0: raise TimeoutError('Prazo do provedor esgotado')
    normal=budget.request_timeout if budget is not None else 60
    return types.HttpOptions(timeout=max(1,int(min(normal,remaining)*1000)),
                             retry_options=policy.native(remaining))


def transient(exc):
    status=getattr(exc,'status_code',None)
    if type(status) is int: return status in TRANSIENT
    import httpx
    return isinstance(exc,(ConnectionError,TimeoutError,httpx.ConnectError,httpx.TimeoutException)) or type(exc).__name__ in {'APIConnectionError','Timeout','APITimeoutError'}


async def retry_async(operation, policy, budget):
    for attempt in range(1,policy.attempts+1):
        remaining=budget.remaining()
        if remaining<=0: raise TimeoutError('Prazo do provedor esgotado')
        budget.attempts=attempt
        try:
            async with asyncio.timeout(min(budget.request_timeout,remaining)):
                return await operation(min(budget.request_timeout,remaining))
        except Exception as exc:
            if not transient(exc) or attempt==policy.attempts: raise
            delay=policy.delay(attempt)
            if delay>=budget.remaining(): raise TimeoutError('Prazo insuficiente para nova tentativa') from None
        await asyncio.sleep(delay)


def retry_sync(operation, policy, budget):
    for attempt in range(1,policy.attempts+1):
        remaining=budget.remaining()
        if remaining<=0: raise TimeoutError('Prazo do provedor esgotado')
        budget.attempts=attempt
        try: return operation(min(budget.request_timeout,remaining))
        except Exception as exc:
            if not transient(exc) or attempt==policy.attempts: raise
            delay=policy.delay(attempt)
            if delay>=budget.remaining(): raise TimeoutError('Prazo insuficiente para nova tentativa') from None
        time.sleep(delay)
