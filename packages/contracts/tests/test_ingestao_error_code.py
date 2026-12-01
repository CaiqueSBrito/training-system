"""T-028 — código de erro `internal` para falha não reconhecida (bug), sem nova tentativa.

Decisão humana na T-028: "Cada erro deve ter um tratamento devido e seu código
correspondente". Os demais códigos de `ErrorCode` não mudam.
"""

from datetime import UTC, datetime
from typing import get_args

import pytest
from pydantic import ValidationError

from training_contracts.ingestao import (
    ErrorCode,
    IngestionReservation,
    JudgeMetadata,
    ReconciliationJob,
)

NOW = datetime(2026, 12, 1, tzinfo=UTC)
DIGEST = "a" * 64


def reserva(**mudanca):
    return IngestionReservation(**(dict(
        reservation_id="reservation-1", owner_id="owner-1", source_sha256=DIGEST,
        document_version_id="version-1", phase="failed", generation=1,
        lease_until=NOW, attempt_id="attempt-1", error_code="internal") | mudanca))


def checkpoint(**mudanca):
    return ReconciliationJob(**(dict(
        job_id="procrastinate-1", owner_id="owner-1", document_version_id="version-1",
        embedding_key="gemini-embedding-2@3072@fmt-v1", desired_revision=1, cursor=None,
        attempt=1, state="blocked", error_code="internal", created_at=NOW) | mudanca))


def juiz(**mudanca):
    return JudgeMetadata(**(dict(
        provider="google", model="m", config_version="c1", config_sha256=DIGEST,
        prompt_version="p1", prompt_sha256=DIGEST, request_id=None,
        result="error", error_kind="internal") | mudanca))


def test_error_code_acrescenta_internal_sem_mudar_os_demais():
    assert get_args(ErrorCode) == (
        "provider", "invalid_output", "timeout", "configuration", "storage",
        "conflict", "stale_generation", "legacy_insufficient", "index_divergent",
        "internal",
    )


def test_internal_aceito_nos_registros_que_usam_error_code():
    assert reserva().error_code == "internal"
    assert checkpoint().error_code == "internal"
    assert checkpoint(state="retry").error_code == "internal"
    assert juiz().error_kind == "internal"


@pytest.mark.parametrize("valor", ["unknown", "Internal", "internal_error", "bug", "", "Traceback"])
def test_codigo_desconhecido_recusado(valor):
    with pytest.raises(ValidationError):
        reserva(error_code=valor)
    with pytest.raises(ValidationError):
        checkpoint(error_code=valor)
    with pytest.raises(ValidationError):
        juiz(error_kind=valor)


def test_internal_continua_sujeito_as_invariantes_de_estado():
    with pytest.raises(ValidationError):
        reserva(phase="ready")
    with pytest.raises(ValidationError):
        checkpoint(state="complete")
    with pytest.raises(ValidationError):
        juiz(result="safe")
