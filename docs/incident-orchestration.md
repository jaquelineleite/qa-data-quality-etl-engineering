# P0-02 — Orquestração de incidentes ETL

A entrada é o relatório de auditoria existente. Reconciliação aprovada não gera incidente. Falha gera rascunho agregado com o módulo P2-06, sem IDs de transações.

```bash
python -m etl.incident_flow --scope financial-etl
```

Revise o rascunho retornado e copie o review_digest. Para publicar, use explicitamente:

```bash
python -m etl.incident_flow --scope financial-etl --approve-digest DIGEST_REVISADO --publish
```

Sem ambas as opções não há chamada externa. O digest vincula escopo, timestamp da auditoria e rascunho agregado; não é assinatura, identidade do revisor ou controle de acesso. O operador autorizado deve revisar o conteúdo antes de fornecer o digest. O relatório deve permanecer estável entre as etapas. A publicação usa o conector P2-05/P2-07, com credenciais de ambiente e correlação existente. O rascunho não é anexado automaticamente ao chamado. O fluxo retorna status, sem expor resposta bruta do destino. Em publication_unconfirmed, reconciliar no ServiceNow antes de nova tentativa; não há retry de publicação no orquestrador. O CLI retorna código 1 se publicação solicitada não for confirmada (exceto reconciliação aprovada), 2 para entrada inválida.

O CI existente executa testes simulados em tests/integration. Não há instância real validada, persistência de aprovação, autenticação de revisor ou deduplicação atômica. Webhooks e métricas operacionais ficam para P0-03 e P0-04. Não executar com dados reais ou credenciais não autorizadas.
