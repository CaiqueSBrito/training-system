# Decisão local — T-037

Status: Passou (implementação e prova em `pytest.txt`; revisão independente pendente).

A recuperação usa HMAC-SHA256(API_CSRF_SECRET, token bruto de sessão), codificado em hexadecimal (64 caracteres). API_CSRF_SECRET é obrigatório, independente de API_ATTEMPT_KEY_SECRET, oculto no repr da configuração, carregado do ambiente ou `.env` e nunca devolvido ao cliente. Sua ausência ou valor vazio impede criar a configuração. Configurar o mesmo segredo em todas as réplicas; sua rotação altera o token derivado.

GET /auth/csrf autentica pela mesma dependência das demais rotas (sessão existente, usuário ativo, expiração absoluta e por inatividade), aplica a verificação de origem existente e devolve apenas csrf_token. Não cria cookie, sessão ou token persistido, nem modifica o CSRF já armazenado. A única escrita possível de autenticação é o toque periódico de atividade/purga já existente. Não há CORS habilitado; Origin divergente e Sec-Fetch-Site cross-site são recusados; clientes sem esses cabeçalhos seguem o contrato existente de clientes não navegador. O middleware aplica no-store também aos erros e métodos recusados.

Preservamos o esquema de armazenamento: novos logins devolvem o HMAC e gravam apenas SHA-256 desse valor na coluna csrf_token existente. O caso congelado `test_A10_only_session_and_csrf_digests_stored` exige esse digest; removê-lo quebraria um contrato aprovado. Não se armazena o token CSRF recuperável em texto puro. Nenhuma migração é necessária porque colunas, restrições e significado de digest permanecem iguais.

A validação aceita o digest do HMAC derivado **ou** o digest da coluna da própria sessão, calculando sempre as duas comparações com compare_digest em strings ASCII de tamanho fixo. Essa compatibilidade mantém os CSRF aleatórios emitidos antes da atualização e os tokens de outras abas válidos, mesmo após recuperar o novo HMAC. Conhecer apenas digests do banco não concede acesso: o cookie exige o bearer bruto e o CSRF enviado é novamente digerido. O token de outra sessão continua recusado. A recuperação não rotaciona tokens e requer somente GET autenticado, nunca POST.

Mudanças de upload: BytesIO acumula no máximo teto+1 bytes, entrega bytes via getvalue e fecha sem mais escritas. No CPython 3.13 usado pelo workspace, getvalue compartilha o buffer imutável; não existe conversão integral bytearray→bytes mantendo dois corpos. O novo caso de memória mede o pico durante a leitura de 20 MiB em blocos e exige menos de 1,6 vez o corpo; isso não mede as alocações posteriores do parser/driver. O middleware calcula o caminho pela especificação ASGI, removendo root_path somente na fronteira de segmento, sem import privado. UUID malformado é convertido manualmente e produz o mesmo 404 que UUID inexistente; 503 de upload publica modelo de detail e Retry-After opcional no OpenAPI.

Sem dependências novas, sem mudanças em casos congelados ou frontmatter. Revisões independentes Anthropic e seguranca-llm permanecem a cargo do coordenador; este documento não é revisão nem aceite.

## Ampliação A1/O2 da segurança da T-029

O coordenador acrescentou A1/O2 por mensagem Orca msg_332c3d57fa94 depois de a primeira prova passar (203 testes). A saída original está preservada em pytest-inicial.txt; pytest.txt registra uma execução da suíte após a ampliação, sem repetição para obter sucesso. Os novos casos estão em test_api_documentos_seguranca.py e foram escritos antes dessa correção.

Um conjunto de donos protegido por Lock admite no máximo um upload por dono neste processo, antes da aquisição da vaga global; tentativa adicional recebe 429 ingestoes_simultaneas sem ler o corpo. O finally libera dono e vaga em sucesso, recusa, timeout, desconexão ou cancelamento. O orçamento continua por processo, como o semáforo anterior; não é uma quota distribuída entre réplicas. Os limites persistidos continuam sendo revalidados sob trava no Postgres.

fail_after aplica prazo total à leitura do corpo, sem reiniciar a contagem a cada bloco. documents_body_timeout_seconds é inteiro positivo, padrão 60, configurável em .env/ambiente por DOCUMENTS_BODY_TIMEOUT_SECONDS ou API_DOCUMENTS_BODY_TIMEOUT_SECONDS (esta forma tem prioridade). Prazo estourado produz 408 sem persistir pedido, conteúdo ou job, libera as vagas e mantém no-store. O prazo cobre a recepção do corpo; autenticação, pré-checagem e persistência têm seus próprios limites existentes. X-File-Name precisa ser ASCII antes de decodificar percent-encoding; nomes Unicode legítimos continuam enviados como UTF-8 percent-encoded.

## Rodada R2 — reforço após revisão

Esta seção atualiza a decisão anterior: o token atual é HMAC-SHA256(API_CSRF_SECRET, b"csrf-v1:" + token bruto da sessão), em hexadecimal. O segredo exige pelo menos 32 bytes UTF-8 e não pode ser igual a API_ATTEMPT_KEY_SECRET; a validação se aplica tanto a configuração explícita quanto ao carregamento de ambiente/arquivo. Comprimento mínimo não garante entropia: o README orienta geração aleatória independente. A comparação de igualdade entre os segredos usa compare_digest em bytes.

A coluna de digest permanece inalterada: o token emitido antes do rótulo ou de uma rotação continua aceito somente na própria sessão pelo digest gravado. A recuperação passa a devolver o token com domínio; não sobrescreve o digest antigo, preservando as abas abertas. Logout, troca de senha e expiração mantêm a revogação existente.

N1 tem casos novos ASGI para http.disconnect após corpo parcial e CancelledError durante a leitura, com banco real, nenhum pedido/conteúdo/job persistido, conjunto de donos vazio, semáforo global liberado e upload seguinte bem-sucedido. Não foi necessário mudar o finally já existente. N2 mantém validação manual com 404 e publica format: uuid usando metadados públicos Path do FastAPI. N3 documenta no README segredo, recuperação e prazo. N4 padroniza API_DOCUMENTS_BODY_TIMEOUT_SECONDS no exemplo e na documentação; a grafia sem API_ permanece apenas alias legado, com prioridade da forma canônica.

A mensagem Orca msg_afd4698c86d3 autorizou por delegação do humano somente as duas atualizações incompatíveis no caso aprovado test_api_csrf_recuperacao.py (HMAC com rótulo e exemplos válidos de segredo com >=32 bytes); diff e hashes antigo/novo estão em alteracao-caso-r2.txt. Todos os demais arquivos aprovados permanecem intactos. Casos novos desta rodada foram escritos antes do código em test_api_csrf_r2.py.

A mesma mensagem retirou a contagem de 408 da rodada e proibiu migração: risco residual aceito pelo coordenador, sem atribuir uma decisão específica ao humano. Timeouts ainda não gastam a cota de envios por janela; múltiplas contas podem ocupar vagas globais até o prazo. O limite por dono e o prazo reduzem o cenário, sem eliminá-lo. Não há nova tabela ou persistência de eventos de timeout.
