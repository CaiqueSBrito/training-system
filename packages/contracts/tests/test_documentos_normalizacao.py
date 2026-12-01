"""T-027 r2 — idempotência de normalizar_nome_arquivo no corte de 255 caracteres.

Achado da revisão google (documentos.py, corte do nome): sem extensão curta, o corte
podia terminar em espaço, e a segunda normalização devolvia outro nome. DOC-EST-001.
"""

import unicodedata

import pytest

from training_contracts.documentos import DocumentoPedido, normalizar_nome_arquivo


def _variacoes_de_corte():
    # Sem extensão: o 255º caractere é espaço.
    yield "x" * 254 + " " + "y" * 50
    # Espaços em sequência atravessando o corte.
    yield "x" * 250 + " " * 10 + "y" * 50
    # Extensão longa demais (> 16) é tratada como parte do nome.
    yield "x" * 254 + " ." + "z" * 40
    # Ponto e espaço logo antes do corte.
    yield "x" * 253 + ". " + "y" * 50
    # Corte entre letra base e acento combinante (forma NFD na entrada).
    yield "x" * 254 + "é" + "y" * 50
    # Com extensão curta e espaço no fim da haste cortada.
    yield "x" * 250 + " " + "y" * 50 + ".pdf"
    # Controles e espaços misturados no ponto de corte.
    yield "x" * 254 + "​ ‮" + "y" * 50


@pytest.mark.parametrize("bruto", list(_variacoes_de_corte()))
def test_corte_em_255_e_idempotente(bruto):
    uma = normalizar_nome_arquivo(bruto)
    assert normalizar_nome_arquivo(uma) == uma
    assert 1 <= len(uma) <= 255
    assert uma == uma.strip()
    assert unicodedata.is_normalized("NFC", uma)


@pytest.mark.parametrize("bruto", list(_variacoes_de_corte()))
def test_nome_cortado_e_aceito_pelo_contrato(bruto):
    from datetime import UTC, datetime
    from uuid import uuid4

    nome = normalizar_nome_arquivo(bruto)
    agora = datetime(2026, 12, 1, tzinfo=UTC)
    pedido = DocumentoPedido(pedido_id=uuid4(), nome_arquivo=nome, formato="markdown",
                             tamanho_bytes=1, estado="pendente", criado_em=agora, atualizado_em=agora)
    assert pedido.nome_arquivo == nome


def test_extensao_curta_preservada_no_corte():
    resultado = normalizar_nome_arquivo("x" * 250 + " " + "y" * 50 + ".pdf")
    assert resultado.endswith(".pdf") and len(resultado) == 255
