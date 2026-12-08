# Decisões de arquitetura do laboratório de Data Quality

Estado registrado na base `09c0697`. As alternativas são opções de desenho avaliadas nesta documentação.

## ADR 01 · Validação e quarentena antes da carga analítica

**Contexto.** A entrada pode conter transações que violam regras de qualidade. É preciso reconciliar as contagens entre origem, registros aceitos e rejeições.

**Alternativas.** Interromper o lote ao primeiro erro, descartar os registros inválidos ou segregá-los com a justificativa.

**Decisão e justificativa.** O ETL valida cada registro. Os aceitos passam por staging e warehouse. Os rejeitados vão para quarentena com status e motivos. O processamento das linhas válidas continua e as rejeições ficam disponíveis para auditoria.

**Consequências e riscos.** As três saídas JSON podem ser inspecionadas separadamente. O ETL acumula os dados em memória e grava as saídas de forma sequencial. Uma interrupção pode deixar arquivos de execuções diferentes. Os resultados do benchmark do validador têm escopo próprio e não equivalem à vazão do pipeline completo.

**Evidências.** [Pipeline](../../etl/pipeline.py), [auditoria](../../etl/audit.py) e [teste de integração](../../tests/integration/test_etl_pipeline.py).

## ADR 02 · PostgreSQL em Docker para validar a integração SQL

**Contexto.** O laboratório precisa verificar a qualidade dos arquivos e as invariantes de um banco real.

**Alternativas.** Usar somente as saídas JSON, substituir PostgreSQL por um banco em memória ou provisionar PostgreSQL de teste.

**Decisão e justificativa.** O CI provisiona PostgreSQL com Docker Compose, aguarda disponibilidade e carrega massa de teste. A rotina ETL também é exercitada com suas saídas em arquivo. Isso preserva a distinção entre validação de persistência SQL e qualidade das transformações.

**Consequências e riscos.** Os testes de banco dependem da disponibilidade do container. O serviço é de laboratório e usa configuração própria de teste. A aprovação da suíte oferece evidência para a massa executada.

**Evidências.** [Docker Compose](../../docker-compose.yml), [workflow](../../.github/workflows/data-quality-ci.yml) e [testes de banco](../../tests/database/).

## ADR 03 · Critérios explícitos para o Quality Gate

**Contexto.** Os indicadores precisam ser convertidos em critérios que possam ser revisados e testados.

**Alternativas.** Avaliar somente o relatório manualmente ou aplicar uma política automatizada.

**Decisão e justificativa.** O repositório mantém um script de Quality Gate e testes da política. O workflow gera métricas e inclui a validação automatizada da política na suíte. Os critérios ficam rastreáveis ao resultado produzido.

**Consequências e riscos.** A decisão é repetível para as métricas fornecidas. Mudanças nas regras ou na população exigem revisão dos limiares. A aprovação do gate se limita a indicadores e regras medidos.

**Evidências.** [Gate](../../scripts/quality_gate.py), [testes](../../tests/data-quality/test_quality_gate.py) e [estratégia](../data-quality-strategy.md).
