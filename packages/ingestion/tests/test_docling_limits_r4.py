"""T-028 R4: limites Docling e errno explícito, antes do código."""
import errno
import pytest
from training_ingestion import DoclingParser, IngestionError
from training_ingestion.protocol import DurableIngestionProtocol


@pytest.mark.parametrize('code', [errno.EIO, errno.ENOSPC, errno.EAGAIN, errno.EMFILE, errno.ENFILE])
def test_R4_ingestion_resource_errno(code):
    assert DurableIngestionProtocol._failure_category(OSError(code, 'private')) == ('storage', None, True)


@pytest.mark.parametrize('code', [errno.ENAMETOOLONG, errno.EINVAL, errno.ENOENT, errno.EISDIR])
def test_R4_ingestion_deterministic_errno(code):
    assert DurableIngestionProtocol._failure_category(OSError(code, 'private')) == ('internal', None, False)


def test_R4_docling_receives_explicit_limits_and_rejects_partial():
    from docling.datamodel.base_models import ConversionStatus
    parser = DoclingParser(document_timeout=2, max_num_pages=3, max_file_size=4096)
    converter = parser._build_converter()
    from docling.datamodel.base_models import InputFormat
    assert converter.format_to_options[InputFormat.PDF].pipeline_options.document_timeout == 2
    class Partial:
        status = ConversionStatus.PARTIAL_SUCCESS
    class Conversion:
        def convert(self, source, **kwargs):
            assert kwargs['max_num_pages'] == 3 and kwargs['max_file_size'] == 4096
            return Partial()
    parser._converter = Conversion()
    with pytest.raises(IngestionError, match='falha_no_parse'):
        parser.parse(b'%PDF-\n%%EOF', 'documento.pdf', 'v')
