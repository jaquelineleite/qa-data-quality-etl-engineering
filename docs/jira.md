# P1-02 · Publicação revisada no Jira Cloud

O [cliente](../etl/jira.py) reutiliza o fluxo de revisão do ETL. A publicação usa Jira Cloud REST v3, com descrição em Atlassian Document Format, projeto, tipo de issue, prioridade da severidade alta, rótulo de correlação e contagens agregadas. Identificadores de transação e listas de divergências permanecem no laboratório.

Configure `JIRA_URL` com a origem HTTPS do tenant, `JIRA_USER`, `JIRA_API_TOKEN`, `JIRA_PROJECT_KEY`, `JIRA_ISSUE_TYPE_ID`, `JIRA_HIGH_PRIORITY_ID` e `JIRA_LEDGER_PATH`. Use uma conta dedicada com acesso de consulta e criação no projeto e guarde o token fora do Git. Use um caminho persistente e restrito para o SQLite, compartilhado entre invocações da mesma instalação. Confirme que o tipo de issue aceita o conjunto de campos informado.

```bash
python -m etl.jira --scope lote-001
python -m etl.jira --scope lote-001 --approve-digest DIGEST --publish
```

O primeiro comando gera o rascunho e seu digest. Revise o conteúdo e use o segundo comando somente quando houver autorização explícita para publicar no projeto configurado. Sem digest correspondente e sem a opção de publicação, o fluxo mantém a revisão e evita chamadas externas.

A correlação deriva do escopo. Use um escopo estável para o mesmo incidente. O cliente consulta o rótulo no Jira e reserva a criação no SQLite antes do POST. Um resultado ambíguo bloqueia novo POST para o mesmo destino e escopo. Se a issue aparecer na busca, a próxima solicitação aprovada confirma o vínculo. Se continuar ausente, investigue usando o rótulo e as evidências antes de decidir qualquer intervenção no ledger. A garantia de concorrência vale para processos usando o mesmo arquivo. A busca pode levar tempo para refletir criações recentes. Instalações independentes precisam de coordenação compartilhada.

GET aplica até três tentativas limitadas e respeita `Retry-After`. POST é tentado uma única vez. Erros HTTP são reportados sem corpo retornado, e redirecionamentos são rejeitados. O [teste de integração](../tests/integration/test_jira.py) usa servidor HTTP simulado em loopback. Não foi criado chamado em tenant real nesta entrega.
