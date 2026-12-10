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

5. Em **Actions → Jira Cloud homologation → Run workflow**, selecione `main`, mantenha `preflight_only` desmarcado e informe o escopo revisado e o digest correspondente. O workflow usa exclusivamente a auditoria sintética versionada. O digest deve corresponder ao rascunho antes de qualquer chamada ao Jira. Antes de criar, o teste autentica com o token, consulta o projeto e as permissões e verifica os metadados de criação para o tipo de issue, incluindo rótulos e a prioridade permitida. Depois, o teste deve criar uma issue, consultá-la pela chave na REST v3, verificar os campos gravados e obter a mesma chave ao repetir a publicação no mesmo ledger temporário.
6. Confira a conclusão do job e o artefato `jira-cloud-evidence`. O JUnit registra a chave da issue e o rótulo de correlação quando todas as verificações passam. A issue permanece no projeto de laboratório para conferência. A conta de teste precisa apenas de consulta e criação.

O [workflow manual](../.github/workflows/jira-cloud-homologation.yml) está disponível após o merge. Use cada escopo em um único despacho autorizado. Em caso de falha após um possível POST, consulte o log e procure pelo rótulo `etl-<sha256 do escopo>` no tenant antes de abrir outro teste com novo escopo e nova revisão. O runner usa um ledger efêmero e a indexação da busca pode atrasar. A garantia de idempotência do teste cobre as duas tentativas que compartilham esse ledger. A publicação operacional exige o ledger persistente descrito acima.

Para diagnóstico, HTTP 400 indica que é preciso revisar o contrato do projeto, os IDs e os campos obrigatórios. Em HTTP 401, confira o e-mail e a validade do token. Em HTTP 403 ou 404, confira permissões, visibilidade e configuração do projeto. Em HTTP 429, aguarde a janela indicada pelo serviço. O cliente exige uma busca conclusiva antes de criar e interrompe a operação se houver resultados duplicados ou páginas pendentes. A homologação real permanece pendente até uma execução com o tenant autorizado.

Quando o workflow retornar `missing required create fields`, confira os nomes informados antes de ajustar o projeto. Verifique o tipo de chamado configurado e os campos disponíveis na criação para a conta de integração. Se o projeto de laboratório não permitir expor algum campo exigido pelo contrato, use um projeto de testes que ofereça esses campos. Esse diagnóstico ocorre durante consultas de metadados, antes da criação. As mensagens listam somente nomes de campos conhecidos pelo cliente.

### Campo Priority no laboratório KAN

A [execução 48635879137](https://github.com/jaquelineleite/qa-data-quality-etl-engineering/actions/runs/48635879137), na revisão `a07fd80` da `main`, passou pela revisão do escopo e do digest, pela consulta do projeto e pela checagem de **Browse Projects** e **Create Issues**. O preflight consumiu a paginação dos metadados do tipo configurado e encontrou resumo, descrição e rótulos. Faltou a chave de sistema `priority`. A exceção ocorreu antes da busca por correlação e do POST. A presença de **High** (ID `2`) nas opções do campo ainda precisa ser verificada no tenant. A [auditoria de CI](auditoria-ci-2026-12-10.md#incidentes-e-causas) registra as três tentativas anteriores, também interrompidas antes do POST.

O [contrato REST v3](https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-issues/#api-rest-api-3-issue-createmeta-projectidorkey-issuetypes-issuetypeid-get) define `fields` e `results` como listas de metadados, com `fieldId`, `key` e `allowedValues`. O cliente aceita os dois formatos de lista, percorre as páginas e distingue campo ausente de prioridade configurada indisponível. O retorno do laboratório comprova a ausência de `priority` no contrato de criação daquela consulta. A configuração que produziu esse retorno precisa ser conferida no Jira.

1. Com uma conta administradora do projeto, abra **Quality Engineering Lab (KAN) → ⋯ → Project settings / Space settings → Issue types / Work types → Bug**. Confira o tipo configurado (ID `10010`). Procure o campo nativo **Priority / Prioridade** na lista de campos do tipo. Se estiver na lista de campos disponíveis, arraste-o para **Context fields / Campos de contexto** e salve. A Atlassian documenta Priority como campo opcional em projetos gerenciados pela equipe. [Campos por tipo em projetos gerenciados pela equipe](https://support.atlassian.com/jira-software-cloud/docs/customize-an-issues-fields-in-team-managed-projects/)
2. Com a conta de integração no Jira, abra **Create / Criar**, selecione **KAN → Bug** e confira se **Priority** oferece **High**. Feche o formulário sem salvar. Se Priority estiver disponível na criação mas faltar na REST, registre a divergência para investigação com a Atlassian.
3. Na `main`, abra **Actions → Jira Cloud homologation → Run workflow**, marque **preflight_only** e deixe escopo e digest em branco. O job usa os secrets existentes e faz exclusivamente GET de projeto, permissões e metadados. Confira a mensagem de preflight no log. Se o campo aparecer e o check ainda retornar `Configured Jira priority is unavailable for the issue type`, confira a opção **High** na configuração de prioridades do Jira e nas opções retornadas para o tipo. [Administração de prioridades](https://support.atlassian.com/jira-cloud-administration/docs/manage-priorities/)
4. Se o KAN continuar sem oferecer o campo nativo no metadado mesmo após a verificação, use um projeto de laboratório gerenciado pela empresa. Associe **Bug** ao esquema de telas cujo evento **Create** use uma tela com **Priority**, **Labels**, **Summary** e **Description**. Em **Jira settings → Work items → Screens → ⋯ → Configure**, acrescente os campos à tela de criação. Confira também que a configuração de campos deixa Priority visível e que o esquema de prioridades aplicável inclui **High**. Valide os IDs do projeto de laboratório e repita o preflight. [Telas](https://support.atlassian.com/jira-cloud-administration/docs/add-a-custom-field-to-a-screen/) · [Esquemas de tela](https://support.atlassian.com/jira-cloud-administration/docs/manage-screen-schemes/) · [Esquemas de prioridade](https://support.atlassian.com/jira-cloud-administration/docs/manage-priority-schemes/)

Mantenha a publicação condicionada à aprovação humana. Se houver uma execução anterior sem evidência conclusiva da etapa em que parou, reconcilie pelo rótulo antes de autorizar outro despacho de publicação.
