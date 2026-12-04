# Documentação inteligente de incidentes

Gera um rascunho Markdown a partir do relatório de auditoria ETL, somente em caso de falha. A causa raiz permanece não confirmada; a severidade High é uma proposta fixa para revisão humana.

```bash
python -m etl.incident_documentation --audit reports/etl-audit.json --output reports/incident-draft.md
```

O arquivo não é sobrescrito se já existir. O classificador opcional é uma função injetada via `build_incident(audit, classifier=...)`, que recebe somente contagens e retorna uma categoria compatível com a evidência. Respostas inválidas ou erros acionam fallback determinístico. Não há provedor LLM real configurado nesta entrega: o CLI usa regras, e os testes simulam o classificador. Não são enviados IDs de transações, credenciais ou textos livres. O rascunho não é publicado automaticamente no ServiceNow; a revisão humana é obrigatória antes de uso operacional.

Os testes em `tests/integration/test_incident_documentation.py` são incluídos no CI existente.
