"""N2-R5: nomes literais e decodificados não excluem XML do orçamento."""
import io
import random
import struct
import zipfile
import zlib

import pytest

from training_contracts.documentos import (
    FormatoDocumento,
    FormatoRecusado,
    LimitesDocx,
    MotivoPedido,
    detectar_formato,
)


_MAIN_XML = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml'
_DOCUMENTO = (
    b'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
    b'<w:body><w:p><w:r><w:t>' + b'a' * 1536
    + b'</w:t></w:r></w:p></w:body></w:document>'
)


def _png():
    """PNG RGB real, com CRCs e dados descomprimíveis; maior que o teto focal."""
    def chunk(tipo, dados):
        return (struct.pack('>I', len(dados)) + tipo + dados
                + struct.pack('>I', zlib.crc32(tipo + dados)))

    rng = random.Random(6)
    pixels = b''.join(b'\x00' + rng.randbytes(32 * 3) for _ in range(32))
    return (b'\x89PNG\r\n\x1a\n'
            + chunk(b'IHDR', struct.pack('>2I5B', 32, 32, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(pixels)) + chunk(b'IEND', b''))


def _pacote(partes, overrides, *, principal='word/document.xml'):
    manifesto = (
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="png" ContentType="image/png"/>'
        f'<Override PartName="/word/document.xml" ContentType="{_MAIN_XML}"/>'
        + ''.join(f'<Override PartName="/{nome}" ContentType="{tipo}"/>'
                  for nome, tipo in overrides)
        + '</Types>'
    ).encode()
    relacoes = (
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        f'Target="{principal}"/></Relationships>'
    ).encode()
    membros = {
        '[Content_Types].xml': manifesto,
        '_rels/.rels': relacoes,
        'word/document.xml': _DOCUMENTO.replace(b'a' * 1536, b'Controle'),
        **partes,
    }
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w', compression=zipfile.ZIP_STORED) as pacote:
        for nome, dados in membros.items():
            pacote.writestr(nome, dados)
    return stream.getvalue()


@pytest.mark.parametrize('verificar', [False, True])
@pytest.mark.parametrize('nome_zip', ['word/media/%61.png', 'word/media/a.png'])
@pytest.mark.parametrize('orcamento', ['parte', 'total'])
def test_R6_override_xml_literal_e_decodificado_contam(nome_zip, verificar, orcamento):
    dados = _pacote({nome_zip: _DOCUMENTO}, [('word/media/%61.png', _MAIN_XML)],
                    principal=nome_zip)
    limites = (LimitesDocx(max_parte_xml=1024) if orcamento == 'parte'
               else LimitesDocx(max_parte_xml=4096, max_total_xml=2048))
    with pytest.raises(FormatoRecusado) as exc:
        detectar_formato(dados, 'entrada.docx', limites=limites,
                         verificar_descompressao=verificar)
    assert exc.value.motivo is MotivoPedido.PACOTE_EXCEDE_LIMITES


@pytest.mark.parametrize('verificar', [False, True])
@pytest.mark.parametrize('tipo', ['image/png', _MAIN_XML])
def test_R6_alias_ambiguo_fecha_excecao_de_midia(verificar, tipo):
    # Ambos os membros existem: leitores podem resolver o mesmo Override de
    # maneiras distintas, inclusive quando ele declara imagem.
    dados = _pacote({'word/media/%61.png': _png(), 'word/media/a.png': _png()},
                    [('word/media/%61.png', tipo)])
    with pytest.raises(FormatoRecusado) as exc:
        detectar_formato(dados, 'entrada.docx', limites=LimitesDocx(max_parte_xml=1024),
                         verificar_descompressao=verificar)
    assert exc.value.motivo is MotivoPedido.PACOTE_EXCEDE_LIMITES


@pytest.mark.parametrize('verificar', [False, True])
@pytest.mark.parametrize('nome', ['word/media/foto.png', 'word/media/%61.png'])
def test_R6_imagem_legitima_sem_ambiguidade_preserva_excecao(nome, verificar):
    dados = _pacote({nome: _png()}, [(nome, 'image/png')])
    assert detectar_formato(
        dados, 'controle.docx', limites=LimitesDocx(max_parte_xml=1024),
        verificar_descompressao=verificar,
    ) is FormatoDocumento.DOCX


@pytest.mark.parametrize('verificar', [False, True])
def test_R6_colisao_de_caixa_fecha_excecao_de_midia(verificar):
    dados = _pacote({'word/media/a.png': _png(), 'word/media/A.png': _png()}, [])
    with pytest.raises(FormatoRecusado) as exc:
        detectar_formato(dados, 'entrada.docx', limites=LimitesDocx(max_parte_xml=1024),
                         verificar_descompressao=verificar)
    assert exc.value.motivo is MotivoPedido.PACOTE_EXCEDE_LIMITES
