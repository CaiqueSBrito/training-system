"""T-027 (G3) — contrato do pedido de documento e validação de formato pelo conteúdo.

DOC-ENV-003, DOC-EST-001, DOC-ARM-001 (via invariantes de estado) e a interface
pública que a T-028 (worker) e a T-029 (API) usam, definida no `design.md` da
mudança `2026-11-30-apps-worker-upload`.
"""

from datetime import UTC, datetime, timedelta
import io
import random
import struct
import unicodedata
import zipfile
from uuid import uuid4

import pytest
from pydantic import ValidationError

from training_contracts.documentos import (
    MOTIVOS_FALHOU,
    MOTIVOS_RECUSADO,
    DocumentoPedido,
    EstadoPedido,
    FormatoDocumento,
    FormatoRecusado,
    LimitesDocx,
    ListaDocumentos,
    MotivoPedido,
    MotivoRecusaEnvio,
    RecusaEnvio,
    detectar_formato,
    normalizar_nome_arquivo,
)

AGORA = datetime(2026, 12, 1, 12, tzinfo=UTC)
MIB = 1024 * 1024


# ---------------------------------------------------------------- utilitários

def pdf(corpo: bytes = b"1 0 obj << >> endobj\n") -> bytes:
    return b"%PDF-1.7\n" + corpo + b"trailer << >>\n%%EOF\n"


def docx(membros: dict[str, bytes] | None = None, *, sem: tuple[str, ...] = (),
         compressao: int = zipfile.ZIP_DEFLATED) -> bytes:
    base = {
        "[Content_Types].xml": b'<?xml version="1.0"?><Types/>',
        "_rels/.rels": b"<Relationships/>",
        "word/document.xml": b"<w:document><w:body><w:p>Ola</w:p></w:body></w:document>",
    }
    base.update(membros or {})
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compressao) as pacote:
        for nome, conteudo in base.items():
            if nome not in sem:
                pacote.writestr(nome, conteudo)
    return buffer.getvalue()


def forjar_tamanho_declarado(dados: bytes, membro: str, tamanho: int) -> bytes:
    """Reescreve o tamanho descomprimido declarado (diretório central e cabeçalho local)."""
    info = zipfile.ZipFile(io.BytesIO(dados)).getinfo(membro)
    resultado = bytearray(dados)
    struct.pack_into("<I", resultado, info.header_offset + 22, tamanho)
    posicao = 0
    while (posicao := resultado.find(b"PK\x01\x02", posicao)) != -1:
        comprimento = struct.unpack_from("<H", resultado, posicao + 28)[0]
        if bytes(resultado[posicao + 46:posicao + 46 + comprimento]).decode() == membro:
            struct.pack_into("<I", resultado, posicao + 24, tamanho)
            return bytes(resultado)
        posicao += 4
    raise AssertionError("membro não encontrado no diretório central")


def corromper_crc(dados: bytes, membro: str) -> bytes:
    info = zipfile.ZipFile(io.BytesIO(dados)).getinfo(membro)
    resultado = bytearray(dados)
    crc_errado = (info.CRC ^ 0xFFFFFFFF) & 0xFFFFFFFF
    struct.pack_into("<I", resultado, info.header_offset + 14, crc_errado)
    posicao = 0
    while (posicao := resultado.find(b"PK\x01\x02", posicao)) != -1:
        comprimento = struct.unpack_from("<H", resultado, posicao + 28)[0]
        if bytes(resultado[posicao + 46:posicao + 46 + comprimento]).decode() == membro:
            struct.pack_into("<I", resultado, posicao + 16, crc_errado)
            return bytes(resultado)
        posicao += 4
    raise AssertionError("membro não encontrado no diretório central")


def recusa(dados: bytes, nome: str, **kwargs) -> MotivoPedido:
    with pytest.raises(FormatoRecusado) as erro:
        detectar_formato(dados, nome, **kwargs)
    assert isinstance(erro.value.motivo, MotivoPedido)
    return erro.value.motivo


def pedido(**campos):
    valores = {
        "pedido_id": uuid4(),
        "nome_arquivo": "fotossintese.pdf",
        "formato": "pdf",
        "tamanho_bytes": 1234,
        "estado": "pendente",
        "motivo": None,
        "document_version_id": None,
        "criado_em": AGORA,
        "atualizado_em": AGORA,
    }
    valores.update(campos)
    return DocumentoPedido.model_validate(valores)


# ---------------------------------------------------------------- enumerações

def test_estados_sao_os_cinco_do_requisito():
    assert [e.value for e in EstadoPedido] == ["pendente", "processando", "pronto", "recusado", "falhou"]


@pytest.mark.parametrize(("estado", "terminal", "ativo"), [
    ("pendente", False, True), ("processando", False, True),
    ("pronto", True, False), ("recusado", True, False), ("falhou", True, False),
])
def test_estado_terminal_e_ativo(estado, terminal, ativo):
    assert EstadoPedido(estado).terminal is terminal
    assert EstadoPedido(estado).ativo is ativo


def test_formatos_e_extensoes_canonicas():
    assert {f.value: f.extensao for f in FormatoDocumento} == {
        "pdf": ".pdf", "docx": ".docx", "markdown": ".md"}


def test_motivos_do_pedido_particionados_entre_recusado_e_falhou():
    assert MOTIVOS_RECUSADO == frozenset({
        MotivoPedido.FORMATO_NAO_SUPORTADO, MotivoPedido.ARQUIVO_VAZIO,
        MotivoPedido.PACOTE_EXCEDE_LIMITES, MotivoPedido.ARQUIVO_INVALIDO,
        MotivoPedido.DOCUMENTO_SEM_TEXTO, MotivoPedido.CONTEUDO_NAO_SUPORTADO,
        MotivoPedido.INJECAO_DETECTADA,
    })
    assert MOTIVOS_FALHOU == frozenset({
        MotivoPedido.INDISPONIBILIDADE_TEMPORARIA, MotivoPedido.ERRO_INTERNO})
    assert MOTIVOS_RECUSADO.isdisjoint(MOTIVOS_FALHOU)
    assert MOTIVOS_RECUSADO | MOTIVOS_FALHOU == frozenset(MotivoPedido)


def test_motivos_de_recusa_do_envio():
    assert {m.value for m in MotivoRecusaEnvio} == {
        "tamanho_excedido", "formato_nao_suportado", "arquivo_vazio",
        "pacote_excede_limites", "nome_arquivo_invalido",
        "limite_de_envios", "ingestoes_simultaneas",
    }


def test_recusa_envio_so_aceita_motivo_categorico():
    assert RecusaEnvio(motivo="limite_de_envios").model_dump(mode="json") == {"motivo": "limite_de_envios"}
    with pytest.raises(ValidationError):
        RecusaEnvio(motivo="Traceback (most recent call last)")
    with pytest.raises(ValidationError):
        RecusaEnvio(motivo="tamanho_excedido", detalhe="x")


# ---------------------------------------------------------------- DocumentoPedido

def test_pedido_pendente_valido_e_serializacao_json():
    item = pedido()
    dados = item.model_dump(mode="json")
    assert dados["estado"] == "pendente" and dados["motivo"] is None
    assert set(dados) == {"pedido_id", "nome_arquivo", "formato", "tamanho_bytes", "estado",
                          "motivo", "document_version_id", "criado_em", "atualizado_em"}


def test_pedido_e_imutavel_e_rejeita_campo_desconhecido():
    item = pedido()
    with pytest.raises(ValidationError):
        item.estado = EstadoPedido.PRONTO
    with pytest.raises(ValidationError):
        pedido(owner_id="u1")
    with pytest.raises(ValidationError):
        pedido(sha256="0" * 64)


@pytest.mark.parametrize("estado", ["pendente", "processando", "pronto"])
def test_motivo_proibido_fora_de_recusado_e_falhou(estado):
    versao = None if estado == "pendente" else "v1"
    with pytest.raises(ValidationError):
        pedido(estado=estado, motivo="erro_interno", document_version_id=versao)


@pytest.mark.parametrize("estado", ["recusado", "falhou"])
def test_motivo_obrigatorio_em_recusado_e_falhou(estado):
    with pytest.raises(ValidationError):
        pedido(estado=estado, motivo=None)


@pytest.mark.parametrize("motivo", sorted(m.value for m in MOTIVOS_RECUSADO))
def test_recusado_aceita_so_motivos_de_recusa(motivo):
    assert pedido(estado="recusado", motivo=motivo).motivo == motivo
    with pytest.raises(ValidationError):
        pedido(estado="falhou", motivo=motivo)


@pytest.mark.parametrize("motivo", sorted(m.value for m in MOTIVOS_FALHOU))
def test_falhou_aceita_so_motivos_de_falha(motivo):
    assert pedido(estado="falhou", motivo=motivo).motivo == motivo
    with pytest.raises(ValidationError):
        pedido(estado="recusado", motivo=motivo)


def test_pronto_exige_versao_e_pendente_proibe():
    assert pedido(estado="pronto", document_version_id="v1").document_version_id == "v1"
    with pytest.raises(ValidationError):
        pedido(estado="pronto", document_version_id=None)
    with pytest.raises(ValidationError):
        pedido(estado="pendente", document_version_id="v1")


def test_recusado_por_injecao_pode_apontar_versao():
    item = pedido(estado="recusado", motivo="injecao_detectada", document_version_id="v1")
    assert item.document_version_id == "v1"


@pytest.mark.parametrize("campo", ["criado_em", "atualizado_em"])
def test_datas_exigem_fuso(campo):
    with pytest.raises(ValidationError):
        pedido(**{campo: datetime(2026, 12, 1, 12)})


def test_atualizado_nao_antecede_criado():
    with pytest.raises(ValidationError):
        pedido(atualizado_em=AGORA - timedelta(seconds=1))


@pytest.mark.parametrize("tamanho", [0, -1])
def test_tamanho_positivo(tamanho):
    with pytest.raises(ValidationError):
        pedido(tamanho_bytes=tamanho)


@pytest.mark.parametrize("nome", ["", "   ", "a/b.pdf", "a\\b.pdf", "x\x00.pdf", "a\u202egpj.md",
                                  "x" * 252 + ".pdf", "cafe\u0301.md"])
def test_nome_do_pedido_ja_normalizado(nome):
    with pytest.raises(ValidationError):
        pedido(nome_arquivo=nome)


def test_lista_documentos_limitada_a_cem():
    assert len(ListaDocumentos(documentos=[pedido() for _ in range(100)]).documentos) == 100
    with pytest.raises(ValidationError):
        ListaDocumentos(documentos=[pedido() for _ in range(101)])


def test_schema_json_publicavel_no_openapi():
    schema = DocumentoPedido.model_json_schema()
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) >= {"pedido_id", "nome_arquivo", "formato", "tamanho_bytes",
                                       "estado", "criado_em", "atualizado_em"}
    assert RecusaEnvio.model_json_schema()["additionalProperties"] is False


# ---------------------------------------------------------------- normalizar_nome_arquivo

@pytest.mark.parametrize(("bruto", "esperado"), [
    ("fotossintese.pdf", "fotossintese.pdf"),
    ("../../etc/passwd.md", "passwd.md"),
    ("C:\\Users\\ana\\Aula 1.docx", "Aula 1.docx"),
    ("a\u202egpj.md", "agpj.md"),
    ("re\u200bsumo.md", "resumo.md"),
    ("  notas.md  ", "notas.md"),
    ("..oculto.md", "oculto.md"),
    ("linha\nnova.md", "linhanova.md"),
])
def test_normalizar_nome(bruto, esperado):
    assert normalizar_nome_arquivo(bruto) == esperado


def test_normalizar_aplica_nfc():
    resultado = normalizar_nome_arquivo("cafe\u0301.md")
    assert resultado == "caf\u00e9.md"
    assert unicodedata.is_normalized("NFC", resultado)


def test_normalizar_trunca_em_255_preservando_extensao():
    resultado = normalizar_nome_arquivo("x" * 400 + ".pdf")
    assert len(resultado) == 255 and resultado.endswith(".pdf")


@pytest.mark.parametrize("bruto", ["", "   ", "\x00\x01", "a/", "pasta\\", "\u202e", "..."])
def test_normalizar_recusa_nome_vazio(bruto):
    with pytest.raises(ValueError):
        normalizar_nome_arquivo(bruto)


@pytest.mark.parametrize("bruto", ["../x.md", "a\u202eb.pdf", "y" * 300 + ".docx", "cafe\u0301.md"])
def test_normalizar_e_idempotente_e_aceito_pelo_contrato(bruto):
    uma = normalizar_nome_arquivo(bruto)
    assert normalizar_nome_arquivo(uma) == uma
    assert pedido(nome_arquivo=uma).nome_arquivo == uma


# ---------------------------------------------------------------- LimitesDocx

def test_limites_docx_padrao():
    limites = LimitesDocx()
    assert (limites.max_entradas, limites.max_total_descomprimido, limites.max_razao) == (1000, 128 * MIB, 100)


@pytest.mark.parametrize("campo", ["max_entradas", "max_total_descomprimido", "max_razao"])
def test_limites_docx_positivos(campo):
    with pytest.raises(ValidationError):
        LimitesDocx(**{campo: 0})


# ---------------------------------------------------------------- detectar_formato: aceitos

def test_pdf_pelo_conteudo():
    assert detectar_formato(pdf(), "aula.pdf") is FormatoDocumento.PDF
    assert detectar_formato(pdf(), "AULA.PDF") is FormatoDocumento.PDF


def test_pdf_com_espacos_apos_eof():
    assert detectar_formato(pdf() + b"\n" * 100, "aula.pdf") is FormatoDocumento.PDF


@pytest.mark.parametrize("verificar", [False, True])
def test_docx_pelo_conteudo(verificar):
    assert detectar_formato(docx(), "aula.docx", verificar_descompressao=verificar) is FormatoDocumento.DOCX


@pytest.mark.parametrize("nome", ["notas.md", "notas.markdown", "NOTAS.MD"])
def test_markdown_utf8(nome):
    texto = "# Fotossíntese\n\nOcorre nos *cloroplastos*.\tFim.\r\n".encode()
    assert detectar_formato(texto, nome) is FormatoDocumento.MARKDOWN


def test_markdown_com_bom():
    assert detectar_formato("\ufeff# Título\n".encode(), "a.md") is FormatoDocumento.MARKDOWN


# ---------------------------------------------------------------- detectar_formato: recusas

def test_arquivo_vazio():
    assert recusa(b"", "a.pdf") is MotivoPedido.ARQUIVO_VAZIO


@pytest.mark.parametrize(("dados", "nome"), [
    (b"MZ\x90\x00\x03\x00\x00\x00" + b"\x00" * 64, "relatorio.pdf"),
    (b"\x7fELF\x02\x01\x01" + b"\x00" * 64, "relatorio.docx"),
    (b"\x7fELF\x02\x01\x01" + b"\x00" * 64, "relatorio.md"),
    (b"\x89PNG\r\n\x1a\n" + b"\x00" * 32, "foto.md"),
])
def test_executavel_ou_binario_renomeado(dados, nome):
    assert recusa(dados, nome) is MotivoPedido.FORMATO_NAO_SUPORTADO


@pytest.mark.parametrize(("dados", "nome"), [
    (pdf(), "aula.md"), (pdf(), "aula.docx"), (pdf(), "aula"),
    (docx(), "aula.pdf"), (docx(), "aula.md"), (docx(), "aula.zip"),
    (b"# texto\n", "aula.pdf"), (b"# texto\n", "aula.txt"), (b"# texto\n", "aula.docx"),
])
def test_extensao_diverge_do_conteudo(dados, nome):
    assert recusa(dados, nome) is MotivoPedido.FORMATO_NAO_SUPORTADO


def test_pdf_truncado_sem_eof():
    assert recusa(b"%PDF-1.7\n1 0 obj << >> endobj\n", "a.pdf") is MotivoPedido.FORMATO_NAO_SUPORTADO


def test_pdf_com_eof_longe_do_fim():
    assert recusa(pdf() + b"x" * 2048, "a.pdf") is MotivoPedido.FORMATO_NAO_SUPORTADO


def test_zip_que_nao_e_docx():
    assert recusa(docx(sem=("word/document.xml",)), "a.docx") is MotivoPedido.FORMATO_NAO_SUPORTADO
    assert recusa(docx(sem=("[Content_Types].xml",)), "a.docx") is MotivoPedido.FORMATO_NAO_SUPORTADO


def test_zip_corrompido():
    assert recusa(b"PK\x03\x04" + b"\x00" * 200, "a.docx") is MotivoPedido.FORMATO_NAO_SUPORTADO


def test_docx_com_compressao_nao_permitida():
    dados = docx(compressao=zipfile.ZIP_BZIP2)
    assert recusa(dados, "a.docx") is MotivoPedido.FORMATO_NAO_SUPORTADO


def test_docx_cifrado():
    dados = bytearray(docx())
    pacote = zipfile.ZipFile(io.BytesIO(bytes(dados)))
    info = pacote.getinfo("word/document.xml")
    flags = struct.unpack_from("<H", dados, info.header_offset + 6)[0] | 0x1
    struct.pack_into("<H", dados, info.header_offset + 6, flags)
    posicao = 0
    while (posicao := dados.find(b"PK\x01\x02", posicao)) != -1:
        comprimento = struct.unpack_from("<H", dados, posicao + 28)[0]
        if bytes(dados[posicao + 46:posicao + 46 + comprimento]) == b"word/document.xml":
            struct.pack_into("<H", dados, posicao + 8, flags)
        posicao += 4
    assert recusa(bytes(dados), "a.docx") is MotivoPedido.FORMATO_NAO_SUPORTADO


@pytest.mark.parametrize("texto", [b"abc\x00def", b"abc\x01", b"abc\x1b[31m", b"abc\x7f"])
def test_markdown_com_caractere_de_controle(texto):
    assert recusa(texto, "a.md") is MotivoPedido.FORMATO_NAO_SUPORTADO


def test_markdown_utf8_invalido():
    assert recusa(b"caf\xe9 latin-1\n", "a.md") is MotivoPedido.FORMATO_NAO_SUPORTADO


# ---------------------------------------------------------------- DOCX: limites de descompressão

def test_bomba_por_razao_declarada():
    dados = docx({"word/media/zeros.bin": b"\x00" * (4 * MIB)})
    assert recusa(dados, "a.docx") is MotivoPedido.PACOTE_EXCEDE_LIMITES


def test_razao_alta_em_membro_pequeno_nao_conta():
    # Membros até 1 MiB descomprimido não entram na regra de razão.
    dados = docx({"word/styles.xml": b"\x00" * (512 * 1024)})
    assert detectar_formato(dados, "a.docx") is FormatoDocumento.DOCX


def test_total_declarado_acima_do_limite():
    dados = docx({"word/media/a.bin": random.Random(27).randbytes(2 * MIB)})  # razão ~1
    limites = LimitesDocx(max_total_descomprimido=MIB)
    assert recusa(dados, "a.docx", limites=limites) is MotivoPedido.PACOTE_EXCEDE_LIMITES


def test_entradas_demais():
    membros = {f"word/media/{i}.xml": b"<x/>" for i in range(20)}
    assert recusa(docx(membros), "a.docx", limites=LimitesDocx(max_entradas=10)) is MotivoPedido.PACOTE_EXCEDE_LIMITES


def test_tamanho_declarado_forjado_so_e_pego_na_descompressao_real():
    dados = forjar_tamanho_declarado(docx({"word/document.xml": b"<w>" + b"a" * (3 * MIB) + b"</w>"}),
                                     "word/document.xml", 1000)
    # Pelos cabeçalhos o pacote parece pequeno: o modo declarado aceita.
    assert detectar_formato(dados, "a.docx") is FormatoDocumento.DOCX
    # A descompressão real não confia no tamanho declarado.
    assert recusa(dados, "a.docx", verificar_descompressao=True) is MotivoPedido.ARQUIVO_INVALIDO


def test_crc_corrompido_so_e_pego_na_descompressao_real():
    dados = corromper_crc(docx(), "word/document.xml")
    assert detectar_formato(dados, "a.docx") is FormatoDocumento.DOCX
    assert recusa(dados, "a.docx", verificar_descompressao=True) is MotivoPedido.ARQUIVO_INVALIDO


def test_motivos_de_deteccao_mapeiam_para_recusa_do_envio():
    # A API devolve 415 com o mesmo valor categórico, sem tradução livre.
    for motivo in (MotivoPedido.FORMATO_NAO_SUPORTADO, MotivoPedido.ARQUIVO_VAZIO,
                   MotivoPedido.PACOTE_EXCEDE_LIMITES):
        assert MotivoRecusaEnvio(motivo.value).value == motivo.value
