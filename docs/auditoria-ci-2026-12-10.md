# Auditoria de estabilização do CI em 10/12/2026

Janela de 03/12 a 10/12. Foram inspecionadas 18 referências remotas de branches, 17 PRs integrados e a lista de issues do repositório, sem issues retornadas. A `main` estava em `7eea0f2`, último commit com os dois jobs obrigatórios aprovados. Portanto, o diff entre a última base verde obrigatória e a `main` auditada é vazio. A homologação manual do Jira falhou nesse mesmo commit. Nenhuma execução real do Jira estava verde na janela. [CI da main](https://github.com/jaquelineleite/qa-data-quality-etl-engineering/actions/runs/48620804087)

| Workflow | Execuções | Aprovadas | Falhas |
|---|---:|---:|---:|
| Data Quality CI | 40 | 36 | 4 |
| Jira Cloud homologation | 3 | 0 | 3 |

## Incidentes e causas

Em Jira, os três incidentes ocorreram no job `jira-cloud`, etapa `Run approved Jira Cloud smoke`, commit `7eea0f2`, após os PRs #16 e #17. Em n8n, o job com falha foi `Integração real com n8n`. O job de PostgreSQL e ETL passou nas quatro execuções históricas abaixo.

| Run e commit | PR e etapa | Evidência original, classificação e impacto | Prevenção ou correção |
|---|---|---|---|
| [48620965789](https://github.com/jaquelineleite/qa-data-quality-etl-engineering/actions/runs/48620965789), `7eea0f2` | #16/#17, smoke | `Use a unique scope beginning with jira-smoke-`. P1, entrada manual fora do formato. Validação bloqueou antes do acesso ao Jira. | Despacho novo com escopo no formato previsto e digest correspondente ao rascunho. |
| [48621988877](https://github.com/jaquelineleite/qa-data-quality-etl-engineering/actions/runs/48621988877), `7eea0f2` | #16/#17, smoke | `The supplied digest does not match the synthetic audit and scope`. P1, entrada manual incompatível com o rascunho. Bloqueou antes do acesso ao Jira. | Revisar o rascunho para o escopo despachado e usar o par da mesma geração. A aprovação continua obrigatória. |
| [48626150097](https://github.com/jaquelineleite/qa-data-quality-etl-engineering/actions/runs/48626150097), `7eea0f2` | #17, smoke | `Jira issue type is missing required create fields`. P1, contrato de metadados incompleto para a criação. A consulta passou pelo projeto e pelas permissões e bloqueou antes do POST. O log histórico não identifica os campos ausentes nem a causa no tenant. | Identificar com segurança os campos conhecidos ausentes. A correção do tenant depende desse diagnóstico. |
| [48130945815](https://github.com/jaquelineleite/qa-data-quality-etl-engineering/actions/runs/48130945815), `90b746f` | #11, importar/publicar | Exit code 56 na sondagem inicial. P2, falha de transporte durante a inicialização. O código sozinho não determina a origem da desconexão. | Sondagem de prontidão funcional e limitada no #13. |
| [48131482041](https://github.com/jaquelineleite/qa-data-quality-etl-engineering/actions/runs/48131482041), `020a950` | #11, exercitar fluxo | `401 != 400`. P1, contrato de encaminhamento. O teste de corpo malformado foi rejeitado na assinatura antes da validação do JSON. A mudança `7892f14` passou a transportar em Base64 os bytes originais usados pelo HMAC. | Preservar os bytes assinados e as verificações de assinatura e corpo. |
| [48132569505](https://github.com/jaquelineleite/qa-data-quality-etl-engineering/actions/runs/48132569505), `f39830e` | #11 pós-merge, exercitar fluxo | `404 != 413`, `404 != 401` e `POST etl-review is not registered`. P2, o servidor HTTP aceitou tráfego antes de registrar a rota. | #13 exige resposta do webhook Python encaminhada pelo n8n antes dos cenários. |
| [48132983508](https://github.com/jaquelineleite/qa-data-quality-etl-engineering/actions/runs/48132983508), `a257a54` | #13, importar/publicar | `ConnectionResetError: [Errno 104] Connection reset by peer`. P2, a sondagem abortou diante de um reset na janela de inicialização. | `9ae1e59` trata a falha transitória dentro do prazo da sondagem. [CI pós-merge](https://github.com/jaquelineleite/qa-data-quality-etl-engineering/actions/runs/48133708517) |

## Estado técnico

| Área | Estado e evidência |
|---|---|
| ETL, regras e Data Quality | Implementado para o laboratório. JSON, CSV, TXT e Excel têm testes e mapeamento. O fluxo usa normalização, validação, rejeição, quarentena e reconciliação de contagens e chaves. O SQL cobre nulos, duplicidade, integridade referencial, contas e regras de negócio. [Mapeamento](data-mapping.md) · [Rastreabilidade](test-traceability.md) |
| Carga, reprocessamento e integridade | Parcial. O carregador PostgreSQL faz carga integral em transação, com `TRUNCATE` e repopulação. O ETL de arquivos regrava as saídas em sequência. Não há carga incremental, atomicidade multiarquivo ou reprocessamento concorrente comprovados. A estratégia de inicialização do banco usa scripts de schema para volumes novos, sem mecanismo versionado de migrations. [Carregador](../scripts/load_postgres_data.py) · [ETL](../etl/pipeline.py) |
| Suites e massa | O CI usa Python 3.12 e dependências sem pinagem. Gera 100 mil registros, inicializa PostgreSQL 16 com health check e consulta de prontidão, carrega a massa e prepara as saídas antes do Pytest. A coleta convencional usa seleção explícita. Os testes diagnósticos de clientes/transações na origem ficam fora dessa seleção. A execução local desses dois arquivos encontrou 3 falhas esperadas pelos dados defeituosos da origem, por valor bruto, taxa superior ao bruto e status inválido. O gate de regressão verifica o tratamento das rejeições. [CI](../.github/workflows/data-quality-ci.yml) · [Gate](../tests/data-quality/test_quality_gate.py) |
| Volume | O teste opcional de 1 milhão de registros foi executado localmente e passou com 990 mil válidos, 10 mil inválidos e score 99%. O benchmark mede validação da massa, sem comprovar throughput do ETL completo ou justificar qualquer falha de CI encontrada. [Teste](../tests/volume/test_million_records.py) |
| Segurança, concorrência e observabilidade | Parcial. HMAC, aprovação por digest, métricas e relatórios existem. Jira tem reserva concorrente para processos com ledger compartilhado, e ServiceNow tem busca de correlação e retry seguro de leitura. Validação dos tenants, garantia distribuída e E2E até publicação real permanecem pendentes. Os valores dos secrets não foram inspecionados. [Webhook](incident-webhook.md) · [Jira](jira.md) · [ServiceNow](servicenow.md) |
| Pipeline e gates | Regressão obrigatória aprovada na base auditada, com relatórios HTML/JSON e evidência n8n. Publicação real opt-in usa secrets, aprovação e JUnit. O repositório não mede cobertura percentual nem usa lint como gate obrigatório. `actionlint` local passou nos dois workflows. O aviso de versão do runtime Node em Actions não bloqueou os jobs investigados. [Relatórios da base](https://github.com/jaquelineleite/qa-data-quality-etl-engineering/actions/runs/48620804087) |

Os 12 itens do backlog mestre permanecem integrados no escopo registrado. P0-01 a P0-04 mantêm evidência de fluxo, revisão, webhook e métricas. P1-01 tem regressão em Docker; P1-02 tem regressão simulada e homologação pendente. P2-05 a P2-07 têm adaptador, documentação e retentativas simuladas. P3-01, P3-02 e P3-04 mantêm ADRs, runbook e matriz. P0-05 e P3-03 continuam fora do escopo deste repositório. [Backlog mestre](backlog.md)

## Correção e critério de encerramento

Um PR corretivo imediato para identificar com segurança os campos ausentes no Jira, estimado em 2–4 horas. A mensagem usa apenas nomes fixos de campos e preserva a rejeição antes do POST. Rollback por revert do commit de correção. Uma alteração adicional no repositório dependerá da reexecução e do diagnóstico do tenant. A configuração do tenant pode resolver o bloqueio sem novo PR. As funcionalidades novas ficam suspensas até a aprovação da estabilização.
