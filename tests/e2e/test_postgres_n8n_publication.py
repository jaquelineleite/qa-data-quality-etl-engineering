"""Round-trip a PostgreSQL reconciliation through n8n and reviewed publication."""

from contextlib import closing
from datetime import datetime, timezone
from io import BytesIO
import json
import os
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

import pytest

from etl.incident_flow import run_flow
from etl.servicenow import ServiceNowClient, publish_incident
from integrations.n8n.smoke import request
from scripts.database_connection import get_connection


def read_audit(cursor):
    cursor.execute("""
        SELECT
            (SELECT count(*) FROM source.transacoes),
            (SELECT count(*) FROM staging.transacoes),
            (SELECT count(*) FROM warehouse.fact_transacao),
            ARRAY(
                SELECT transacao_id::text FROM staging.transacoes
                EXCEPT
                SELECT transacao_id::text FROM warehouse.fact_transacao
                ORDER BY 1
            ),
            ARRAY(
                SELECT transacao_id::text FROM warehouse.fact_transacao
                EXCEPT
                SELECT transacao_id::text FROM staging.transacoes
                ORDER BY 1
            )
    """)
    source, staging, warehouse, missing, extra = cursor.fetchone()
    return {
        "source_records": source,
        "staging_records": staging,
        "warehouse_records": warehouse,
        "rejected_records": source - staging,
        "missing_in_warehouse": missing,
        "extra_in_warehouse": extra,
        "execution_timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "reconciliation_status": "FAILED" if missing or extra or staging != warehouse else "PASSED",
    }


@pytest.mark.skipif(os.getenv("ETL_E2E") != "1", reason="Requires PostgreSQL and n8n lab services")
def test_postgres_n8n_review_and_servicenow_publication(monkeypatch, tmp_path):
    scope = "e2e-postgres-n8n"
    with closing(get_connection()) as connection:
        connection.set_session(isolation_level="REPEATABLE READ")
        with connection.cursor() as cursor:
            balanced = read_audit(cursor)
            assert balanced["warehouse_records"] > 0
            # Induce a warehouse discrepancy visible only to this transaction.
            cursor.execute("""
                DELETE FROM warehouse.fact_transacao
                WHERE transacao_id = (SELECT min(transacao_id) FROM warehouse.fact_transacao)
                RETURNING transacao_id::text
            """)
            missing_id, = cursor.fetchone()
            audit = read_audit(cursor)
        connection.rollback()
        with connection.cursor() as cursor:
            restored = read_audit(cursor)
    assert restored["warehouse_records"] == balanced["warehouse_records"]
    assert restored["reconciliation_status"] == "PASSED"
    assert audit["reconciliation_status"] == "FAILED"
    assert audit["missing_in_warehouse"] == [missing_id]
    assert audit["extra_in_warehouse"] == []
    assert audit["warehouse_records"] == balanced["warehouse_records"] - 1
    print("PostgreSQL real: divergência detectada e transação revertida.")

    assert request(json.dumps({"scope": scope, "audit": balanced})) == (200, {"status": "skipped"})
    event = {"scope": scope, "audit": audit}
    code, review = request(json.dumps(event))
    assert code == 200
    assert review["status"] == "review_required"
    assert "missing_in_warehouse: 1" in review["draft"]
    digest = review["review_digest"]
    assert request(json.dumps({**event, "publish": True, "approval": digest}))[0] == 400

    monkeypatch.setenv("SERVICENOW_URL", "https://servicenow.example.test")
    monkeypatch.setenv("SERVICENOW_USER", "synthetic-user")
    monkeypatch.setenv("SERVICENOW_PASSWORD", "synthetic-password")
    records = []

    def simulated_api(req, timeout):
        if req.get_method() == "POST":
            record = json.loads(req.data)
            records.append({**record, "sys_id": "synthetic-sys-id", "number": "INC-E2E"})
            return BytesIO(json.dumps({"result": records[-1]}).encode())
        assert req.get_method() == "GET"
        query = parse_qs(urlsplit(req.full_url).query)["sysparm_query"]
        rows = [row for row in records if query == [f"correlation_id={row['correlation_id']}"]]
        return BytesIO(json.dumps({"result": rows}).encode())

    transport = Mock()
    transport.open.side_effect = simulated_api
    client = ServiceNowClient(opener=transport)
    publications = []

    def publisher(data, approved_scope):
        result = publish_incident(data, approved_scope, client=client,
                                  ledger_path=tmp_path / "publication.sqlite3")
        publications.append(result)
        return result

    assert run_flow(audit, scope, publish=True, publisher=publisher)["status"] == "review_required"
    assert run_flow(audit, scope + "-other", approval=digest, publish=True,
                    publisher=publisher)["status"] == "review_required"
    assert run_flow(audit, scope, approval=digest, publisher=publisher)["status"] == "reviewed"
    transport.open.assert_not_called()
    print("n8n real: rascunho recebido, digest validado e publicação bloqueada sem aprovação.")

    assert run_flow(audit, scope, approval=digest, publish=True, publisher=publisher)["status"] == "created"
    assert run_flow(audit, scope, approval=digest, publish=True, publisher=publisher)["status"] == "existing"
    assert publications[0]["incident"] == publications[1]["incident"]
    assert [call.args[0].get_method() for call in transport.open.call_args_list] == ["GET", "POST", "GET"]
    assert len(records) == 1
    assert records[0]["short_description"] == "ETL reconciliation failed"
    assert records[0]["description"] == "Source-to-target reconciliation failed. Missing: 1; Extra: 0."
    assert records[0]["impact"] == records[0]["urgency"] == "2"
    print("ServiceNow simulado: uma criação, campos conferidos e mesmo incidente no reenvio.")
