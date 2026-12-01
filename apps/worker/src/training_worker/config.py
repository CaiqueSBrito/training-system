"""Configuração do worker; orçamento padrão: fila 3+LISTEN 1, linhagem 2."""
from dataclasses import dataclass, field
import os
from pathlib import Path
import shlex

from sqlalchemy import URL
from training_contracts.documentos import LimitesDocx
from training_lineage.config import database_url as read_database_url


@dataclass(frozen=True)
class WorkerSettings:
    database_url: URL = field(repr=False)
    env_file: str = '.env'
    concurrency: int = 1
    docx_limits: LimitesDocx = field(default_factory=LimitesDocx)

    def __post_init__(self):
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
            concurrency=positive('WORKER_CONCURRENCY', 1), docx_limits=LimitesDocx(
                max_entradas=positive('WORKER_DOCX_MAX_ENTRADAS', 1000),
                max_total_descomprimido=positive('WORKER_DOCX_MAX_TOTAL_BYTES', 128*1024*1024),
                max_razao=positive('WORKER_DOCX_MAX_RAZAO', 100)))
