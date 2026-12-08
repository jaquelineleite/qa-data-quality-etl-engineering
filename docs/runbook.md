# Runbook operacional de Data Quality e ETL

## Executar no laboratório

Use Python e um ambiente virtual dedicado. Para a integração SQL, inicie também Docker com Compose. Execute na raiz:

```bash
python -m pip install -r requirements.txt
python -m etl.pipeline
python -m etl.audit
python -m pytest tests/integration/test_etl_pipeline.py tests/data-quality/test_quality_gate.py -q
```

Para o recorte PostgreSQL, confirme o ambiente de laboratório e confira as variáveis do [Compose](../docker-compose.yml) antes de carregar a massa:

```bash
docker compose up -d
docker compose ps
python -m scripts.wait_for_postgres
python -m scripts.load_postgres_data
python -m pytest tests/database -q
```

Para reproduzir o CI completo, siga a ordem do [workflow](../.github/workflows/data-quality-ci.yml), que também gera massas, executa benchmark e publica relatórios. A execução acima cobre apenas os recortes indicados.

## Diagnosticar e recuperar

| Sintoma | Ação |
|---|---|
| PostgreSQL indisponível | Confira `docker compose ps` e `docker compose logs --tail 100 postgres`. Verifique conflito de porta e configuração do banco. O volume persiste entre execuções. |
| Contagens divergentes | Compare origem, staging, warehouse e quarentena nos caminhos declarados no [pipeline](../etl/pipeline.py). Confira os motivos de rejeição e execute a auditoria antes de promover resultados. |
| Saídas de execuções diferentes | Preserve a origem e as evidências. Após corrigir a causa, rode o pipeline completo sobre a mesma entrada controlada, em diretório de trabalho separado, e reconcilie as três saídas. |
| Falha no CI | Veja o primeiro passo com erro. Separe geração de massa, banco, ETL, auditoria e asserts. Compare os relatórios produzidos com a [estratégia de dados](data-quality-strategy.md). |
| Incidente de integração | Registre identificador, etapa, horário e resultado. Consulte [orquestração](incident-orchestration.md) e [retentativas](retry-backoff.md) antes de reenviar. Preserve os identificadores usados na correlação. |

Evite apagar o volume durante o diagnóstico. Para reverter código, proponha um PR de reversão e valide em uma cópia isolada da massa. Antes de qualquer restauração de banco, preserve as evidências e valide a origem do backup. O [ADR](adr/README.md) detalha o risco de saídas parciais.
