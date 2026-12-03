import io
import json
from unittest.mock import Mock
from urllib.error import HTTPError

import pytest

from etl.servicenow import publish_incident, ServiceNowError


@pytest.fixture
def config(monkeypatch):
    for key, value in {"URL": "https://example.service-now.com",
                       "USER": "test", "PASSWORD": "secret"}.items():
        monkeypatch.setenv("SERVICENOW_" + key, value)


@pytest.fixture
def audit():
    return {"reconciliation_status": "FAILED",
            "missing_in_warehouse": ["private-id"], "extra_in_warehouse": []}


def response(result):
    return io.BytesIO(json.dumps({"result": result}).encode())


def test_pass_skips_network():
    transport = Mock()
    assert publish_incident({"reconciliation_status": "PASSED"}, "etl",
                            opener=transport) == {"status": "skipped"}
    transport.open.assert_not_called()


def test_create(config, audit):
    transport = Mock()
    transport.open.side_effect = [response([]), response({"sys_id": "abc", "number": "INC1"})]
    assert publish_incident(audit, "etl", opener=transport)["status"] == "created"
    req = transport.open.call_args_list[1].args[0]
    assert req.get_method() == "POST"
    assert "private-id" not in req.data.decode()
    assert json.loads(req.data)["impact"] == "2"


def test_existing(config, audit):
    transport = Mock()
    transport.open.return_value = response([{"sys_id": "abc"}])
    assert publish_incident(audit, "etl", opener=transport)["status"] == "existing"
    assert transport.open.call_count == 1


@pytest.mark.parametrize("code", [401, 403, 429, 500])
def test_http_failure(config, audit, code):
    transport = Mock()
    transport.open.side_effect = HTTPError("https://example.com", code, "secret", {}, None)
    with pytest.raises(ServiceNowError, match="ServiceNow request failed"):
        publish_incident(audit, "etl", opener=transport)
    assert transport.open.call_count == 1


def test_invalid_url(config, audit, monkeypatch):
    monkeypatch.setenv("SERVICENOW_URL", "http://example.com")
    transport = Mock()
    with pytest.raises(ServiceNowError):
        publish_incident(audit, "etl", opener=transport)
    transport.open.assert_not_called()
