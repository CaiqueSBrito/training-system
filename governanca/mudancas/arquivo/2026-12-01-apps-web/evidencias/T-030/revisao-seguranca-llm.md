Revisor: subagente `security-reviewer` (papel `seguranca-llm`), somente leitura, commit ce2b432, 2026-12-01.

# Revisão de segurança — T-030

**Veredito: Falhou.** Quatro achados de segurança identificados por inspeção estática: um de risco alto e três médios. Há também lacunas de endurecimento.

Revisão somente leitura, sem testes, execução de payloads, chamadas de rede ou leitura de `.env`. Os caminhos de execução abaixo foram rastreados no código; seus impactos em execução são **[INFERENCE]**, não reproduções.

## Achados

### S1 — Alto: corpo ilimitado é acumulado antes da autenticação

**Local:** `apps/web/src/app/api/[...path]/route.ts:49-50`.

Qualquer cliente pode enviar um `POST`, `PUT`, `PATCH` ou `DELETE` com corpo grande. O proxy executa `await request.arrayBuffer()` integralmente **antes de encaminhar a requisição à API**, sem verificar tamanho declarado nem contar bytes durante a leitura.

**Caminho:** corpo controlado pelo cliente → acumulação integral na memória do Next → só depois autenticação e limites da API.

**Risco:** **[INFERENCE]** requisições grandes ou concorrentes podem esgotar a memória e indisponibilizar a aplicação. Os limites de documentos e chat da API chegam tarde para proteger esse processo.

**Correção:** limitar tamanho declarado e bytes efetivamente recebidos, interrompendo com `413` antes de acumular além do teto. Preferir encaminhamento com fluxo limitado, sem buffer integral.

**Aplicabilidade:** quando a rota proxy do Next recebe tráfego. A topologia prevista na ADR-0019 encaminha `/api/*` diretamente pelo Caddy, reduzindo essa exposição em produção; isso não corrige a rota.

### S2 — Médio: cabeçalhos encaminhados forjáveis contornam limite por origem

**Local:** `apps/web/src/app/api/[...path]/route.ts:34-39`.

O proxy copia `X-Forwarded-For` e `X-Forwarded-Proto` recebidos sem reconstruí-los a partir de uma origem confiável. O Next instalado preserva valores existentes desses cabeçalhos.

O contrato da T-030 orienta confiar no proxy local mediante `--proxy-headers --forwarded-allow-ips=127.0.0.1`. Nesse arranjo, o Uvicorn aceita o `X-Forwarded-For` repassado, e a API utiliza `request.client.host` como chave dos limites por origem.

**Caminho:** cabeçalho escolhido pelo cliente → proxy local confiável → endereço ASGI falsificado → contadores de autenticação/cadastro.

**Risco:** **[INFERENCE]** rotação do endereço declarado contorna o orçamento por origem, especialmente o limite de cadastro. O limite independente por conta permanece aplicável ao login.

**Correção:** remover os cabeçalhos de encaminhamento fornecidos por clientes não confiáveis e reconstruir os necessários a partir do salto autenticado. Definir uma única fronteira de confiança entre borda, Next e API; não basta confiar no endereço do processo Next.

**Aplicabilidade:** caminho de proxy da T-030. A ADR-0019 prevê outro caminho em produção, com Caddy sobrescrevendo esses cabeçalhos.

### S3 — Médio: redirecionamento aberto após login

**Locais:**
- `apps/web/src/api/client.ts:63-67`
- `apps/web/src/components/auth/LoginForm.tsx:74-75`

`sanitizeNextPath` rejeita URLs absolutas e prefixos `//`, mas aceita barra invertida e controles.

Por exemplo, `proximo=%2F%5Cdestino.example` resulta em `/\destino.example`. Esse valor passa pela validação. A navegação do Next resolve o endereço com `new URL(...)`, reconhece a origem externa e efetua navegação completa.

**Caminho:** parâmetro `proximo` controlado no link → validação incompleta → `router.replace` → navegação externa.

**Risco:** **[INFERENCE]** um link de entrada legítimo pode conduzir o usuário a um domínio do atacante imediatamente após autenticar, favorecendo phishing. Não foi identificado envio do cookie de sessão ao destino externo.

**Correção:** rejeitar barras invertidas e caracteres de controle; resolver o endereço contra a origem pública e exigir igualdade de origem. Encaminhar somente o caminho, query e fragmento normalizados, ou usar uma lista de destinos internos permitidos.

### S4 — Médio: “Sair” pode deixar a sessão autenticada ativa

**Locais:**
- `apps/web/src/components/auth/AccountHeader.tsx:17-29`
- `apps/web/src/components/auth/PublicOnlyShell.tsx:14-18`
- `apps/web/src/api/csrf.ts:6-17`

O logout limpa o token CSRF e navega para a entrada mesmo em `403`, outros erros HTTP ou falha de rede. Isso não comprova que a API revogou a sessão.

Existe um gatilho determinístico: após recarregar a aba, o cookie continua válido, mas o CSRF em memória desaparece. O logout sai sem token, recebe `403` e não revoga a sessão. Ao chegar à entrada, `PublicOnlyShell` consulta `/users/me` e redireciona novamente para documentos, pois o cookie continua autenticado.

**Caminho:** perda do CSRF ou falha do logout → tratamento como saída concluída → cookie/sessão sobreviventes → reutilização da conta.

**Risco:** **[INFERENCE]** a ação “Sair” não encerra efetivamente o acesso, relevante em dispositivos compartilhados. A reautenticação indicada pela interface também é impedida pelo redirecionamento automático.

**Correção:** considerar a saída concluída somente após revogação confirmada ou resposta de sessão já inválida. Em falha, informar explicitamente que a sessão permanece aberta. Implementar recuperação segura do CSRF ou reautenticação que continue acessível com cookie válido, preservando o armazenamento exclusivamente em memória.

## Outros controles revisados

| Controle | Resultado estático |
|---|---|
| **SSRF/proxy aberto** | **Passou:** conexão usa hostname e porta da configuração do servidor. Caminho e query não selecionam outro destino; o transporte não segue redirecionamentos automaticamente. |
| **Path traversal** | **Passou:** segmentos são codificados individualmente; não foi identificado caminho capaz de alterar o destino da conexão. A seleção de rotas da própria API já é permitida pelo catch-all. |
| **Protocolo do upstream** | Não há validação explícita permitindo somente `http:`/`https:`. O valor vem da configuração, não do usuário; não constitui SSRF demonstrado. Recomenda-se falhar na configuração inválida. |
| **Cookie/Set-Cookie** | **Passou:** o proxy preserva os valores e os atributos, inclusive respostas com múltiplos `Set-Cookie`. A API configura `__Host-training_session`, `Secure`, `HttpOnly`, `SameSite=Lax`, `Path=/` e nenhum `Domain`. |
| **Host** | Preservado intencionalmente para a comparação de origem da API. Não altera o hostname da conexão upstream. Não foi identificado bypass de CSRF por Host controlável pelo navegador. |
| **Hop-by-hop** | **Falhou — higiene do proxy:** a lista estática é removida, mas não os cabeçalhos adicionais nomeados por `Connection`, nas duas direções. Não foi encontrado impacto explorável concreto neste contrato; não classificado como request smuggling. |
| **SSE** | **Passou:** resposta encaminhada por stream, sem aguardar seu término. O Next instalado descarrega os blocos inclusive com compressão. Estado da resposta é local à requisição; nenhum compartilhamento entre usuários identificado. Falta propagar contrapressão ao fluxo Node upstream. |
| **CSRF em memória** | **Passou:** variável de módulo, sem persistência em armazenamento do navegador ou cookie legível. Middleware adiciona o token aos métodos mutáveis quando disponível. A recuperação após reload falha conforme S4. |
| **Enumeração no login** | **Passou:** credenciais inválidas usam a mesma mensagem; `429` é genérico. |
| **Enumeração no cadastro** | A distinção existe, mas é risco expressamente aceito na ADR-0017, item 9. O contorno do limite que contém esse risco está em S2. |
| **XSS/texto puro** | **Passou:** conteúdo dinâmico é interpolado como texto React. Nenhum sink HTML/markdown identificado. Há restrições ESLint para `dangerouslySetInnerHTML` e `innerHTML`. |
| **Flags administrativas no cadastro** | Sem elevação identificada: embora o formulário envie flags, a API cria o usuário com `safe=True`. |

## Cabeçalhos de segurança

**Falhou — endurecimento ausente em `apps/web/next.config.ts:5-16`.**

Não há configuração de CSP, `frame-ancestors`, `X-Frame-Options`, `Referrer-Policy` ou `X-Content-Type-Options`. O layout também não define política equivalente.

Recomendações:

- CSP compatível com Next, incluindo `frame-ancestors 'none'`, `object-src 'none'` e `base-uri 'self'`;
- `X-Frame-Options: DENY` como compatibilidade adicional;
- `Referrer-Policy: strict-origin-when-cross-origin` ou política mais restritiva;
- `X-Content-Type-Options: nosniff`.

A falta desses cabeçalhos não foi usada para presumir XSS ou exploração de clickjacking. A presença efetiva deles na borda publicada **não foi verificada**.

## Build, segredos e dependências

- **Passou — configuração estática:** nenhum segredo ou variável `NEXT_PUBLIC_*` sensível identificado nos arquivos revisados. `TRAINING_API_ORIGIN` é utilizado no servidor.
- **Passou — configuração estática:** source maps de navegador em produção não estão habilitados; o padrão da versão instalada é `productionBrowserSourceMaps: false`.
- **Não executado:** inspeção de um artefato final de produção e de suas respostas HTTP.
- Dependências principais conferidas no lockfile: **Next 16.4.6**, **React/React DOM 19.3.1**, **openapi-fetch 0.17.0**.
- O lockfile marca **ESLint 9.39.5 como não suportado** (`apps/web/package-lock.json:3729-3734`). É risco de manutenção da ferramenta de desenvolvimento, não evidência de vulnerabilidade explorável.
- **Não executado:** consulta atualizada a CVEs/advisories ou auditoria online, proibida pelo escopo. Portanto, este relatório **não certifica ausência de vulnerabilidades conhecidas** nas dependências.

## Cobertura e conclusão

Revisados o proxy, configuração Next, cliente/CSRF, todas as páginas e componentes de autenticação, layout, CSS, manifesto, entradas relevantes do lockfile e contrato gerado. Foram consultados os controles correspondentes da API, as ADRs e trechos locais do framework necessários para rastrear os caminhos descritos.

**Correções necessárias antes do aceite:** S1–S4. Nenhum arquivo foi alterado; nenhum teste ou build foi executado.