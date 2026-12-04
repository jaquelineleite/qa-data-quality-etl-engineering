import hashlib
import hmac
import io
import json
import time
from unittest.mock import patch

import pytest
from etl.incident_webhook import application, handle, MAX_BODY
from etl.incident_flow import run_flow

SECRET = b"x" * 32
NOW = 1796342400


@pytest.fixture
def event():
    return {"scope": "financial-etl", "audit": {
        "execution_timestamp_utc": "2026-12-04T00:00:00+00:00",
        "reconciliation_status": "FAILED", "source_records": 5,
        "staging_records": 3, "warehouse_records": 2, "rejected_records": 2,
        "missing_in_warehouse": ["private-id"], "extra_in_warehouse": []}}


def signed(body, timestamp=str(NOW)):
    return hmac.new(SECRET, timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()


def send(event):
    body = json.dumps(event).encode()
    return handle(body, str(NOW), signed(body), SECRET, now=NOW)


def test_review_only(event):
    with patch("etl.incident_webhook.run_flow", wraps=run_flow) as flow:
        code, result = send(event)
        flow.assert_called_once_with(event["audit"], event["scope"])
    assert code == 200
    assert result["status"] == "review_required"
    assert "private-id" not in str(result)


def test_pass(event):
    event["audit"]["reconciliation_status"] = "PASSED"
    assert send(event) == (200, {"status": "skipped"})


@pytest.mark.parametrize("kind", ["missing", "wrong", "tampered", "expired", "future"])
def test_authentication(event, kind):
    body = json.dumps(event).encode()
    stamp = str(NOW + {"expired": -301, "future": 301}.get(kind, 0))
    signature = signed(body, stamp)
    if kind == "missing":
        signature = None
    elif kind == "wrong":
        signature = "0" * 64
    elif kind == "tampered":
        body += b" "
    assert handle(body, stamp, signature, SECRET, now=NOW)[0] == 401


@pytest.mark.parametrize("field,value", [("scope", "bad^scope"), ("publish", True),
    ("approval", "anything"), ("audit", None)])
def test_invalid_event(event, field, value):
    event[field] = value
    assert send(event)[0] == 400


@pytest.mark.parametrize("field,value", [("source_records", True),
    ("missing_in_warehouse", "id"), ("execution_timestamp_utc", "2026-12-04"),
    ("reconciliation_status", "UNKNOWN")])
def test_invalid_audit(event, field, value):
    event["audit"][field] = value
    assert send(event)[0] == 400


def test_duplicate_json():
    body = b'{"scope":"a","scope":"b","audit":{}}'
    assert handle(body, str(NOW), signed(body), SECRET, now=NOW)[0] == 400


def test_limits():
    assert handle(b"x" * (MAX_BODY + 1), "", "", SECRET)[0] == 413
    assert handle(b"", "", "", b"short")[0] == 503


def test_wsgi(event, monkeypatch):
    monkeypatch.setenv("ETL_WEBHOOK_SECRET", SECRET.decode())
    body = json.dumps(event).encode()
    stamp = str(int(time.time()))
    env = {"PATH_INFO": "/webhooks/etl", "REQUEST_METHOD": "POST",
           "CONTENT_TYPE": "application/json", "CONTENT_LENGTH": str(len(body)),
           "wsgi.input": io.BytesIO(body), "HTTP_X_WEBHOOK_TIMESTAMP": stamp,
           "HTTP_X_WEBHOOK_SIGNATURE": signed(body, stamp)}
    statuses = []
    result = application(env, lambda status, headers: statuses.append(status))
    assert statuses == ["200 OK"]
    assert json.loads(b"".join(result))["status"] == "review_required"
