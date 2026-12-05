# P0-04 — Métricas operacionais de incidentes

O orquestrador registra contagens por resultado e duração monotônica de processamento, inclusive chamadas válidas vindas do webhook. A opção --metrics do comando python -m etl.incident_flow --scope financial-etl --metrics inclui um snapshot agregado na saída. A API Python IncidentMetrics.snapshot() permite consultar o acumulado do processo.

| Indicador | Definição |
|---|---|
| flow_executions | Execuções finalizadas, incluindo erros |
| outcomes | Contagem por estado final |
| mean_processing_ms | Soma da duração das execuções / execuções |
| publication_attempts | Chamadas finalizadas ao conector, não tentativas HTTP internas |
| publication_confirmed | Resultados created ou existing |
| publication_confirmation_rate | Confirmados / chamadas finalizadas |
| mean_publication_ms | Duração média da chamada ao conector |
| existing_incident_matches | Incidentes ativos encontrados, não duplicidades comprovadas |

Denominador zero retorna null. Os contadores são protegidos por lock e não armazenam IDs, payloads, credenciais ou rascunhos. São locais ao processo, reiniciam ao encerrá-lo e não constituem trilha de auditoria persistente. Requisições rejeitadas antes do orquestrador não entram na métrica. A duração inclui processamento síncrono e, quando autorizado, publicação; não inclui espera humana. Não mede tempo entre detecção e triagem, duplicidade real nem intervenções humanas: esses indicadores Lean exigem correlação persistente e evidência do destino. Não há baseline comparável nem ganho percentual demonstrado. Testes usam relógio controlado e conectores simulados; não publicam no ServiceNow.
