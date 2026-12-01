"""ADR-0012: esquema Procrastinate 3.12.0 imutável, na cadeia da aplicação."""
from hashlib import sha256
from pathlib import Path
import re

from alembic import op
import sqlalchemy as sa

revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None
SCHEMA_SHA256 = '224a8d0fcaf5ff862aa7d9149169a1733687cf90a3b2494c630ae6d7a500e98b'


def schema():
    data = (Path(__file__).parents[1] / 'sql/procrastinate-3.12.0-schema.sql').read_bytes()
    if sha256(data).hexdigest() != SCHEMA_SHA256:
        raise ValueError('Esquema da fila com hash incompatível')
    return data.decode('utf-8')


def upgrade():
    # Cursor cru sem parâmetros: o arquivo contém várias instruções e sinais %.
    with op.get_bind().connection.driver_connection.cursor() as cursor:
        cursor.execute(schema())


def downgrade():
    conn = op.get_bind()
    conn.execute(sa.text('LOCK TABLE procrastinate_jobs IN ACCESS EXCLUSIVE MODE'))
    conn.execute(sa.text("""DO $$ BEGIN
      IF EXISTS (SELECT 1 FROM procrastinate_jobs WHERE status IN ('todo','doing')) THEN
        RAISE EXCEPTION 'jobs ativos impedem downgrade' USING ERRCODE='23514';
      END IF;
    END $$"""))
    sql = schema()
    # Lista fechada derivada do artefato fixado, nunca DROP por prefixo/CASCADE.
    # Esta função retorna o tipo composto implícito da tabela de jobs e deve
    # sair antes dela. As funções de trigger só saem depois das próprias tabelas.
    conn.exec_driver_sql('DROP FUNCTION procrastinate_fetch_job_v2(character varying[], bigint)')
    for table in ('procrastinate_events', 'procrastinate_periodic_defers',
                  'procrastinate_jobs', 'procrastinate_workers'):
        op.drop_table(table)
    names = list(dict.fromkeys(re.findall(r'CREATE(?: OR REPLACE)? FUNCTION\s+(procrastinate_\w+)', sql, re.I)))
    functions = conn.execute(sa.text("""SELECT p.proname, pg_get_function_identity_arguments(p.oid) AS args
      FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
      WHERE n.nspname=current_schema() AND p.proname = ANY(:names)"""), {'names': names}).all()
    quote = conn.dialect.identifier_preparer.quote
    for name, args in functions:
        conn.exec_driver_sql(f'DROP FUNCTION {quote(name)}({args})')
    for name in reversed(re.findall(r'CREATE TYPE\s+(procrastinate_\w+)', sql, re.I)):
        conn.exec_driver_sql(f'DROP TYPE {quote(name)}')
