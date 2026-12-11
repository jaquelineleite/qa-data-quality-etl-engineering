# P1-01 · Revisão de incidentes pelo n8n

O workflow [exportado](../integrations/n8n/etl-review.json) recebe um envelope JSON em `POST /webhook/etl-review`. O emissor gera `timestamp` e `signature` conforme o [contrato HMAC](incident-webhook.md) e coloca os bytes UTF-8 assinados em `body_base64`, codificados em Base64. O n8n decodifica o envelope e encaminha os mesmos bytes ao `POST /webhooks/etl` como `application/json`. A assinatura continua a ser verificada no Python, que aplica a janela de 300 segundos, o limite de 64 KiB e as validações do relatório.

O destino HTTP é fixado no workflow. O n8n não recebe o segredo HMAC. O serviço ETL responde `skipped` ou `review_required` e contabiliza o fluxo com as [métricas existentes](incident-metrics.md). Rejeições HTTP são devolvidas ao emissor. Erro de transporte ou timeout no encaminhamento retorna `503`. A publicação no ServiceNow depende do fluxo separado de [revisão e autorização](incident-orchestration.md).

## Executar em Docker

Use Docker Compose na pasta `integrations/n8n`. Defina `ETL_WEBHOOK_SECRET` com valor efêmero e fora do Git. Em uma instalação nova do laboratório:

```bash
docker compose run --rm --no-deps n8n import:workflow --input=/workflows/etl-review.json
docker compose run --rm --no-deps n8n publish:workflow --id=EtlReviewLocal01
docker compose up -d
python -m unittest -v smoke.WorkflowTest
```

Para verificar indisponibilidade, pare apenas o serviço Python com `docker compose stop etl-webhook`, rode `python -m unittest -v smoke.UnavailableTest` e restaure com `docker compose start etl-webhook`.

O [CI](../.github/workflows/data-quality-ci.yml) roda esses cenários contra a instância n8n e o webhook Python em containers descartáveis, com dados sintéticos. Consulte o artefato `n8n-integration-evidence`. A porta do editor e do webhook fica em loopback. O arquivo de execução desabilita a retenção de dados da execução do workflow. A infraestrutura proposta é para laboratório. Use apenas assinaturas recentes e dados de teste. Replay na janela temporal segue limitado ao efeito de geração do rascunho, conforme o contrato do Python.

## Varredura da imagem no CI

O job **Varredura da imagem n8n** lê a referência diretamente do Compose, baixa a variante `linux/amd64` usada pelo runner e verifica os pacotes do sistema e as dependências da imagem local com Trivy. O resumo da execução agrupa as ocorrências por severidade, incluindo as que ainda não têm correção.

O artefato `n8n-image-scan` contém `image.json` com a referência e os digests, `trivy.json` com os achados e `trivy-version.txt` com a versão do scanner e os metadados da base. Para triagem, confira a versão instalada e a versão corrigida de cada pacote. A política inicial registra os achados sem bloquear o CI pela quantidade ou severidade. Falhas de varredura ou relatório inválido fazem o job falhar.
