"""Pedido e bytes; R4 alterada antes de qualquer aplicação em produção.

Somente bancos descartáveis existiam; attempt acrescentado para fencing por execução.
"""
from alembic import op

revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None

DDL = [r"""
CREATE TABLE document_request (
 request_id UUID PRIMARY KEY,
 owner_id TEXT NOT NULL,
 filename TEXT NOT NULL,
 format TEXT NOT NULL,
 size_bytes BIGINT NOT NULL,
 sha256 TEXT NOT NULL,
 state TEXT NOT NULL,
 reason TEXT,
 document_version_id TEXT REFERENCES document_version(document_version_id),
 job_id BIGINT NOT NULL,
 requeues INTEGER NOT NULL DEFAULT 0,
 attempt INTEGER NOT NULL DEFAULT 0 CONSTRAINT document_request_attempt CHECK (attempt >= 0),
 created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
 updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
 finished_at TIMESTAMPTZ,
 CONSTRAINT document_request_owner CHECK (owner_id ~ '[^[:space:]]'),
 CONSTRAINT document_request_filename CHECK (char_length(filename) BETWEEN 1 AND 255 AND filename !~ '[[:cntrl:]/\\]'),
 CONSTRAINT document_request_format CHECK (format IN ('pdf','docx','markdown')),
 CONSTRAINT document_request_size CHECK (size_bytes > 0),
 CONSTRAINT document_request_sha256 CHECK (sha256 ~ '^[0-9a-f]{64}$'),
 CONSTRAINT document_request_state CHECK (state IN ('pendente','processando','pronto','recusado','falhou')),
 CONSTRAINT document_request_reason CHECK (
   (state IN ('recusado','falhou')) = (reason IS NOT NULL) AND
   (state <> 'recusado' OR reason IN ('formato_nao_suportado','arquivo_vazio','pacote_excede_limites','arquivo_invalido','documento_sem_texto','conteudo_nao_suportado','injecao_detectada')) AND
   (state <> 'falhou' OR reason IN ('indisponibilidade_temporaria','erro_interno'))),
 CONSTRAINT document_request_version CHECK ((state <> 'pronto' OR document_version_id IS NOT NULL) AND (state <> 'pendente' OR document_version_id IS NULL)),
 CONSTRAINT document_request_requeues CHECK (requeues BETWEEN 0 AND 3),
 CONSTRAINT document_request_times CHECK (updated_at >= created_at AND (finished_at IS NULL OR finished_at >= created_at)),
 CONSTRAINT document_request_finished CHECK ((state IN ('pronto','recusado','falhou')) = (finished_at IS NOT NULL))
)
""", """
CREATE TABLE document_request_content (
 request_id UUID PRIMARY KEY REFERENCES document_request(request_id) ON DELETE CASCADE,
 content BYTEA NOT NULL,
 CONSTRAINT document_request_content_nonempty CHECK (octet_length(content) > 0)
)
""", """CREATE INDEX document_request_owner_created ON document_request(owner_id, created_at DESC, request_id)""",
"""CREATE INDEX document_request_active_owner ON document_request(owner_id) WHERE state IN ('pendente','processando')""",
"""
CREATE FUNCTION document_request_no_delete() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'pedido de documento imutável para exclusão' USING ERRCODE='23514'; END $$
""", """
CREATE FUNCTION document_request_transition() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='INSERT' THEN
   IF NEW.state <> 'pendente' OR NEW.requeues <> 0 THEN
     RAISE EXCEPTION 'pedido deve iniciar pendente' USING ERRCODE='23514';
   END IF;
   RETURN NEW;
 END IF;
 IF (NEW.request_id,NEW.owner_id,NEW.filename,NEW.format,NEW.size_bytes,NEW.sha256,NEW.created_at)
      IS DISTINCT FROM (OLD.request_id,OLD.owner_id,OLD.filename,OLD.format,OLD.size_bytes,OLD.sha256,OLD.created_at)
    OR OLD.state IN ('pronto','recusado','falhou') THEN
   RAISE EXCEPTION 'pedido de documento imutável' USING ERRCODE='23514';
 END IF;
 IF NEW.job_id IS DISTINCT FROM OLD.job_id THEN
   IF NEW.state <> 'pendente' OR NEW.requeues <> OLD.requeues+1 OR NEW.document_version_id IS NOT NULL OR NEW.attempt <> 0 THEN
     RAISE EXCEPTION 'reenfileiramento inválido' USING ERRCODE='23514';
   END IF;
 ELSIF NEW.attempt < OLD.attempt OR NEW.requeues <> OLD.requeues OR NOT (
      (OLD.state='pendente' AND NEW.state IN ('pendente','processando')) OR
      (OLD.state='processando' AND NEW.state IN ('processando','pronto','recusado','falhou')) OR
      (OLD.state='pendente' AND NEW.state='falhou' AND NEW.reason='erro_interno')) THEN
   RAISE EXCEPTION 'transição de pedido inválida' USING ERRCODE='23514';
 END IF;
 IF NEW.document_version_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM document_version v WHERE v.document_version_id=NEW.document_version_id AND v.owner_id=NEW.owner_id) THEN
   RAISE EXCEPTION 'versão fora do dono do pedido' USING ERRCODE='23514';
 END IF;
 NEW.updated_at=clock_timestamp();
 RETURN NEW;
END $$
""", """
CREATE FUNCTION document_request_integrity() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE r document_request%ROWTYPE; data BYTEA; id UUID;
BEGIN
 id=COALESCE(NEW.request_id,OLD.request_id);
 SELECT * INTO r FROM document_request WHERE request_id=id FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'pedido ausente' USING ERRCODE='23514'; END IF;
 SELECT content INTO data FROM document_request_content WHERE request_id=id;
 IF r.state IN ('pronto','recusado','falhou') THEN
   IF FOUND THEN RAISE EXCEPTION 'pedido terminal com conteúdo' USING ERRCODE='23514'; END IF;
 ELSE
   IF NOT FOUND OR octet_length(data) <> r.size_bytes OR encode(sha256(data),'hex') <> r.sha256 THEN
     RAISE EXCEPTION 'conteúdo do pedido inconsistente' USING ERRCODE='23514';
   END IF;
 END IF;
 RETURN NULL;
END $$
""",
"""CREATE TRIGGER document_request_transition BEFORE INSERT OR UPDATE ON document_request FOR EACH ROW EXECUTE FUNCTION document_request_transition()""",
"""CREATE TRIGGER document_request_no_delete BEFORE DELETE ON document_request FOR EACH ROW EXECUTE FUNCTION document_request_no_delete()""",
"""CREATE TRIGGER document_request_no_truncate BEFORE TRUNCATE ON document_request FOR EACH STATEMENT EXECUTE FUNCTION document_request_no_delete()""",
"""CREATE TRIGGER document_request_content_no_truncate BEFORE TRUNCATE ON document_request_content FOR EACH STATEMENT EXECUTE FUNCTION document_request_no_delete()""",
"""CREATE CONSTRAINT TRIGGER document_request_integrity AFTER INSERT OR UPDATE ON document_request DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION document_request_integrity()""",
"""CREATE CONSTRAINT TRIGGER document_request_content_integrity AFTER INSERT OR UPDATE OR DELETE ON document_request_content DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION document_request_integrity()""",
]


_ERRORS_0003 = "'provider','invalid_output','timeout','configuration','storage','conflict','stale_generation','legacy_insufficient','index_divergent'"


def error_checks(include_internal):
    allowed = _ERRORS_0003 + (",'internal'" if include_internal else '')
    for table, name, predicate in (
        ('ingestion_reservation', 'reservation_error', "phase='failed'"),
        ('reconciliation_job', 'job_error', "state IN ('retry','blocked')"),
    ):
        op.drop_constraint(name, table, type_='check')
        op.create_check_constraint(name, table,
            f'({predicate})=(error_code IS NOT NULL) AND (error_code IS NULL OR error_code IN ({allowed}))')


def upgrade():
    error_checks(include_internal=True)
    for statement in DDL:
        op.execute(statement)


def downgrade():
    op.execute('LOCK TABLE document_request IN ACCESS EXCLUSIVE MODE')
    op.execute("""DO $$ BEGIN IF EXISTS(SELECT 1 FROM document_request) THEN
      RAISE EXCEPTION 'pedidos existentes impedem downgrade' USING ERRCODE='23514';
    END IF; END $$""")
    # O código internal não existe no esquema 0003: recusa perda/reescrita de história.
    for table in ('ingestion_reservation', 'reconciliation_job'):
        op.execute(f"DO $$ BEGIN IF EXISTS(SELECT 1 FROM {table} WHERE error_code='internal') THEN RAISE EXCEPTION 'erro interno persistido impede downgrade' USING ERRCODE='23514'; END IF; END $$")
    error_checks(include_internal=False)
    op.drop_table('document_request_content')
    op.drop_table('document_request')
    for name in ('document_request_integrity', 'document_request_transition', 'document_request_no_delete'):
        op.execute(f'DROP FUNCTION {name}()')
