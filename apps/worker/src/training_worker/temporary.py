"""Arquivos privados; limpeza de resíduos sem remover jobs de processos vivos."""
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import shutil
import stat
import tempfile


def _root(path):
    root = Path(path)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = root.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid():
        raise ValueError('WORKER_TMPDIR deve ser diretório próprio, sem link')
    root.chmod(0o700)
    return root


@contextmanager
def _guard(root):
    fd = os.open(root/'.root.lock', os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def prepare_tmpdir(path):
    root = _root(path)
    with _guard(root):
        for entry in root.iterdir():
            if entry.name == '.root.lock':
                continue
            if entry.is_symlink() or not entry.is_dir():
                entry.unlink()
                continue
            fd = os.open(entry/'.live.lock', os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
            try:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    continue
                shutil.rmtree(entry)
            finally:
                os.close(fd)
    return root


@contextmanager
def private_job_directory(path):
    root = _root(path)
    with _guard(root):
        directory = Path(tempfile.mkdtemp(prefix='job-', dir=root))
        fd = os.open(directory/'.live.lock', os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX)
    try:
        yield directory
    finally:
        # Mantém o lock durante a remoção; outro processo só limpa após a morte.
        shutil.rmtree(directory, ignore_errors=True)
        os.close(fd)
