# Reavaliação de segurança — N2-R5 / R6

## Veredito: **Passou**

**Achados: []**

O vetor `word/media/%61.png` está corrigido no código revisado. Não identifiquei divergência remanescente com o python-docx que permita contornar os limites de XML nessa superfície.

### Conferência da correção

Referências em `packages/contracts/src/training_contracts/documentos.py`:

| Controle | Local | Resultado |
|---|---|---|
| Preserva correspondências literal e decodificada do `Override.PartName` | `:286-293` | **Passou.** O membro literal `%61.png` agora entra no orçamento quando declarado XML, mesmo sem existir `a.png`. |
| Fecha a exceção quando nomes literal e decodificado apontam para membros distintos | `:288-291,308-309` | **Passou.** A ambiguidade faz todas as candidatas contarem como XML, inclusive quando o Override declara imagem. |
| Fecha a exceção em colisões de caixa | `:269-273` | **Passou.** Não há mais escolha de apenas um membro por sobrescrita no mapa normalizado. |
| Aplica limites por parte e acumulados | `:348-356` | **Passou.** As partes reclassificadas entram nos dois tetos, antes do retorno do modo declarado. |
| Mantém tratamento de `Default` XML e manifesto inválido | `:294-309` | **Passou.** Extensões XML contam; falhas de interpretação fecham a exceção. |

### Compatibilidade com o consumidor

O python-docx usa o nome literal do Override e do membro ZIP, preservando percent-encoding. Seu mapa de content types compara nomes com `lower()`.

A R6 contempla essa correspondência literal, além da alternativa decodificada. Como candidatas de mídia já excluem componentes vazios, `.` e `..`, a normalização aplicada não elimina uma correspondência literal válida dessas candidatas. Colisões de caixa deixam de produzir exclusão parcial.

Não encontrei caminho sobrevivente do nome controlado pelo atacante até a interpretação de XML fora do orçamento específico.

### Cobertura dos testes inspecionados

`packages/contracts/tests/test_documentos_xml_r6.py` contém casos para:

- nome literal e decodificado, limites por parte e acumulado, nos dois modos (`:72`);
- aliases simultâneos declarados imagem ou XML (`:85`);
- preservação da exceção para imagem sem ambiguidade (`:98`);
- colisão de caixa (`:107`).

### Limites da revisão

- **Execução de testes: Não executado**, conforme atribuição. Os 424 testes aprovados são informação do autor, não resultado reproduzido aqui.
- Revisão estática do código presente no workspace, informado como R6 `a8af2a6cb4`; não conferi o hash por comando.
- Sem payloads, rede, leitura de `.env` ou alterações.
- Escopo restrito a N2-R5; este veredito não reavalia as demais ressalvas da revisão anterior.

**Conclusão:** N2-R5 pode ser considerado corrigido pela inspeção estática realizada.