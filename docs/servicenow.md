# Integração ServiceNow

A publicação é opt-in e usa o relatório `reports/etl-audit.json`. Apenas falhas de reconciliação geram incidentes. Configure `SERVICENOW_URL` (HTTPS), `SERVICENOW_USER` e `SERVICENOW_PASSWORD` por variáveis de ambiente ou cofre de segredos, nunca no Git. Use uma conta de integração com acesso mínimo à tabela incident.

```bash
python -m etl.servicenow --scope financial-etl
```

A chave de correlação deriva do escopo estável do pipeline. A consulta por incidente ativo reduz duplicidade em execuções sequenciais; não garante atomicidade em execuções concorrentes. Para produção, configure unicidade ou mecanismo atômico no servidor. Impacto e urgência são 2; a prioridade final depende das regras da instância. Nenhum ID de transação é enviado. Não há retry automático de POST. O CI existente executa os testes mockados em tests/integration, sem credenciais ou chamadas externas. A validação real requer instância de teste e permissões adequadas.
