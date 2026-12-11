# Integração ServiceNow

A publicação é opt-in e usa o relatório `reports/etl-audit.json`. Apenas falhas de reconciliação geram incidentes. Configure `SERVICENOW_URL` (HTTPS), `SERVICENOW_USER` e `SERVICENOW_PASSWORD` em um cofre ou por variáveis de ambiente. Use uma conta de integração com acesso mínimo à tabela `incident`.

```bash
python -m etl.incident_flow --scope financial-etl
python -m etl.incident_flow --scope financial-etl --publish --approve-digest '<digest revisado>'
```

O comando legado `python -m etl.servicenow` usa o mesmo fluxo de revisão. O incidente inclui contagens agregadas, com impacto e urgência 2. A prioridade final depende das regras da instância.

## Correlação, concorrência e recuperação

A correlação deriva do escopo estável do pipeline. O adaptador consulta incidentes ativos e encerrados, acusa duplicidade se encontrar mais de um e retorna o incidente encontrado em um reenvio. Se a busca estiver vazia, somente quem gravar a reserva única em SQLite envia o POST. Uma publicação concorrente pode encontrar o incidente ou receber estado pendente se o POST ainda estiver em andamento. Nesse caso, consulte novamente com o mesmo escopo.

Configure `SERVICENOW_LEDGER_PATH` com o caminho persistente do banco. O padrão é `reports/servicenow-publication.sqlite3`, relativo ao diretório de execução. A proteção requer que todos os emissores usem **o mesmo arquivo SQLite em armazenamento com locking confiável** e a mesma origem da instância. Runners em máquinas diferentes com bancos separados, caminhos relativos resolvidos em diretórios diferentes ou emissores externos ao adaptador não compartilham a reserva. Para esses cenários, a garantia global requer unicidade ou uma operação atômica no ServiceNow.

A reserva sobrevive a um POST sem confirmação e impede um novo POST no mesmo banco. O adaptador repete apenas GETs elegíveis. Após uma falha, verifique o histórico e todos os registros pela correlação antes de autorizar nova tentativa. Se o registro existir, o reenvio com o mesmo escopo o recupera. Se a ausência for confirmada e a causa corrigida, libere a reserva específica em manutenção, com os publicadores parados, após autorização. No workflow manual o SQLite é temporário e serve apenas às duas chamadas do mesmo run. Entre runs, a concorrência do GitHub Actions serializa os jobs e a consulta detecta registros visíveis. Após um POST ambíguo, reconcilie a PDI antes de despachar outro run, mesmo com o mesmo escopo.

## Homologação na PDI

1. Depois da integração à `main`, configure o ambiente GitHub `servicenow-homologation` com os secrets `SERVICENOW_URL`, `SERVICENOW_USER` e `SERVICENOW_PASSWORD`. Use o endereço HTTPS da PDI autorizada (`dev<NÚMERO>.service-now.com`) e restrinja o ambiente à `main`. Se disponível, configure a responsável como revisora do ambiente.
2. Execute [Homologação ServiceNow PDI](../.github/workflows/servicenow-pdi-homologation.yml) em `diagnostic`. O modo faz somente GET para validar acesso à tabela e visibilidade dos campos em pelo menos um incidente de referência já presente. A saída mostra apenas o resultado. ACLs de escrita e regras de criação são verificadas no smoke aprovado.
3. No mesmo commit da `main` que será executado, gere o rascunho sintético e confira os campos:

   ```bash
   python -m scripts.servicenow_homologation draft --scope servicenow-smoke-AAAA-MM-DD-01
   ```

4. Após a aprovação explícita da responsável pelo rascunho para aquela PDI, a proprietária do repositório deve despachar um novo run em `publish` com o mesmo `scope` e o `approval_digest` exibido, que vincula o digest do fluxo aos campos exatos do POST. O smoke verifica o bloqueio sem aprovação, exige um escopo ainda sem incidente, dispara duas publicações simultâneas, relê os campos e confirma o retorno do mesmo incidente no reenvio.
5. Registre os links do diagnóstico e do smoke aprovado. Os logs contêm resultados das verificações, sem credenciais, corpos de erro ou identificadores de incidentes.

A regressão simulada em [test_servicenow.py](../tests/integration/test_servicenow.py) roda no Data Quality CI e cobre aprovação, campos, reenvio, corrida, diagnóstico e POST ambíguo. O diagnóstico na PDI comprova acesso de leitura. A homologação real exige um run autorizado em `publish` com sucesso.
