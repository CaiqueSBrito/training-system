"""Verificações de consistência operacional do runbook de produção (DEP-RUN-001).

Arquivo separado de `infra/tests/test_dep_jornada_prod.py` (congelado em G3) para
garantir que todas as invocações de `restaurar-host.sh` e procedimentos de chave
privada `age` e rotação de senha em `docs/operacao/deploy.md` permaneçam alinhados.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
RUNBOOK_DEPLOY = REPO_ROOT / "docs" / "operacao" / "deploy.md"


def _extract_fenced_blocks(markdown_text: str) -> list[tuple[int, int, str]]:
    """Retorna (start_pos, end_pos, body) de cada bloco de código cercado por ```."""
    pattern = re.compile(r"```[^\n]*\n(.*?)```", re.DOTALL)
    return [(m.start(), m.end(), m.group(1)) for m in pattern.finditer(markdown_text)]


def _section_for_offset(markdown_text: str, offset: int) -> tuple[str, str]:
    """Retorna (titulo_secao, conteudo_secao) da seção ### que contém offset."""
    headings = list(re.finditer(r"^###\s+(.+)$", markdown_text, re.MULTILINE))
    for idx, match in enumerate(headings):
        start = match.start()
        end = headings[idx + 1].start() if idx + 1 < len(headings) else len(markdown_text)
        if start <= offset < end:
            return match.group(1).strip(), markdown_text[start:end]
    return ("", markdown_text)


def test_runbook_nao_usa_tmp_para_chave_privada_age() -> None:
    """Nenhuma seção do runbook pode apontar BACKUP_AGE_IDENTITY_FILE para /tmp/backup-age.key."""
    text = RUNBOOK_DEPLOY.read_text(encoding="utf-8")
    assert "/tmp/backup-age.key" not in text, (
        "Runbook ainda referencia /tmp/backup-age.key; use /run/training-restore/backup-age.key "
        "com dono 70:70 e modo 0400."
    )


def test_toda_chamada_restaurar_host_tem_preparo_uid70_e_conferencia_previa() -> None:
    """Toda chamada a restaurar-host.sh em bloco de comando deve ser precedida por preparo 70:70/0400 e pré-checagem."""
    text = RUNBOOK_DEPLOY.read_text(encoding="utf-8")
    blocks = _extract_fenced_blocks(text)
    restore_blocks = [(s, e, body) for s, e, body in blocks if "restaurar-host.sh" in body]
    assert restore_blocks, "Esperado ao menos um bloco de comando chamando restaurar-host.sh em deploy.md"

    for start, end, body in restore_blocks:
        heading, section = _section_for_offset(text, start)
        sec_start = text.index(section)
        before_in_section = text[sec_start:start]
        after_in_section = text[end : sec_start + len(section)]

        assert "BACKUP_AGE_IDENTITY_FILE=/run/training-restore/backup-age.key" in body, (
            f"Chamada a restaurar-host.sh na seção '{heading}' deve usar "
            "BACKUP_AGE_IDENTITY_FILE=/run/training-restore/backup-age.key"
        )
        assert "install -d -o 70 -g 70 -m 0700 /run/training-restore" in before_in_section, (
            f"Chamada a restaurar-host.sh na seção '{heading}' não é precedida pela criação do diretório 0700 70:70"
        )
        assert "install -o 70 -g 70 -m 0400" in before_in_section, (
            f"Chamada a restaurar-host.sh na seção '{heading}' não é precedida pela instalação 0400 70:70 da chave"
        )
        assert "age -d -i /run/secrets/backup-age.key" in before_in_section, (
            f"Chamada a restaurar-host.sh na seção '{heading}' não é precedida pela pré-checagem "
            "não destrutiva de decifragem pelo UID 70"
        )
        assert "shred -u /run/training-restore/backup-age.key" in after_in_section, (
            f"Chamada a restaurar-host.sh na seção '{heading}' não é seguida pela destruição da chave temporária"
        )


def test_reversao_9_2_reutiliza_secao_7_4_sem_comando_divergente() -> None:
    """Seção 9.2 deve remeter à seção 7.4 (preparo, pré-checagem, restauração e destruição) sem comando divergente."""
    text = RUNBOOK_DEPLOY.read_text(encoding="utf-8")
    m = re.search(r"^###\s+9\.2\b.*?(?=^##\s|\Z)", text, re.MULTILINE | re.DOTALL)
    assert m, "Seção 9.2 ausente em docs/operacao/deploy.md"
    sec_9_2 = m.group(0)

    assert "7.4" in sec_9_2, "Seção 9.2 deve referenciar explicitamente os passos da seção 7.4"
    assert "/run/training-restore/backup-age.key" in sec_9_2
    assert "70:70" in sec_9_2 and "0400" in sec_9_2
    assert "pré-checagem" in sec_9_2.lower()
    assert "shred -u" in sec_9_2
    assert not _extract_fenced_blocks(sec_9_2), (
        "Seção 9.2 não deve duplicar bloco de comando divergente de restaurar-host.sh; deve reutilizar a seção 7.4"
    )


def test_rotacao_postgres_expande_no_conteiner_sem_senha_em_argv() -> None:
    """Seção 8.1 deve expandir variáveis dentro do contêiner app-postgres e usar \\password interativo."""
    text = RUNBOOK_DEPLOY.read_text(encoding="utf-8")
    m = re.search(r"^###\s+8\.1\b.*?(?=^###\s|\Z)", text, re.MULTILINE | re.DOTALL)
    assert m, "Seção 8.1 ausente em docs/operacao/deploy.md"
    sec_8_1 = m.group(0)

    assert 'psql -U "$APP_POSTGRES_ADMIN_USER"' not in sec_8_1
    assert "PASSWORD '<" not in sec_8_1
    assert "sh -c 'PGPASSWORD=\"$POSTGRES_PASSWORD\" exec psql -U \"$POSTGRES_USER\" -d postgres -c \"\\\\password $APP_POSTGRES_APP_USER\"'" in sec_8_1
