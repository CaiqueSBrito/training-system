"""Pedido de documento enviado pelo usuário (mudança `2026-11-30-apps-worker-upload`).

Estados, motivos categóricos e respostas HTTP do pedido (DOC-EST-001, ADR-0014), e a
validação de formato pelo conteúdo usada pela API (415) e pelo worker (bomba de zip),
DOC-ENV-003. Só biblioteca padrão: nada é extraído para disco nem executado.
"""

from enum import StrEnum
import io
import re
import struct
from typing import Annotated, Self
import unicodedata
from uuid import UUID
import zipfile
import zlib

from pydantic import AfterValidator, AwareDatetime, ConfigDict, Field, PositiveInt, model_validator

from training_contracts.comum import Contrato, Identificador

MIB = 1024 * 1024
_RAZAO_A_PARTIR_DE = MIB
_BLOCO_LEITURA = 64 * 1024
_FIM_PDF_JANELA = 1024
_NOME_MAXIMO = 255
_EXTENSAO_MAXIMA = 16
_CATEGORIAS_REMOVIDAS = frozenset({"Cc", "Cf", "Cs", "Co", "Zl", "Zp"})
_CONTROLE_MARKDOWN = re.compile(r"[\x00-\x08\x0b\x0e-\x1f\x7f]")
_PARTES_XML = (".xml", ".rels")
# Fim do diretório central (APPNOTE 4.3.14-4.3.16).
_EOCD = b"PK\x05\x06"
_EOCD_TAMANHO = 22
_EOCD_JANELA = _EOCD_TAMANHO + 0xFFFF  # registro + maior comentário possível
_LOCALIZADOR64 = b"PK\x06\x07"
_LOCALIZADOR64_TAMANHO = 20
_EOCD64 = b"PK\x06\x06"
_EOCD64_MINIMO = 56
_CD_ENTRADA_FIXA = 46
_CD_TETO_VARIAVEL = 1024  # nome + extra + comentário por entrada do diretório central


class EstadoPedido(StrEnum):
    PENDENTE = "pendente"
    PROCESSANDO = "processando"
    PRONTO = "pronto"
    RECUSADO = "recusado"
    FALHOU = "falhou"

    @property
    def terminal(self) -> bool:
        return self in (EstadoPedido.PRONTO, EstadoPedido.RECUSADO, EstadoPedido.FALHOU)

    @property
    def ativo(self) -> bool:
        return not self.terminal


class FormatoDocumento(StrEnum):
    PDF = "pdf"
    DOCX = "docx"
    MARKDOWN = "markdown"

    @property
    def extensao(self) -> str:
        return _EXTENSOES[self][0]


_EXTENSOES = {
    FormatoDocumento.PDF: (".pdf",),
    FormatoDocumento.DOCX: (".docx",),
    FormatoDocumento.MARKDOWN: (".md", ".markdown"),
}


class MotivoPedido(StrEnum):
    """Motivo do pedido terminado em `recusado` ou `falhou` (design §10)."""

    FORMATO_NAO_SUPORTADO = "formato_nao_suportado"
    ARQUIVO_VAZIO = "arquivo_vazio"
    PACOTE_EXCEDE_LIMITES = "pacote_excede_limites"
    ARQUIVO_INVALIDO = "arquivo_invalido"
    DOCUMENTO_SEM_TEXTO = "documento_sem_texto"
    CONTEUDO_NAO_SUPORTADO = "conteudo_nao_suportado"
    INJECAO_DETECTADA = "injecao_detectada"
    INDISPONIBILIDADE_TEMPORARIA = "indisponibilidade_temporaria"
    ERRO_INTERNO = "erro_interno"


MOTIVOS_FALHOU: frozenset[MotivoPedido] = frozenset({
    MotivoPedido.INDISPONIBILIDADE_TEMPORARIA, MotivoPedido.ERRO_INTERNO})
MOTIVOS_RECUSADO: frozenset[MotivoPedido] = frozenset(MotivoPedido) - MOTIVOS_FALHOU


class MotivoRecusaEnvio(StrEnum):
    """Motivo do envio recusado antes de gravar (corpo de 400/413/415/429)."""

    TAMANHO_EXCEDIDO = "tamanho_excedido"
    FORMATO_NAO_SUPORTADO = "formato_nao_suportado"
    ARQUIVO_VAZIO = "arquivo_vazio"
    PACOTE_EXCEDE_LIMITES = "pacote_excede_limites"
    NOME_ARQUIVO_INVALIDO = "nome_arquivo_invalido"
    LIMITE_DE_ENVIOS = "limite_de_envios"
    INGESTOES_SIMULTANEAS = "ingestoes_simultaneas"


def normalizar_nome_arquivo(nome: str) -> str:
    """Nome de exibição seguro: sem caminho, NFC, sem controles, até 255 caracteres."""
    if not isinstance(nome, str):
        raise ValueError("nome de arquivo inválido")
    valor = re.split(r"[/\\]", nome)[-1]
    # Cada passo só encurta ou mantém; repete até estabilizar para ser idempotente
    # (ex.: o corte em 255 pode terminar em espaço ou mudar a forma NFC).
    while True:
        anterior = valor
        valor = unicodedata.normalize("NFC", valor)
        valor = "".join(c for c in valor if unicodedata.category(c) not in _CATEGORIAS_REMOVIDAS)
        valor = valor.strip().lstrip(". ").strip()
        valor = unicodedata.normalize("NFC", valor)
        if not valor:
            raise ValueError("nome de arquivo vazio")
        if len(valor) > _NOME_MAXIMO:
            haste, ponto, extensao = valor.rpartition(".")
            extensao = ponto + extensao
            if not haste or len(extensao) > _EXTENSAO_MAXIMA:
                haste, extensao = valor, ""
            valor = haste[:_NOME_MAXIMO - len(extensao)] + extensao
        if valor == anterior:
            return valor


def _nome_normalizado(nome: str) -> str:
    if normalizar_nome_arquivo(nome) != nome:
        raise ValueError("nome de arquivo não normalizado")
    return nome


NomeArquivo = Annotated[str, AfterValidator(_nome_normalizado),
                        Field(min_length=1, max_length=_NOME_MAXIMO,
                              description="Nome de exibição já normalizado (normalizar_nome_arquivo).")]


class RecusaEnvio(Contrato):
    motivo: MotivoRecusaEnvio


class DocumentoPedido(Contrato):
    """Estado de um pedido do próprio usuário; sem bytes, `sha256` nem dono."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    pedido_id: UUID
    nome_arquivo: NomeArquivo
    formato: FormatoDocumento
    tamanho_bytes: int = Field(ge=1)
    estado: EstadoPedido
    motivo: MotivoPedido | None = None
    document_version_id: Identificador | None = None
    criado_em: AwareDatetime
    atualizado_em: AwareDatetime

    @model_validator(mode="after")
    def _invariantes(self) -> Self:
        if self.estado is EstadoPedido.RECUSADO:
            if self.motivo not in MOTIVOS_RECUSADO:
                raise ValueError("pedido recusado exige motivo de recusa")
        elif self.estado is EstadoPedido.FALHOU:
            if self.motivo not in MOTIVOS_FALHOU:
                raise ValueError("pedido que falhou exige motivo de falha")
        elif self.motivo is not None:
            raise ValueError("motivo só em pedido recusado ou que falhou")
        if self.estado is EstadoPedido.PRONTO and self.document_version_id is None:
            raise ValueError("pedido pronto exige document_version_id")
        if self.estado is EstadoPedido.PENDENTE and self.document_version_id is not None:
            raise ValueError("pedido pendente não tem document_version_id")
        if self.atualizado_em < self.criado_em:
            raise ValueError("atualizado_em antecede criado_em")
        return self


class ListaDocumentos(Contrato):
    """Até 100 pedidos do usuário, mais recentes primeiro."""

    documentos: list[DocumentoPedido] = Field(max_length=100)


class LimitesDocx(Contrato):
    """Limites do pacote zip de um DOCX (design §11)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    max_entradas: PositiveInt = 1000
    max_total_descomprimido: PositiveInt = 128 * MIB
    max_razao: PositiveInt = 100
    max_parte_xml: PositiveInt = 32 * MIB
    max_total_xml: PositiveInt = 48 * MIB


class FormatoRecusado(Exception):
    """Conteúdo recusado; carrega só o motivo categórico."""

    def __init__(self, motivo: MotivoPedido):
        self.motivo = MotivoPedido(motivo)
        super().__init__(self.motivo.value)


def _extensao(nome_arquivo: str) -> str:
    ultimo = re.split(r"[/\\]", nome_arquivo)[-1]
    _, ponto, extensao = ultimo.rpartition(".")
    return (ponto + extensao).lower() if ponto else ""


class _FimForjado(Exception):
    """EOCD presente mas ambíguo ou inconsistente com o arquivo."""


def _fim_do_diretorio(dados: bytes, limites: LimitesDocx) -> None:
    """Confere EOCD/ZIP64 antes de o `zipfile` ler o diretório central (S3 da T-028).

    Limites excedidos → `pacote_excede_limites`; EOCD ausente → `formato_nao_suportado`;
    EOCD ambíguo ou inconsistente → `_FimForjado`.
    """
    inicio = max(0, len(dados) - _EOCD_JANELA)
    posicoes = [inicio + m.start() for m in re.finditer(re.escape(_EOCD), dados[inicio:])]
    if not posicoes:
        raise FormatoRecusado(MotivoPedido.FORMATO_NAO_SUPORTADO)
    validas = [p for p in posicoes if p + _EOCD_TAMANHO <= len(dados)
               and p + _EOCD_TAMANHO + struct.unpack_from("<H", dados, p + 20)[0] == len(dados)]
    # Uma assinatura dentro do comentário daria dois EOCD possíveis (leitores divergentes).
    if len(validas) != 1 or validas[0] != posicoes[-1]:
        raise _FimForjado
    posicao = validas[0]
    disco, disco_cd, entradas_disco, entradas, tamanho_cd, offset_cd, _ = struct.unpack_from(
        "<4H2LH", dados, posicao + 4)
    fim_cd = posicao
    if 0xFFFF in (disco, disco_cd, entradas_disco, entradas) or 0xFFFFFFFF in (tamanho_cd, offset_cd):
        localizador = posicao - _LOCALIZADOR64_TAMANHO
        if localizador < 0 or dados[localizador:localizador + 4] != _LOCALIZADOR64:
            raise _FimForjado
        disco_registro, registro, discos = struct.unpack_from("<LQL", dados, localizador + 4)
        if (disco_registro != 0 or discos > 1 or registro + _EOCD64_MINIMO > localizador
                or dados[registro:registro + 4] != _EOCD64):
            raise _FimForjado
        tamanho_registro = struct.unpack_from("<Q", dados, registro + 4)[0]
        if registro + 12 + tamanho_registro != localizador:
            raise _FimForjado
        disco, disco_cd, entradas_disco, entradas, tamanho_cd, offset_cd = struct.unpack_from(
            "<2L4Q", dados, registro + 16)
        fim_cd = registro
    if entradas > limites.max_entradas:
        raise FormatoRecusado(MotivoPedido.PACOTE_EXCEDE_LIMITES)
    if tamanho_cd > limites.max_entradas * (_CD_ENTRADA_FIXA + _CD_TETO_VARIAVEL):
        raise FormatoRecusado(MotivoPedido.PACOTE_EXCEDE_LIMITES)
    if (disco != 0 or disco_cd != 0 or entradas_disco != entradas
            or offset_cd + tamanho_cd != fim_cd or tamanho_cd < entradas * _CD_ENTRADA_FIXA):
        raise _FimForjado



def _xml_em_midia(pacote, candidatas):
    """Desclassifica mídia declarada XML; leitura incremental sem DTD/entidades.

    Só guarda nomes/extensões presentes no ZIP limitado. Manifesto inválido ou
    ambíguo fecha a exceção de mídia: todas as candidatas contam no teto XML.
    """
    from xml.parsers import expat
    from urllib.parse import unquote
    import posixpath
    nomes = {}
    for nome in candidatas:
        nomes.setdefault(nome.lower(), set()).add(nome)
    if any(len(grupo) > 1 for grupo in nomes.values()):
        return set(candidatas)
    extensoes = {nome.rsplit('.', 1)[-1].lower() for nome in candidatas}
    xml_nomes, xml_extensoes = set(), set()
    def forbid(*args):
        raise ValueError('Declaração XML não permitida')
    def start(name, attrs):
        tipo = attrs.get('ContentType', '').lower()
        eh_xml = tipo.endswith('+xml') or tipo in ('application/xml', 'text/xml')
        local = name.rsplit('}', 1)[-1]
        if local == 'Override':
            parte = attrs.get('PartName', '')
            # python-docx usa o nome literal; outros leitores podem decodificar
            # a URI. Nenhuma das correspondências pode escapar do orçamento.
            literal = posixpath.normpath(parte).lstrip('/').lower()
            decodificado = posixpath.normpath(unquote(parte)).lstrip('/').lower()
            literais = nomes.get(literal, set())
            decodificados = nomes.get(decodificado, set())
            if literais and decodificados and literais != decodificados:
                raise ValueError('Nome de parte ambíguo')
            if eh_xml:
                xml_nomes.update(literais | decodificados)
        elif local == 'Default' and eh_xml:
            extensao = attrs.get('Extension', '').lower()
            if extensao in extensoes:
                xml_extensoes.add(extensao)
    parser = expat.ParserCreate(namespace_separator='}')
    parser.StartElementHandler = start
    parser.StartDoctypeDeclHandler = forbid
    parser.EntityDeclHandler = forbid
    parser.ExternalEntityRefHandler = lambda *args: 0
    try:
        with pacote.open('[Content_Types].xml') as stream:
            while bloco := stream.read(_BLOCO_LEITURA):
                parser.Parse(bloco, False)
            parser.Parse(b'', True)
    except (ValueError, expat.ExpatError, zipfile.BadZipFile, OSError, RuntimeError, EOFError, zlib.error):
        return set(candidatas)
    return xml_nomes | {n for n in candidatas if n.rsplit('.', 1)[-1].lower() in xml_extensoes}


def _candidata_midia(nome):
    # Partes desconhecidas não recebem a exceção de mídia por chamar-se .bin.
    partes = nome.lower().split('/')
    return (len(partes) >= 3 and partes[:2] == ['word', 'media']
            and not any(p in ('', '.', '..') for p in partes) and '\\' not in nome
            and partes[-1].rsplit('.', 1)[-1] in {
                'png','jpg','jpeg','gif','bmp','tif','tiff','emf','wmf',
                'mp3','wav','mp4','mpeg','avi','mov','wmv','wma'})


def _verificar_docx(dados: bytes, limites: LimitesDocx, verificar_descompressao: bool) -> None:
    try:
        _fim_do_diretorio(dados, limites)
    except _FimForjado:
        # A API (modo declarado) só fala o vocabulário de MotivoRecusaEnvio.
        raise FormatoRecusado(MotivoPedido.ARQUIVO_INVALIDO if verificar_descompressao
                              else MotivoPedido.FORMATO_NAO_SUPORTADO) from None
    try:
        pacote = zipfile.ZipFile(io.BytesIO(dados))
        entradas = pacote.infolist()
    except (zipfile.BadZipFile, zipfile.LargeZipFile, ValueError, OSError,
            EOFError, NotImplementedError, UnicodeDecodeError):
        raise FormatoRecusado(MotivoPedido.FORMATO_NAO_SUPORTADO) from None
    nomes = {entrada.filename for entrada in entradas}
    if not {"[Content_Types].xml", "word/document.xml"} <= nomes:
        raise FormatoRecusado(MotivoPedido.FORMATO_NAO_SUPORTADO)
    for entrada in entradas:
        if entrada.flag_bits & 0x1 or entrada.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            raise FormatoRecusado(MotivoPedido.FORMATO_NAO_SUPORTADO)
    if len(entradas) > limites.max_entradas:
        raise FormatoRecusado(MotivoPedido.PACOTE_EXCEDE_LIMITES)
    if sum(entrada.file_size for entrada in entradas) > limites.max_total_descomprimido:
        raise FormatoRecusado(MotivoPedido.PACOTE_EXCEDE_LIMITES)
    # Todo membro não-mídia conta, independente da extensão. Mídia declarada
    # XML no manifesto também conta, inclusive se o nome parece uma imagem.
    candidatas = {e.filename for e in entradas if _candidata_midia(e.filename)}
    partes_xml = [e.file_size for e in entradas if e.filename not in candidatas]
    if any(t > limites.max_parte_xml for t in partes_xml) or sum(partes_xml) > limites.max_total_xml:
        raise FormatoRecusado(MotivoPedido.PACOTE_EXCEDE_LIMITES)
    if candidatas:
        xml_midia = _xml_em_midia(pacote, candidatas)
        partes_xml.extend(e.file_size for e in entradas if e.filename in xml_midia)
        if any(t > limites.max_parte_xml for t in partes_xml) or sum(partes_xml) > limites.max_total_xml:
            raise FormatoRecusado(MotivoPedido.PACOTE_EXCEDE_LIMITES)
    for entrada in entradas:
        if (entrada.file_size > _RAZAO_A_PARTIR_DE
                and entrada.file_size > limites.max_razao * max(entrada.compress_size, 1)):
            raise FormatoRecusado(MotivoPedido.PACOTE_EXCEDE_LIMITES)
    if not verificar_descompressao:
        return
    total = 0
    for entrada in entradas:
        lidos = 0
        try:
            with pacote.open(entrada) as membro:
                while bloco := membro.read(_BLOCO_LEITURA):
                    lidos += len(bloco)
                    total += len(bloco)
                    if lidos > entrada.file_size or total > limites.max_total_descomprimido:
                        raise FormatoRecusado(MotivoPedido.PACOTE_EXCEDE_LIMITES)
        except (zipfile.BadZipFile, zlib.error, EOFError, OSError, ValueError,
                NotImplementedError, RuntimeError):
            raise FormatoRecusado(MotivoPedido.ARQUIVO_INVALIDO) from None


def _verificar_markdown(dados: bytes) -> None:
    try:
        texto = dados.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise FormatoRecusado(MotivoPedido.FORMATO_NAO_SUPORTADO) from None
    if _CONTROLE_MARKDOWN.search(texto):
        raise FormatoRecusado(MotivoPedido.FORMATO_NAO_SUPORTADO)


def detectar_formato(dados: bytes, nome_arquivo: str, *, limites: LimitesDocx = LimitesDocx(),
                     verificar_descompressao: bool = False) -> FormatoDocumento:
    """Formato pelo conteúdo; a extensão precisa concordar. Recusa com `FormatoRecusado`.

    `verificar_descompressao=True` (worker) descomprime cada membro do DOCX em memória,
    contando os bytes reais, sem confiar nos tamanhos declarados.
    """
    if not dados:
        raise FormatoRecusado(MotivoPedido.ARQUIVO_VAZIO)
    if dados.startswith(b"%PDF-"):
        formato = FormatoDocumento.PDF
    elif dados.startswith(b"PK\x03\x04"):
        formato = FormatoDocumento.DOCX
    else:
        formato = FormatoDocumento.MARKDOWN
    if _extensao(nome_arquivo) not in _EXTENSOES[formato]:
        raise FormatoRecusado(MotivoPedido.FORMATO_NAO_SUPORTADO)
    if formato is FormatoDocumento.PDF:
        if b"%%EOF" not in dados[-_FIM_PDF_JANELA:]:
            raise FormatoRecusado(MotivoPedido.FORMATO_NAO_SUPORTADO)
    elif formato is FormatoDocumento.DOCX:
        _verificar_docx(dados, limites, verificar_descompressao)
    else:
        _verificar_markdown(dados)
    return formato
