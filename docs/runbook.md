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

## Ambiente, evidências e dependências

Use Python 3.12, como no CI. Em Bash, crie e ative o ambiente antes de instalar as dependências:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
```

O arquivo [requirements.in](../requirements.in) lista as dependências diretas. O [requirements.txt](../requirements.txt) fixa as versões diretas e transitivas para Python 3.12 e preserva os marcadores de plataforma. O CI e o laboratório instalam esse arquivo com pip. A homologação Jira usa o mesmo arquivo como restrição para instalar apenas Pytest e suas dependências.

Para atualizar o arquivo, use uv 0.13.9 com Python 3.12. Edite `requirements.in` se as dependências diretas mudarem e regenere `requirements.txt`:

```bash
uv pip compile --universal --python-version 3.12 requirements.in -o requirements.txt
python -m pip install -r requirements.txt
python -m pip check
```

O uv preserva os pins existentes quando são compatíveis. Use `--upgrade-package NOME` para atualizar um pacote deliberadamente, revise o diff e valide o CI em um novo ambiente virtual.

O Compose usa os valores padrão da configuração de laboratório ou lê as substituições do ambiente. Para executar os scripts Python com configuração personalizada, exporte `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER` e `DB_PASSWORD` também no shell que os inicia. Confira a prontidão pelo script de espera e preserve as saídas do pipeline e `reports/etl-audit.json` antes de repetir uma carga. As integrações reais de Jira e ServiceNow requerem acesso e credenciais conforme seus guias. O smoke do n8n usa um segredo efêmero e os serviços definidos no workflow.

No CI, compare o SHA e o primeiro passo que falhou. O job de dados publica `data-quality-test-evidence` com HTML, auditoria, métricas e benchmark. O job n8n publica `n8n-integration-evidence` quando o log foi gerado. Preserve os artefatos disponíveis e registre quais estágios ficaram sem evidência.

## Rede do Codex e recuperação do ETL

No mesmo ambiente Codex, as chamadas do laboratório de IA a serviços públicos apresentaram `EAI_AGAIN` e HTTP 403 no CONNECT do proxy. Esse diagnóstico se refere àquelas chamadas. Para uma falha de instalação ou pull neste repositório, verifique o hostname da operação, a resolução DNS e a política efetiva. Use o próprio cliente da operação para testar o acesso: `pip` para dependências e `docker compose pull` para imagens. O daemon Docker pode usar uma rota diferente da usada pelo shell. Para o Postgres local, confirme o estado do container e a prontidão antes de investigar schemas, carga e asserts.

Em divergência de dados, pause a promoção e preserve a origem, as saídas parciais, a quarentena e o relatório de auditoria. Registre o SHA, a etapa, o horário e o identificador da execução. Após restaurar configuração ou código compatível, faça a reexecução isolada com a mesma massa, confirme contagens e reconciliação e só então retome a promoção. Para uma restauração de banco, valide o backup em uma instância separada antes de substituir qualquer estado persistido.

Se o log do PostgreSQL mostrar `Permission denied` em `/docker-entrypoint-initdb.d` no Docker do Codex, verifique as permissões de leitura e travessia do bind mount para o usuário do banco. Na validação local, a inicialização funcionou com uma cópia legível dos SQLs em diretório temporário, montada somente para leitura por um override do Compose e com um volume novo de laboratório. Um volume parcialmente inicializado pode impedir a reaplicação automática dos scripts. Preserve o volume anterior para análise.

## Homologação de publicação de incidentes

- **Jira Cloud** já homologado no tenant de teste. A execução criou um chamado sintético, conferiu os campos e confirmou o mesmo chamado no reenvio. [Execução aprovada](https://github.com/jaquelineleite/qa-data-quality-etl-engineering/actions/runs/48664694705)
- **ServiceNow PDI** requer diagnóstico somente leitura e, após aprovação explícita do rascunho, execução manual de publicação na PDI autorizada. Registre o link de cada execução e concilie qualquer POST sem confirmação antes de repetir. [Procedimento ServiceNow](servicenow.md#homologação-na-pdi)

### Cenário ponta a ponta no CI

No Data Quality CI, o job **Integração real com n8n** carrega dados de teste no PostgreSQL. O cenário induz uma divergência no warehouse dentro de uma transação revertida, envia a auditoria pelo webhook assinado e passa o digest retornado pelo n8n ao fluxo Python de revisão. O teste representa a decisão humana com aprovação explícita, verifica o bloqueio sem aprovação e confirma, no destino ServiceNow simulado, os campos gravados e o retorno do mesmo incidente no reenvio. A evidência fica em `n8n-integration-evidence/workflow-tests.log`.

A evidência de escrita na instância externa está na [homologação autorizada da PDI](https://github.com/jaquelineleite/qa-data-quality-etl-engineering/actions/runs/48837933368).
