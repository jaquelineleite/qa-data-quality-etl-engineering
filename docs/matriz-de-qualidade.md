# Matriz de qualidade do repositório

Recorte local da [matriz consolidada do portfólio](https://github.com/jaquelineleite/Banking-App-Mock-Compose/blob/master/docs/qa/matriz-consolidada-de-qualidade.md). O índice consolidado passa a estar disponível após a integração do PR do Banking.

Base auditada: `5cb9100eb0bf`.

Implementada indica que existe código, teste ou artefato para o recorte descrito. Parcialmente implementada indica uma lacuna no recorte. Não implementada indica ausência na base revisada. Não aplicável indica que a capacidade está fora do escopo do produto. A classificação não representa percentual de cobertura nem execução de todos os cenários.

| Capacidade | Classificação | Escopo e evidência |
|---|---|---|
| Código da aplicação | Implementada | Validação, transformação e segregação de registros. [Evidência](../etl/pipeline.py) |
| Testes unitários | Implementada | Regras de qualidade e decisão do gate. [Evidência](../tests/data-quality/test_quality_gate.py) |
| Serviços e APIs | Implementada | Comportamento do receptor de webhooks de incidentes. [Evidência](../tests/integration/test_incident_webhook.py) |
| Integração | Implementada | ETL em arquivos e [PostgreSQL](../tests/database/), [n8n em Docker](../integrations/n8n/smoke.py) e [Jira simulado](../tests/integration/test_jira.py). |
| Contrato | Parcialmente implementada | Mapeamento de dados e critérios verificados; cobertura se limita às entradas e saídas exercitadas. [Evidência](../docs/data-mapping.md) |
| E2E e fluxos de negócio | Implementada | Origem, staging, warehouse e rejeições reconciliados no laboratório. [Evidência](../tests/integration/test_etl_pipeline.py) |
| Mobile | Não aplicável | Laboratório ETL sem aplicativo mobile no escopo. [Evidência](../README.md) |
| Segurança | Parcialmente implementada | Autenticação do webhook e cenários de integração; cobertura de segurança do pipeline completa está fora da evidência. [Evidência](../tests/integration/test_incident_webhook.py) |
| Performance | Implementada | Teste de volume e benchmark de geração/validação; escopo distinto do ETL completo. [Evidência](../tests/volume/test_million_records.py) |
| Resiliência | Parcialmente implementada | [Retry no ServiceNow](retry-backoff.md), [falhas HTTP no n8n](n8n.md) e [retentativa de leitura e reconciliação no Jira](jira.md). A validação dos tenants depende de ambiente externo autorizado. |
| Data Quality e ETL | Implementada | Regras, quarentena e reconciliação de contagens. [Evidência](../etl/audit.py) |
| Inteligência Artificial | Parcialmente implementada | Classificador injetável simulado em testes e CLI determinístico; integração com LLM real ausente. [Evidência](../tests/integration/test_incident_documentation.py) |
| Mutação | Não implementada | Sem etapa de mutação na configuração revisada. [Evidência](../pytest.ini) |
| Quality Gates | Implementada | Política de validação das métricas e testes de decisão. [Evidência](../scripts/quality_gate.py) |
| CI/CD | Parcialmente implementada | CI com Docker, testes e relatórios; deploy não integra o workflow. [Evidência](../.github/workflows/data-quality-ci.yml) |
| Evidências automatizadas | Implementada | Relatórios de qualidade e execução do pytest são publicados pelo workflow. [Evidência](../.github/workflows/data-quality-ci.yml) |
| Cobertura, riscos e lacunas | Implementada | Matriz local e testes de rastreabilidade; amplitude depende da massa e das fontes. [Evidência](../docs/test-traceability.md) |

## Revisão da matriz

Ao alterar uma suíte, workflow ou fronteira do produto, revise o estado e o escopo da linha correspondente. Use a execução do GitHub Actions para comprovar resultados e registre separadamente verificações que exigem dispositivo, provedor externo ou ambiente de produção.
