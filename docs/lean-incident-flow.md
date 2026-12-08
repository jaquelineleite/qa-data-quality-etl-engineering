# P0-01 — Mapeamento Lean do fluxo de incidentes ETL

## Escopo e evidência

Laboratório de portfólio com dados sintéticos. O AS-IS descreve o código atual, não um processo observado em uma empresa. O TO-BE é uma proposta, não uma entrega operacional validada. Não há medição de ganhos reais.

## AS-IS — estado atual

```mermaid
flowchart TD
 A[Pipeline ETL] --> B[Auditoria e relatório JSON]
 B --> C{Reconciliação falhou?}
 C -->|Não| D[Encerrar sem incidente]
 C -->|Sim| E[Operador aciona publicação opt-in]
 E --> F[Consultar incidente ativo no ServiceNow]
 F --> G{Existe?}
 G -->|Sim| H[Retornar incidente existente]
 G -->|Não| I[Criar incidente uma vez]
 C -->|Sim| J[Operador aciona geração de rascunho]
 J --> K[Revisão humana]
```

A publicação e a geração de rascunho são comandos independentes. A consulta GET tem retry limitado; POST não é repetido automaticamente. O CI valida o ETL e testes simulados, sem publicar incidentes reais. Fontes: [auditoria](../etl/audit.py), [ServiceNow](servicenow.md), [documentação inteligente](incident-documentation.md), [CI](../.github/workflows/data-quality-ci.yml).

## Desperdícios e oportunidades

| Desperdício Lean | Evidência ou hipótese | Contramedida proposta |
|---|---|---|
| Espera | Acionamento separado pode atrasar triagem; tempo não medido | Orquestrar etapas após auditoria |
| Processamento excessivo | Comandos independentes exigem coordenação | Reutilizar relatório e contrato de incidente |
| Retrabalho | Falha ambígua de POST exige reconciliação manual | Consulta antes de nova publicação; não repetir POST cegamente |
| Defeitos | Deduplicação sequencial não garante atomicidade concorrente | Controle de unicidade no destino ou mecanismo atômico |
| Movimentação de informação | Rascunho e chamado separados; transferência manual é hipótese | Vincular evidência agregada e revisão ao incidente |

## TO-BE — estado futuro proposto

```mermaid
flowchart TD
 A[Auditoria ETL ou webhook autenticado] --> B[Validar contrato e escopo]
 B --> C{Falha válida?}
 C -->|Não| D[Registrar descarte seguro]
 C -->|Sim| E[Orquestrar incidente Python]
 E --> F[Gerar rascunho com dados agregados]
 F --> G[Revisão humana do rascunho]
 G --> H[Publicação autorizada e correlação]
 H --> I{Resultado confirmado?}
 I -->|Sim| J[Registrar evidência e métricas]
 I -->|Não| K[Registrar pendência e reconciliar]
 K --> J
```

A aprovação do rascunho não substitui autorização de publicação. A [orquestração](incident-orchestration.md), o [webhook](incident-webhook.md) e as [métricas](incident-metrics.md) correspondem a P0-02 a P0-04. [n8n](n8n.md) e [Jira](jira.md) são as integrações P1 do laboratório. Não enviar IDs de transação ou credenciais a classificadores. Falhas de autenticação não são repetidas.

## Indicadores propostos

| Indicador | Definição | Fonte futura |
|---|---|---|
| Tempo de triagem | instante de triagem menos detecção | eventos correlacionados |
| Tempo de publicação | confirmação menos início da publicação | eventos do conector |
| Taxa de publicação confirmada | confirmados / tentativas elegíveis | resultados do fluxo |
| Taxa de duplicidade | duplicados confirmados / incidentes confirmados | reconciliação no destino |
| Intervenções manuais | contagem de ações humanas por incidente | trilha de revisão |

Denominador zero: não aplicável. Medir baseline AS-IS e TO-BE com mesma massa sintética e condições; separar espera humana e tempo de processamento. Não declarar redução percentual sem amostras comparáveis. Métricas de qualidade de dados existentes não substituem métricas operacionais.

## Critérios de aceite e dependências

- AS-IS rastreável ao código existente; TO-BE explicitamente proposto.
- Desperdícios identificados com hipóteses diferenciadas de evidências.
- Indicadores definidos sem resultados fabricados.
- P0-02 reutiliza os conectores P2; P0-03 depende de contrato de entrada; P0-04 instrumenta o fluxo e valida seus resultados.
- A validação em um tenant real ServiceNow e com um classificador LLM remoto permanece pendente.
