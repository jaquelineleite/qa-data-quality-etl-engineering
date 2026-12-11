# Backlog do laboratório ETL

A auditoria cruza o histórico de PRs, a arquitetura, os testes, a documentação e o CI. O catálogo abaixo contém apenas itens confirmados para este repositório. A [matriz de qualidade](matriz-de-qualidade.md) e a [rastreabilidade dos cenários ETL](test-traceability.md) complementam a evidência.

| Item | Prioridade | Entrega | Evidência |
|---|---|---|---|
| P0-01 | Crítica | Mapeamento Lean | [Fluxo de incidentes](lean-incident-flow.md) · [PR 4](https://github.com/jaquelineleite/qa-data-quality-etl-engineering/pull/4) |
| P0-02 | Crítica | Orquestração Python e revisão humana | [Orquestração](incident-orchestration.md) · [PR 5](https://github.com/jaquelineleite/qa-data-quality-etl-engineering/pull/5) |
| P0-03 | Crítica | Webhook autenticado com HMAC | [Contrato e autenticação](incident-webhook.md) · [PR 6](https://github.com/jaquelineleite/qa-data-quality-etl-engineering/pull/6) |
| P0-04 | Crítica | Métricas operacionais | [Instrumentação](incident-metrics.md) · [PR 7](https://github.com/jaquelineleite/qa-data-quality-etl-engineering/pull/7) |
| P1-01 | Alta | Integração n8n | [Workflow e cenários HTTP](n8n.md) · [PR 11](https://github.com/jaquelineleite/qa-data-quality-etl-engineering/pull/11) |
| P1-02 | Alta | Integração Jira | [Cliente e testes com servidor simulado](jira.md) · [PR 12](https://github.com/jaquelineleite/qa-data-quality-etl-engineering/pull/12) |
| P2-05 | Média | Cliente ServiceNow | [Integração](servicenow.md) · [PR 1](https://github.com/jaquelineleite/qa-data-quality-etl-engineering/pull/1) |
| P2-06 | Média | Documentação de incidentes | [Geração e revisão de rascunho](incident-documentation.md) · [PR 2](https://github.com/jaquelineleite/qa-data-quality-etl-engineering/pull/2) |
| P2-07 | Média | Retry e backoff seguro | [Política de retentativa](retry-backoff.md) · [PR 3](https://github.com/jaquelineleite/qa-data-quality-etl-engineering/pull/3) |
| P3-01 | Baixa | Decisões de arquitetura | [ADRs](adr/README.md) · [PR 8](https://github.com/jaquelineleite/qa-data-quality-etl-engineering/pull/8) |
| P3-02 | Baixa | Runbook operacional | [Runbook](runbook.md) · [PR 9](https://github.com/jaquelineleite/qa-data-quality-etl-engineering/pull/9) |
| P3-04 | Baixa | Matriz de qualidade | [Matriz](matriz-de-qualidade.md) · [PR 10](https://github.com/jaquelineleite/qa-data-quality-etl-engineering/pull/10) |

O escopo P0-05 está no [laboratório de IA](https://github.com/jaquelineleite/ai-quality-engineering-lab/pull/7). O escopo P3-03 está no [projeto Banking](https://github.com/jaquelineleite/Banking-App-Mock-Compose/pull/31).

## Rastreabilidade das integrações

| Requisito | Risco | Verificação | Evidência |
|---|---|---|---|
| P1-01 · Preservar contrato e HMAC | Alterar o corpo assinado ou aceitar evento inválido | Assinatura válida, incorreta, ausente e expirada. Corpo malformado, campo extra e 64 KiB. | [Cenários HTTP](../integrations/n8n/smoke.py) · [CI do PR](https://github.com/jaquelineleite/qa-data-quality-etl-engineering/actions/runs/48132216328) |
| P1-01 · Revisar antes de publicar | Gerar chamado automático ou esconder indisponibilidade | Fluxos `skipped` e `review_required`. Falha do downstream devolve HTTP 503. | [Workflow](../integrations/n8n/etl-review.json) · [Cenários HTTP](../integrations/n8n/smoke.py) |
| P1-02 · Publicar com autorização | Criar chamado sem revisão ou expor dados | Digest, flag de publicação, credenciais por ambiente e evidência agregada. | [Testes Jira](../tests/integration/test_jira.py) · [Guia](jira.md) |
| P1-02 · Correlacionar, limitar retentativa e deduplicar | Repetir um POST confirmado ou ambíguo | Reserva SQLite, reconsulta pelo rótulo, timeout, HTTP 429 e erros do serviço simulado. | [Testes Jira](../tests/integration/test_jira.py) · [Cliente](../etl/jira.py) |

Os 12 itens confirmados estão **integrados**. A [execução pós-merge na main](https://github.com/jaquelineleite/qa-data-quality-etl-engineering/actions/runs/48134146172) valida a base `5cb9100eb0bf`. O teste de um milhão de registros é opcional e fica ignorado no CI padrão.

## Auditoria técnica e limites

- **Arquitetura e integridade.** A validação e a reconciliação do ETL usam regras documentadas, testes automatizados e PostgreSQL no CI. A orquestração reaproveita o relatório de auditoria e separa o rascunho da publicação autorizada.
- **Segurança e falhas.** O Python valida o HMAC, a janela temporal e o tamanho do corpo. O n8n encaminha os bytes assinados a um destino fixo. As integrações externas usam configuração por ambiente e mantêm a revisão humana antes da publicação.
- **Observabilidade e evidências.** A instrumentação do fluxo, os resultados JUnit e os artefatos do GitHub Actions dão evidência reproduzível no laboratório. Tempos e taxas do laboratório dependem da massa e do ambiente de execução.
- **Integrações.** O CI inicia n8n real em Docker. Jira e ServiceNow têm cobertura automatizada em simulação. A homologação do Jira Cloud foi aprovada. A homologação da ServiceNow PDI foi aprovada.
- **Inteligência artificial.** O caminho local de geração de rascunhos é determinístico. Validação com um provedor remoto de LLM depende de configuração e credencial externa. Agentes e MCP têm evidência no laboratório de IA, fora do escopo ETL.

Como evolução futura, avaliar a reconciliação concorrente entre múltiplos emissores do Jira e validar configurações específicas de cada tenant em ambiente de homologação.

## Homologações e validações

| Etapa | Estado e evidência |
| --- | --- |
| Jira Cloud | Homologado no tenant de teste com chamado sintético, conferência dos campos e reenvio com o mesmo chamado. [Execução aprovada](https://github.com/jaquelineleite/qa-data-quality-etl-engineering/actions/runs/48664694705) · [CI da main](https://github.com/jaquelineleite/qa-data-quality-etl-engineering/actions/runs/48638906918) |
| ServiceNow PDI | Homologado na PDI com aprovação explícita, conferência dos campos, criação concorrente de um único incidente e reenvio com a mesma correlação. [Diagnóstico](https://github.com/jaquelineleite/qa-data-quality-etl-engineering/actions/runs/48834355586) · [Publicação autorizada](https://github.com/jaquelineleite/qa-data-quality-etl-engineering/actions/runs/48837933368). [Runbook ServiceNow](servicenow.md#homologação-na-pdi) |
| E2E com PostgreSQL e n8n | O CI consulta PostgreSQL real, envia o resultado ao n8n real e valida revisão por digest, publicação e reenvio com o adaptador ServiceNow e destino simulado. [Cenário automatizado](../tests/e2e/test_postgres_n8n_publication.py). |
| Varredura da imagem n8n | O Data Quality CI verifica a imagem do Compose com Trivy e publica os achados para triagem. [Varredura no CI](n8n.md#varredura-da-imagem-no-ci) |
| Dependências Python | A instalação usa versões diretas e transitivas fixadas para Python 3.12. [Atualização e validação](runbook.md#ambiente-evidências-e-dependências) |
