# P0-03 — Webhook de incidentes ETL

Laboratório local: execute python -m etl.incident_webhook. O servidor WSGI de referência escuta apenas 127.0.0.1:8080; não é servidor de produção.

POST /webhooks/etl, Content-Type application/json. Corpo UTF-8: objeto com scope e audit (relatório completo de etl.audit). Limite de 64 KiB. Configure ETL_WEBHOOK_SECRET com segredo aleatório de pelo menos 32 bytes, fora do Git. O emissor calcula HMAC-SHA256 hexadecimal sobre timestamp Unix decimal em segundos, ponto e bytes exatos do corpo; envia X-Webhook-Timestamp e X-Webhook-Signature. Janela de tolerância de 300 segundos. Não registrar segredo, assinatura ou corpo bruto.

O endpoint valida assinatura antes de interpretar JSON, rejeita campos extras e chaves duplicadas, valida contagens, listas e timestamp com fuso. Reutiliza run_flow sem aprovação nem publicação. Retorna 200 com skipped ou review_required, 400 para contrato inválido, 401 para autenticação inválida, 413 para tamanho excessivo, 415 para mídia incompatível, 503 para segredo ausente/inadequado. O rascunho é agregado e não contém IDs de transações. O digest de revisão não é credencial.

A janela temporal limita, mas não impede replay dentro da janela. Repetições apenas geram rascunhos, sem efeito externo; não há fila, persistência ou deduplicação durável. Para implantação real, exigir TLS, servidor adequado, limites de tempo e taxa, segredo rotacionável e controle persistente de replay. A revisão e publicação continuam no fluxo P0-02, por operador autorizado. Não expor este servidor à internet. Testes usam dados sintéticos e não chamam ServiceNow. Métricas operacionais ficam em P0-04.
