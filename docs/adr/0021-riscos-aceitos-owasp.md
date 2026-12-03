# ADR-0021 — Riscos aceitos da revisão OWASP: sem MFA na v1 e sem TLS na rede interna

Estado: **Aceita** (por delegação do humano, 2026-12-01: "Continue a implementação em loop, ate ter uma aplicação pronta para deploy, caso precise tomar decisões, considere as regras de negócio busque na internet algo e resolva de forma autônoma"; registro em `governanca/progresso/progresso.md`). Mudança `2026-12-01-deploy-producao`. Responde aos achados C4 (ASVS-02) e C10 (ASVS-07) de `governanca/mudancas/2026-12-01-deploy-producao/evidencias/T-042/consolidado.md`.

## Contexto

A revisão OWASP da T-042 mediu a aplicação contra o **ASVS 5.0, nível 2** (`evidencias/T-042/owasp-asvs-l2.md`). Nenhum achado foi crítico ou alto. Dois achados não têm correção dentro das regras do projeto sem decisão do humano, e o consolidado os encaminhou para registro de risco aceito:

- **C4 / ASVS-02 — sem MFA** (Média; ASVS 6.3.3, N2; Top 10 A07). As rotas de autenticação são cadastro, login, logout, `me` e troca de senha (ADR-0017, item 11). Quem obtém uma senha reutilizada ou vazada entra sem segundo fator e chega aos documentos e à linhagem do titular.
- **C10 / ASVS-07 — Postgres e Qdrant sem TLS** (Baixa; ASVS 12.3.1 e 12.3.3, N2). Em `infra/compose.prod.yaml`, a `api`, o `worker` e o `backup` falam com o Qdrant por `http://qdrant:6333` e com o Postgres sem `sslmode`. Só um contêiner já comprometido na rede `backend` leria a chave do Qdrant e as credenciais do Postgres em trânsito.

Restrições que pesam:

- **Sem dependência nova sem o humano** (regra dura 4, ADR-0007). TOTP precisa de uma biblioteca de OTP (por exemplo `pyotp`) e, no cliente, de geração de QR Code. WebAuthn precisa de uma biblioteca de verificação de asserções (por exemplo `webauthn`/`py_webauthn`) e de JavaScript no front. O `fastapi-users` está em modo manutenção e não traz MFA (ADR-0017, "Risco"). Escrever TOTP ou WebAuthn à mão, sem biblioteca, é código criptográfico de autenticação sem revisão externa, o oposto do que a ADR-0017 pediu.
- **Sem e-mail na v1** (ADR-0017, item 11): não há canal de recuperação. Um segundo fator sem códigos de recuperação nem e-mail tranca para sempre quem perder o dispositivo.
- **Dados de cada conta são do próprio titular**: cada pessoa envia os próprios documentos e só lê o que é seu (AUT-OWN-001; filtro por dono na linhagem e no Qdrant). Não há papéis, compartilhamento nem dados de terceiros na v1.
- **Topologia de host único** (ADR-0019): todos os contêineres rodam numa VM, ligados por redes bridge do Docker. As redes `backend`, `edge` e `observability` são `internal: true`; Postgres e Qdrant não publicam porta no host nem têm rota para fora. Papéis do Postgres separados (ADR-0020).
- **Operação por uma pessoa**: certificados internos para Postgres e Qdrant são mais uma CA, emissão e rotação a operar, num caminho que não sai da máquina.

## Decisão

Dois desvios do ASVS 5.0 nível 2 ficam **aceitos** para a v1, com as mitigações e os gatilhos de revisão abaixo. Cada desvio continua marcado como `Falhou` na tabela de cobertura da T-042; esta ADR registra por que ele não bloqueia o deploy, não o converte em `Passou`.

### 1. C4 — v1 sem segundo fator (desvio do ASVS 6.3.3)

**Aceito**: a v1 autentica só por e-mail e senha. TOTP ou WebAuthn exigem dependência nova que só o humano aprova; a escolha entre eles fica para ele.

**Mitigações vigentes** (as que já valiam na ADR-0017 e as que a T-043 entrega):

| Mitigação | Onde | Contra o quê |
| --- | --- | --- |
| Limite de tentativas de login **por conta** (5 falhas) e **por origem** (20 falhas) em janela de 15 min, 429 mesmo com a senha certa | ADR-0017 item 8; `apps/api` (`login_max_failures_per_*`, `login_window_seconds`) | força bruta e *credential stuffing* em escala |
| **Senhas comuns recusadas** no cadastro e na troca de senha, por lista embarcada mais palavras do contexto, sem dependência nova | T-043 (C3, DEP-SEN-001) | senhas adivinháveis e as mais presentes em vazamentos |
| **Encerramento das outras sessões** pelo titular (`POST /auth/logout-all`, com CSRF); a troca de senha já apaga todos os tokens da conta | T-043 (C8); ADR-0017 item 5 | sessão de um invasor que já entrou continuar ativa |
| Cookie **`__Host-training_session`**: `Secure`, `HttpOnly`, `SameSite=Lax`, `Path=/`, sem `Domain`; token opaco, novo a cada login, guardado como SHA-256 | ADR-0017 itens 3 e 4; ADR-0019 | roubo de sessão por script, subdomínio irmão ou fixação |
| Sessão com **vida máxima** de 7 dias e **inatividade** de 1 h | `apps/api` (`session_lifetime_seconds`, `session_idle_seconds`) | cookie roubado valendo por tempo indefinido |
| Registro de eventos de segurança (login com sucesso e falha, 429, troca de senha, logout) | T-043 (C1, DEP-AUD-001) | invasão sem trilha para o titular ou o operador investigar |

Enquanto a T-043 não for aceita, valem só as mitigações da ADR-0017 e da sessão; por isso o aceite deste item pressupõe a T-043 aceita antes do deploy público.

**Gatilho de revisão** (gera ADR nova que substitui este item): basta um destes:

- a aplicação passar a guardar ou mostrar **qualquer dado de terceiros além do próprio titular** (compartilhamento de documentos ou itens, turmas, papéis de administrador ou professor, contas de organização);
- **pedido do humano**.

O caminho previsto é TOTP com códigos de recuperação ou WebAuthn (passkeys), com a dependência aprovada pelo humano e sujeita à carência de 7 dias (ADR-0007). Se o `fastapi-users` precisar ser trocado para isso, vale o critério de saída da ADR-0017.

### 2. C10 — sem TLS entre os contêineres e o Postgres/Qdrant (desvio do ASVS 12.3.1 e 12.3.3)

**Aceito**: o tráfego da `api`, do `worker`, do `migrate` e do `backup` para o `app-postgres` e o `qdrant` segue em texto claro dentro da VM. O TLS externo continua obrigatório: só o Caddy publica porta, com HTTPS e HSTS (ADR-0019, item 3).

**Mitigações vigentes**:

| Mitigação | Onde | Contra o quê |
| --- | --- | --- |
| Redes `backend`, `edge` e `observability` com `internal: true`, **num único host**; o tráfego entre contêineres não sai da VM nem passa por rede física compartilhada | ADR-0019 item 2; `infra/compose.prod.yaml` | interceptação na rede do provedor ou de outro cliente |
| Postgres e Qdrant **sem porta no host** e sem rota para fora; administração só por `docker compose exec` | ADR-0019 item 2 | acesso direto aos bancos pela internet ou pela rede do provedor |
| **Chave do Qdrant obrigatória** (`QDRANT__SERVICE__API_KEY` e `QDRANT_API_KEY` com `${...:?}`): o compose não sobe sem ela | `infra/compose.prod.yaml` | um contêiner da rede `backend` consultar o Qdrant sem credencial |
| **Papéis do Postgres separados**: migração dona do esquema, execução só com DML | ADR-0020 | uma credencial de execução capturada alterar esquema, desligar gatilhos ou truncar tabelas |
| Contêineres `read_only`, `cap_drop: ALL`, `no-new-privileges`; segredos fora da imagem | `infra/compose.prod.yaml`; T-042, V13.4 | um contêiner comprometido escutar o tráfego dos outros (sem `NET_RAW`/`NET_ADMIN`) |

O risco que sobra é o de um contêiner da rede `backend` já comprometido, que de qualquer forma tem as próprias credenciais nas variáveis de ambiente; o TLS interno não o removeria.

**Gatilho de revisão** (gera ADR nova que substitui este item): **sair do host único**, qualquer passo do critério do item 5 da ADR-0019 que coloque o Postgres ou o Qdrant em outra máquina, serviço gerenciado ou rede que não seja uma bridge interna da mesma VM. A partir daí, conexão com `sslmode=verify-full` no Postgres e `https` com verificação de certificado no Qdrant são pré-requisito do deploy, não melhoria.

## Alternativas consideradas

| Opção | Por que não |
| --- | --- |
| Implementar TOTP agora com `pyotp` (ou WebAuthn com `py_webauthn`) | dependência nova, que só o humano aprova (regra 4); sem e-mail nem códigos de recuperação definidos, quem perde o dispositivo perde a conta; fica como caminho do gatilho |
| Escrever TOTP (RFC 6238) à mão, sem biblioteca | código criptográfico de autenticação sem revisão externa, contra o pedido da ADR-0017 de não escrever esses fluxos do zero |
| MFA por e-mail ou SMS | exige serviço de envio novo (fora da v1 pela ADR-0017); SMS é fator fraco pelo próprio OWASP (troca de chip, interceptação) |
| Ligar TLS no Postgres e no Qdrant agora, com CA interna | mais uma CA, emissão e rotação para um operador, num caminho que não sai da VM; não protege contra o atacante que sobra (contêiner da rede já comprometido, que tem as credenciais no ambiente); vira obrigatório no gatilho |
| Bloquear o deploy até cumprir 6.3.3 e 12.3.x | os dois achados são Média e Baixa, com mitigações em vigor; contraria a delegação de ter uma aplicação pronta para deploy |

## Consequências

- A aplicação **não cumpre integralmente o ASVS 5.0 N2**: 6.3.3, 12.3.1 e 12.3.3 continuam `Falhou` na cobertura da T-042, com este desvio registrado. Qualquer declaração de conformidade precisa citar esta ADR.
- A T-043 (senhas comuns, encerramento das outras sessões, eventos de segurança) passa a ser também mitigação desta ADR; voltar atrás em qualquer item dela reabre o C4.
- Os limites de tentativa e a vida da sessão não podem ser afrouxados sem rever este item 1.
- Qualquer proposta que traga compartilhamento, papéis ou dados de terceiros precisa, no G1, decidir o MFA antes de avançar.
- Qualquer proposta que tire o Postgres ou o Qdrant da VM única precisa trazer o TLS interno no mesmo escopo.
- A revisão de segurança periódica confere se os gatilhos dispararam.

## Fontes

- OWASP ASVS 5.0.0 (maio de 2025): V6 *Authentication*, requisito 6.3.3 (nível 2: acesso à aplicação por MFA ou combinação de fatores únicos); V12 *Secure Communication*, requisitos 12.3.1 (protocolo cifrado em toda conexão de entrada e saída, inclusive bancos de dados e middleware) e 12.3.3 (TLS entre os serviços internos baseados em HTTP, sem recair em texto claro). <https://github.com/OWASP/ASVS/releases/tag/v5.0.0>; <https://owasp.org/www-project-application-security-verification-standard/>
- OWASP Top 10:2021, A07 *Identification and Authentication Failures*. <https://owasp.org/Top10/A07_2021-Identification_and_Authentication_Failures/>
- OWASP Cheat Sheet Series, *Multifactor Authentication Cheat Sheet* (tipos de fator, fragilidade do SMS, recuperação). <https://cheatsheetseries.owasp.org/cheatsheets/Multifactor_Authentication_Cheat_Sheet.html>
- OWASP Cheat Sheet Series, *Transport Layer Security Cheat Sheet* (TLS também em conexões internas e de banco). <https://cheatsheetseries.owasp.org/cheatsheets/Transport_Layer_Security_Cheat_Sheet.html>
- Revisão do projeto: `governanca/mudancas/2026-12-01-deploy-producao/evidencias/T-042/owasp-asvs-l2.md` (ASVS-02, ASVS-07) e `consolidado.md` (C4, C10).
