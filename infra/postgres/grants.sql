-- Matriz de privilégios do papel de execução (ADR-0020 R2, DEP-BD-001).
-- Aplicada pelo serviço migrate conectado como papel de migração.
-- O identificador {app_role} é substituído via psycopg.sql.Identifier, nunca por interpolação de texto.

REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {app_role};
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM PUBLIC;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM {app_role};
REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA public FROM PUBLIC;
REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA public FROM {app_role};
ALTER DEFAULT PRIVILEGES FOR ROLE CURRENT_USER REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;

GRANT USAGE ON SCHEMA public TO {app_role};

-- Controle do Alembic
GRANT SELECT ON alembic_version TO {app_role};

-- Histórico imutável sem bloqueio de linha (somente leitura e inserção)
GRANT SELECT, INSERT ON
  canonical_text,
  canonical_span,
  chunk_provenance,
  embedding_input,
  ingestion_audit_event,
  chat_turn,
  chat_plan,
  chat_retrieval,
  chat_candidate,
  chat_item,
  chat_citation,
  chat_verdict,
  chat_input_audit,
  chat_generation_call,
  chat_generation_attempt,
  chat_rate_event
TO {app_role};

-- Histórico imutável bloqueado por linha (UPDATE somente para SELECT ... FOR UPDATE/FOR SHARE; gatilhos recusam alteração)
GRANT SELECT, INSERT, UPDATE ON
  document_version,
  chunk
TO {app_role};

-- Estado operacional com transições controladas
GRANT SELECT, INSERT, UPDATE ON
  document_request,
  ingestion_reservation,
  reconciliation_job,
  effective_chunk_decision,
  index_ack,
  chat_continuation,
  app_user
TO {app_role};

-- Estado efêmero com purga pela aplicação
GRANT SELECT, INSERT, UPDATE, DELETE ON
  auth_access_token,
  auth_attempt
TO {app_role};

GRANT SELECT, INSERT, DELETE ON
  document_request_content
TO {app_role};

-- Fila Procrastinate (funções rodam com direitos do invocador)
GRANT SELECT, INSERT, UPDATE, DELETE ON
  procrastinate_jobs,
  procrastinate_events,
  procrastinate_periodic_defers,
  procrastinate_workers
TO {app_role};

-- Sequências usadas nas inserções
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {app_role};

-- Funções da Procrastinate 3.12.0 chamadas pela biblioteca (ADR-0020 §3)
GRANT EXECUTE ON FUNCTION
  procrastinate_defer_jobs_v2,
  procrastinate_defer_periodic_job_v3,
  procrastinate_fetch_job_v2,
  procrastinate_finish_job_v1,
  procrastinate_retry_job_v2,
  procrastinate_cancel_job_v1,
  procrastinate_register_worker_v1,
  procrastinate_unregister_worker_v1,
  procrastinate_update_heartbeat_v1,
  procrastinate_prune_stalled_workers_v1
TO {app_role};
