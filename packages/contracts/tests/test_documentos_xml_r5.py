"""N2: parte XML disfarçada por extensão não escapa ao orçamento."""
import io
import zipfile

import pytest
from training_contracts.documentos import detectar_formato, LimitesDocx, FormatoRecusado, MotivoPedido


def package(parts):
    stream=io.BytesIO()
    manifest=b'''<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
      <Override PartName="/word/x.bin" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
      <Override PartName="/word/media/disfarce.png" ContentType="application/xml"/>
      <Default Extension="bin" ContentType="application/xml"/>
    </Types>'''
    with zipfile.ZipFile(stream,'w',compression=zipfile.ZIP_STORED) as z:
        for name,data in {'[Content_Types].xml':manifest,'word/document.xml':b'<d/>',**parts}.items():
            z.writestr(name,data)
    return stream.getvalue()


@pytest.mark.parametrize('verify', [False,True])
@pytest.mark.parametrize('part', ['word/x.bin','word/media/disfarce.png','word/outro.dat'])
def test_R5_xml_budget_counts_nonmedia_and_declared_xml(part, verify):
    with pytest.raises(FormatoRecusado) as exc:
        detectar_formato(package({part:b'<d>'+b'a'*2048+b'</d>'}), 'a.docx',
            limites=LimitesDocx(max_parte_xml=1024), verificar_descompressao=verify)
    assert exc.value.motivo == MotivoPedido.PACOTE_EXCEDE_LIMITES


def test_R5_xml_total_counts_hidden_parts():
    with pytest.raises(FormatoRecusado) as exc:
        detectar_formato(package({'word/a.bin':b'a'*900,'word/b.bin':b'b'*900}), 'a.docx',
                         limites=LimitesDocx(max_parte_xml=2048,max_total_xml=2048))
    assert exc.value.motivo == MotivoPedido.PACOTE_EXCEDE_LIMITES
