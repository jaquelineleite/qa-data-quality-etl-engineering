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

## Homologação em Jira Cloud Free

1. Crie um site Jira Cloud Free e um projeto exclusivo para testes. Configure um tipo padrão de issue que aceite resumo, descrição, prioridade e rótulos na criação. Resolva os campos obrigatórios adicionais no projeto de teste antes da execução.
2. Use uma conta Atlassian dedicada com permissões **Browse Projects** e **Create Issues** no projeto, incluindo visibilidade das issues criadas. Gere um API token comum para autenticação Basic com o e-mail da conta na origem do site. O fluxo documentado usa a URL do site `https://<site>.atlassian.net`.
3. No GitHub, crie o environment `jira-homologation`. Cadastre `JIRA_USER` (e-mail) e `JIRA_API_TOKEN` como secrets. Cadastre `JIRA_URL`, `JIRA_PROJECT_KEY`, `JIRA_ISSUE_TYPE_ID` e `JIRA_HIGH_PRIORITY_ID` como secrets do repositório ou do environment. O workflow também aceita as variáveis existentes quando o secret equivalente está ausente. Use os IDs numéricos do tipo e da prioridade disponíveis para a conta nesse projeto.
4. Na revisão da `main` que será executada, escolha um escopo único com prefixo `jira-smoke-`, usando apenas letras, números, hífens e sublinhados. Gere o rascunho localmente e revise as contagens antes de copiar o campo `review_digest`.

```bash
scope="jira-smoke-$(python -c 'import uuid; print(uuid.uuid4().hex)')"
python -m etl.jira --audit tests/homologation/jira-audit.json --scope "$scope"
printf '%s\n' "$scope"
```

5. Em **Actions → Jira Cloud homologation → Run workflow**, selecione `main` e informe o escopo revisado e o digest correspondente. O workflow usa exclusivamente a auditoria sintética versionada. O digest deve corresponder ao rascunho antes de qualquer chamada ao Jira. Antes de criar, o teste autentica com o token, consulta o projeto e as permissões e verifica os metadados de criação para o tipo de issue, incluindo rótulos e a prioridade permitida. Depois, o teste deve criar uma issue, consultá-la pela chave na REST v3, verificar os campos gravados e obter a mesma chave ao repetir a publicação no mesmo ledger temporário.
6. Confira a conclusão do job e o artefato `jira-cloud-evidence`. O JUnit registra a chave da issue e o rótulo de correlação quando todas as verificações passam. A issue permanece no projeto de laboratório para conferência. A conta de teste precisa apenas de consulta e criação.

O [workflow manual](../.github/workflows/jira-cloud-homologation.yml) está disponível após o merge. Use cada escopo em um único despacho autorizado. Em caso de falha após um possível POST, consulte o log e procure pelo rótulo `etl-<sha256 do escopo>` no tenant antes de abrir outro teste com novo escopo e nova revisão. O runner usa um ledger efêmero e a indexação da busca pode atrasar. A garantia de idempotência do teste cobre as duas tentativas que compartilham esse ledger. A publicação operacional exige o ledger persistente descrito acima.

Para diagnóstico, HTTP 400 indica que é preciso revisar o contrato do projeto, os IDs e os campos obrigatórios. Em HTTP 401, confira o e-mail e a validade do token. Em HTTP 403 ou 404, confira permissões, visibilidade e configuração do projeto. Em HTTP 429, aguarde a janela indicada pelo serviço. O cliente exige uma busca conclusiva antes de criar e interrompe a operação se houver resultados duplicados ou páginas pendentes. A homologação real permanece pendente até uma execução com o tenant autorizado.

Quando o workflow retornar `missing required create fields`, confira os nomes informados antes de ajustar o projeto. Verifique o tipo de chamado configurado e os campos disponíveis na criação para a conta de integração. Se o projeto de laboratório não permitir expor algum campo exigido pelo contrato, use um projeto de testes que ofereça esses campos. Esse diagnóstico ocorre durante consultas de metadados, antes da criação. As mensagens listam somente nomes de campos conhecidos pelo cliente.
