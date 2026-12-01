"""T-028 S3 — pré-checagem do fim do diretório central (EOCD/ZIP64) e custo da árvore XML.

Achado S3 da revisão de segurança da T-028: o diretório central é lido pelo `zipfile`
antes dos limites; o total de entradas e o tamanho do diretório central devem ser
conferidos pelo EOCD (e pelo registro ZIP64) antes de abrir o pacote. DOC-ENV-003.

Vocabulário (coerente com os casos congelados do G3):
- limites excedidos → `pacote_excede_limites` nos dois modos;
- EOCD ausente → `formato_nao_suportado` (não é um ZIP);
- EOCD presente mas forjado/inconsistente → `arquivo_invalido` na descompressão real
  (worker) e `formato_nao_suportado` no modo declarado (API, cujo `MotivoRecusaEnvio`
  não tem `arquivo_invalido`).
"""

import io
import random
import string
import struct
import zipfile

import pytest
from pydantic import ValidationError

from training_contracts.documentos import (
    FormatoDocumento,
    FormatoRecusado,
    LimitesDocx,
    MotivoPedido,
    MotivoRecusaEnvio,
    detectar_formato,
)

MIB = 1024 * 1024
EOCD = b"PK\x05\x06"
LOC64 = b"PK\x06\x07"
EOCD64 = b"PK\x06\x06"


def docx(membros: dict[str, bytes] | None = None, *, comentario: bytes = b"") -> bytes:
    base = {
        "[Content_Types].xml": b'<?xml version="1.0"?><Types/>',
        "_rels/.rels": b"<Relationships/>",
        "word/document.xml": b"<w:document><w:body><w:p>Ola</w:p></w:body></w:document>",
    }
    base.update(membros or {})
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as pacote:
        for nome, conteudo in base.items():
            pacote.writestr(nome, conteudo)
        pacote.comment = comentario
    return buffer.getvalue()


def texto_xml(tamanho: int, semente: int = 7) -> bytes:
    gerador = random.Random(semente)
    corpo = "".join(gerador.choices(string.ascii_lowercase + " ", k=tamanho)).encode()
    return b"<w>" + corpo + b"</w>"


def posicao_eocd(dados: bytes) -> int:
    posicao = dados.rfind(EOCD)
    assert posicao >= 0
    return posicao


def campos_eocd(dados: bytes) -> list[int]:
    return list(struct.unpack_from("<4H2LH", dados, posicao_eocd(dados) + 4))


def com_eocd(dados: bytes, **mudancas) -> bytes:
    """Reescreve campos do EOCD: disco, disco_cd, entradas_disco, entradas, tamanho_cd, offset_cd."""
    nomes = ["disco", "disco_cd", "entradas_disco", "entradas", "tamanho_cd", "offset_cd", "comentario"]
    valores = dict(zip(nomes, campos_eocd(dados)))
    valores.update(mudancas)
    resultado = bytearray(dados)
    struct.pack_into("<4H2LH", resultado, posicao_eocd(dados) + 4, *(valores[n] for n in nomes))
    return bytes(resultado)


def para_zip64(dados: bytes, *, entradas: int | None = None, tamanho_cd: int | None = None,
               com_localizador: bool = True) -> bytes:
    """Converte o EOCD em sentinelas e insere registro ZIP64 + localizador com os valores dados."""
    posicao = posicao_eocd(dados)
    _, _, _, total, tamanho, offset, comentario = campos_eocd(dados)
    entradas = total if entradas is None else entradas
    tamanho_cd = tamanho if tamanho_cd is None else tamanho_cd
    registro64 = EOCD64 + struct.pack("<QHHLLQQQQ", 44, 45, 45, 0, 0, entradas, entradas,
                                      tamanho_cd, offset)
    localizador = LOC64 + struct.pack("<LQL", 0, posicao, 1)
    eocd = EOCD + struct.pack("<4H2LH", 0, 0, 0xFFFF, 0xFFFF, 0xFFFFFFFF, 0xFFFFFFFF, comentario)
    return (dados[:posicao] + registro64 + (localizador if com_localizador else b"")
            + eocd + dados[posicao + 22:])


def recusa(dados: bytes, **kwargs) -> MotivoPedido:
    with pytest.raises(FormatoRecusado) as erro:
        detectar_formato(dados, "a.docx", **kwargs)
    return erro.value.motivo


# ---------------------------------------------------------------- aceitos

@pytest.mark.parametrize("verificar", [False, True])
def test_docx_honesto_continua_aceito(verificar):
    assert detectar_formato(docx(), "a.docx", verificar_descompressao=verificar) is FormatoDocumento.DOCX


@pytest.mark.parametrize("comentario", [b"x" * 1000, b"z" * 65535])
@pytest.mark.parametrize("verificar", [False, True])
def test_eocd_com_comentario_aceito(comentario, verificar):
    dados = docx(comentario=comentario)
    assert detectar_formato(dados, "a.docx", verificar_descompressao=verificar) is FormatoDocumento.DOCX


@pytest.mark.parametrize("verificar", [False, True])
def test_zip64_coerente_aceito(verificar):
    dados = para_zip64(docx())
    assert detectar_formato(dados, "a.docx", verificar_descompressao=verificar) is FormatoDocumento.DOCX


# ---------------------------------------------------------------- limites pelo EOCD, antes do zipfile

@pytest.mark.parametrize("verificar", [False, True])
def test_total_de_entradas_declarado_no_eocd_acima_do_limite(verificar):
    # O diretório central real tem 3 entradas; só o EOCD declara 60000.
    dados = com_eocd(docx(), entradas_disco=60000, entradas=60000)
    assert recusa(dados, verificar_descompressao=verificar) is MotivoPedido.PACOTE_EXCEDE_LIMITES


def test_limite_de_entradas_configurado_vale_no_eocd():
    dados = docx({f"word/media/{i}.bin": b"x" for i in range(20)})
    assert recusa(dados, limites=LimitesDocx(max_entradas=10)) is MotivoPedido.PACOTE_EXCEDE_LIMITES
    assert detectar_formato(dados, "a.docx", limites=LimitesDocx(max_entradas=30)) is FormatoDocumento.DOCX


@pytest.mark.parametrize("verificar", [False, True])
def test_tamanho_do_diretorio_central_acima_do_teto(verificar):
    # Teto: max_entradas × (46 + teto de nome/extra/comentário por entrada).
    dados = com_eocd(docx(), tamanho_cd=0x7FFFFFFF)
    assert recusa(dados, verificar_descompressao=verificar) is MotivoPedido.PACOTE_EXCEDE_LIMITES


def test_teto_do_diretorio_central_proporcional_a_max_entradas():
    dados = docx()
    tamanho = campos_eocd(dados)[4]
    assert tamanho > 46 * 2  # 3 entradas com nomes
    # Com max_entradas=3 o pacote cabe (3 entradas reais); o teto do diretório cresce junto.
    assert detectar_formato(dados, "a.docx", limites=LimitesDocx(max_entradas=3)) is FormatoDocumento.DOCX


@pytest.mark.parametrize("verificar", [False, True])
def test_zip64_com_entradas_acima_do_limite(verificar):
    dados = para_zip64(docx(), entradas=10**9)
    assert recusa(dados, verificar_descompressao=verificar) is MotivoPedido.PACOTE_EXCEDE_LIMITES


@pytest.mark.parametrize("verificar", [False, True])
def test_zip64_com_diretorio_central_enorme(verificar):
    dados = para_zip64(docx(), tamanho_cd=2**40)
    assert recusa(dados, verificar_descompressao=verificar) is MotivoPedido.PACOTE_EXCEDE_LIMITES


# ---------------------------------------------------------------- EOCD ausente ou forjado

@pytest.mark.parametrize("verificar", [False, True])
def test_eocd_ausente_nao_e_zip(verificar):
    dados = docx()
    sem_eocd = dados[:posicao_eocd(dados)]
    assert recusa(sem_eocd, verificar_descompressao=verificar) is MotivoPedido.FORMATO_NAO_SUPORTADO


@pytest.mark.parametrize("mudanca", [
    {"offset_cd": 0xFFFFFF00},             # diretório central fora do arquivo
    {"offset_cd": 1},                       # diretório central não termina no EOCD
    {"tamanho_cd": 10},                     # tamanho inconsistente com o offset
    {"disco": 1},                           # multivolume
    {"disco_cd": 2},
    {"entradas_disco": 2},                  # entradas no disco ≠ total
    {"comentario": 500},                    # comentário declarado além do fim do arquivo
])
def test_eocd_forjado(mudanca):
    dados = com_eocd(docx(), **mudanca)
    assert recusa(dados, verificar_descompressao=True) is MotivoPedido.ARQUIVO_INVALIDO
    # A API (modo declarado) recusa com 415 de vocabulário próprio.
    motivo = recusa(dados)
    assert motivo is MotivoPedido.FORMATO_NAO_SUPORTADO
    assert MotivoRecusaEnvio(motivo.value)


def test_assinatura_eocd_dentro_do_comentario_e_ambigua():
    # Dois EOCD possíveis: leitores diferentes podem escolher registros diferentes.
    dados = docx(comentario=b"PK\x05\x06" + b"y" * 200)
    assert recusa(dados, verificar_descompressao=True) is MotivoPedido.ARQUIVO_INVALIDO
    assert recusa(dados) is MotivoPedido.FORMATO_NAO_SUPORTADO


def test_sentinelas_zip64_sem_localizador():
    dados = para_zip64(docx(), com_localizador=False)
    assert recusa(dados, verificar_descompressao=True) is MotivoPedido.ARQUIVO_INVALIDO
    assert recusa(dados) is MotivoPedido.FORMATO_NAO_SUPORTADO


def test_localizador_zip64_apontando_para_fora():
    dados = bytearray(para_zip64(docx()))
    localizador = dados.rfind(LOC64)
    struct.pack_into("<Q", dados, localizador + 8, len(dados) * 4)
    assert recusa(bytes(dados), verificar_descompressao=True) is MotivoPedido.ARQUIVO_INVALIDO
    assert recusa(bytes(dados)) is MotivoPedido.FORMATO_NAO_SUPORTADO


# ---------------------------------------------------------------- custo da árvore XML

def test_limites_xml_padrao():
    limites = LimitesDocx()
    assert (limites.max_parte_xml, limites.max_total_xml) == (32 * MIB, 48 * MIB)
    assert limites.max_parte_xml <= limites.max_total_xml <= limites.max_total_descomprimido


@pytest.mark.parametrize("campo", ["max_parte_xml", "max_total_xml"])
def test_limites_xml_positivos(campo):
    with pytest.raises(ValidationError):
        LimitesDocx(**{campo: 0})


@pytest.mark.parametrize("verificar", [False, True])
def test_parte_xml_acima_do_limite(verificar):
    dados = docx({"word/document.xml": texto_xml(2 * MIB)})
    limites = LimitesDocx(max_parte_xml=MIB, max_total_xml=8 * MIB)
    assert recusa(dados, limites=limites, verificar_descompressao=verificar) is MotivoPedido.PACOTE_EXCEDE_LIMITES


def test_rels_conta_como_xml():
    dados = docx({"word/_rels/document.xml.rels": texto_xml(2 * MIB)})
    limites = LimitesDocx(max_parte_xml=MIB, max_total_xml=8 * MIB)
    assert recusa(dados, limites=limites) is MotivoPedido.PACOTE_EXCEDE_LIMITES


def test_midia_nao_conta_no_limite_xml():
    dados = docx({"word/media/foto.png": random.Random(3).randbytes(2 * MIB)})
    limites = LimitesDocx(max_parte_xml=MIB, max_total_xml=MIB)
    assert detectar_formato(dados, "a.docx", limites=limites) is FormatoDocumento.DOCX


def test_soma_das_partes_xml_acima_do_limite():
    membros = {f"word/header{i}.xml": texto_xml(700 * 1024, semente=i) for i in range(3)}
    limites = LimitesDocx(max_parte_xml=MIB, max_total_xml=2 * MIB)
    assert recusa(docx(membros), limites=limites) is MotivoPedido.PACOTE_EXCEDE_LIMITES
    assert detectar_formato(docx(membros), "a.docx",
                            limites=LimitesDocx(max_parte_xml=MIB, max_total_xml=3 * MIB)) is FormatoDocumento.DOCX


def test_parte_xml_com_maiusculas_no_nome():
    dados = docx({"word/Footer1.XML": texto_xml(2 * MIB)})
    limites = LimitesDocx(max_parte_xml=MIB, max_total_xml=8 * MIB)
    assert recusa(dados, limites=limites) is MotivoPedido.PACOTE_EXCEDE_LIMITES
