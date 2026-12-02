"""Configuração do worker; orçamento padrão: fila 3+LISTEN 1, linhagem 2."""
from dataclasses import dataclass, field
import os
import tempfile
from pathlib import Path
import shlex

from sqlalchemy import URL
from training_contracts.documentos import LimitesDocx
from training_ingestion.protocol import LEASE_SECONDS
from training_lineage.config import database_url as read_database_url


@dataclass(frozen=True)
class WorkerSettings:
    database_url: URL = field(repr=False)
    env_file: str = '.env'
    concurrency: int = 1
    docx_limits: LimitesDocx = field(default_factory=LimitesDocx)

    memory_bytes: int = 4*1024**3
    address_space_bytes: int = 16*1024**3
    cpu_seconds: int = 300
    file_bytes: int = 20*1024**2
    wall_seconds: int = 600
    document_timeout: int = 300
    max_num_pages: int = 1000
    max_file_size: int = 20*1024**2
    tmpdir: str = field(default_factory=lambda: str(Path(tempfile.gettempdir())/f'training-worker-{os.getuid()}'))

    def __post_init__(self):
        if any(type(v) is not int or v <= 0 for v in (self.memory_bytes, self.address_space_bytes, self.cpu_seconds, self.file_bytes, self.wall_seconds, self.document_timeout, self.max_num_pages, self.max_file_size)):
            raise ValueError('Limites do worker devem ser inteiros positivos')
        if self.cpu_seconds >= self.wall_seconds:
            raise ValueError('WORKER_CPU_SECONDS deve ser menor que WORKER_WALL_SECONDS')
        if self.wall_seconds >= LEASE_SECONDS:
            raise ValueError(f'WORKER_WALL_SECONDS deve ser menor que a lease de ingestão ({LEASE_SECONDS} s)')
        if type(self.concurrency) is not int or self.concurrency <= 0:
            raise ValueError('WORKER_CONCURRENCY deve ser inteiro positivo')

    @classmethod
    def from_env(cls, env_file='.env'):
        values = {}
        path = Path(env_file)
        if path.is_file():
            for line in path.read_text().splitlines():
                key, sep, value = line.strip().removeprefix('export ').partition('=')
                if sep and key.strip().startswith('WORKER_'):
                    try:
                        values[key.strip()] = ' '.join(shlex.split(value, comments=True))
                    except ValueError:
                        raise ValueError('Configuração WORKER inválida') from None
        values.update({k: v for k, v in os.environ.items() if k.startswith('WORKER_')})
        def positive(name, default):
            try:
                value = int(values.get(name, default))
                if value <= 0:
                    raise ValueError()
                return value
            except (TypeError, ValueError):
                raise ValueError(f'{name} deve ser inteiro positivo') from None
        return cls(database_url=read_database_url(env_file), env_file=str(env_file),
            memory_bytes=positive('WORKER_MEMORY_BYTES', 4*1024**3),
            address_space_bytes=positive('WORKER_ADDRESS_SPACE_BYTES', 16*1024**3),
            cpu_seconds=positive('WORKER_CPU_SECONDS', 300), file_bytes=positive('WORKER_FILE_BYTES', 20*1024**2),
            wall_seconds=positive('WORKER_WALL_SECONDS', 600), document_timeout=positive('WORKER_DOCUMENT_TIMEOUT', 300),
            max_num_pages=positive('WORKER_MAX_NUM_PAGES', 1000), max_file_size=positive('WORKER_MAX_FILE_SIZE', 20*1024**2),
            tmpdir=values.get('WORKER_TMPDIR', str(Path(tempfile.gettempdir())/f'training-worker-{os.getuid()}')),
            concurrency=positive('WORKER_CONCURRENCY', 1), docx_limits=LimitesDocx(
                max_entradas=positive('WORKER_DOCX_MAX_ENTRADAS', 1000),
                max_total_descomprimido=positive('WORKER_DOCX_MAX_TOTAL_BYTES', 128*1024*1024),
                max_razao=positive('WORKER_DOCX_MAX_RAZAO', 100)))
