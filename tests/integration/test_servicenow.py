import io
import json
from unittest.mock import Mock
from urllib.error import HTTPError

import pytest

from etl.servicenow import publish_incident, ServiceNowError


@pytest.fixture
def config(monkeypatch, tmp_path):
    monkeypatch.setenv("SERVICENOW_LEDGER_PATH", str(tmp_path / "servicenow.db"))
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


@pytest.mark.parametrize("code", [400, 401, 403, 404])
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


@pytest.mark.parametrize("code", [429, 500, 502, 503, 504])
def test_retry_exhaustion(config, audit, code):
    transport, sleep = Mock(), Mock()
    transport.open.side_effect = [
        HTTPError("https://example.com", code, "secret", {}, None)
        for _ in range(3)
    ]
    with pytest.raises(ServiceNowError, match="ServiceNow request failed"):
        publish_incident(audit, "etl", opener=transport, sleep=sleep)
    assert transport.open.call_count == 3
    assert [call.args[0] for call in sleep.call_args_list] == [1, 2]
    assert all(call.args[0].get_method() == "GET"
               for call in transport.open.call_args_list)


def test_retry_after_then_success(config, audit):
    transport, sleep = Mock(), Mock()
    transport.open.side_effect = [
        HTTPError("https://example.com", 429, "", {"Retry-After": "7"}, None),
        response([{"sys_id": "abc"}]),
    ]
    assert publish_incident(audit, "etl", opener=transport, sleep=sleep)["status"] == "existing"
    sleep.assert_called_once_with(7)


def test_retry_after_exceeds_budget(config, audit):
    transport, sleep = Mock(), Mock()
    transport.open.side_effect = HTTPError(
        "https://example.com", 429, "", {"Retry-After": "120"}, None)
    with pytest.raises(ServiceNowError):
        publish_incident(audit, "etl", opener=transport, sleep=sleep)
    sleep.assert_not_called()
    assert transport.open.call_count == 1


def test_post_timeout_is_not_retried(config, audit):
    transport, sleep = Mock(), Mock()
    transport.open.side_effect = [response([]), TimeoutError()]
    with pytest.raises(ServiceNowError):
        publish_incident(audit, "etl", opener=transport, sleep=sleep)
    assert transport.open.call_count == 2
    sleep.assert_not_called()


def test_get_timeout_recovers(config, audit):
    transport, sleep = Mock(), Mock()
    transport.open.side_effect = [TimeoutError(), response([{"sys_id": "abc"}])]
    assert publish_incident(audit, "etl", opener=transport, sleep=sleep)["status"] == "existing"
    sleep.assert_called_once_with(1)


def test_concurrent_publication(config, audit):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    lookups = Barrier(2)
    requests = []

    def open_request(req, timeout):
        requests.append(req.get_method())
        if req.get_method() == "GET":
            lookups.wait(timeout=3)
            return response([])
        return response({"sys_id": "abc", "number": "INC1"})

    transport = Mock()
    transport.open.side_effect = open_request

    def publish():
        try:
            return publish_incident(audit, "concurrent", opener=transport)["status"]
        except ServiceNowError:
            return "pending"

    with ThreadPoolExecutor(max_workers=2) as workers:
        outcomes = list(workers.map(lambda _: publish(), range(2)))
    assert requests.count("POST") == 1
    assert sorted(outcomes) == ["created", "pending"]


def test_ambiguous_post_keeps_claim_and_reconciles(config, audit):
    transport = Mock()
    transport.open.side_effect = [
        response([]), TimeoutError(), response([]), response([{"sys_id": "abc"}]),
    ]

    with pytest.raises(ServiceNowError, match="request failed"):
        publish_incident(audit, "etl", opener=transport)
    with pytest.raises(ServiceNowError, match="pending reconciliation"):
        publish_incident(audit, "etl", opener=transport)

    assert publish_incident(audit, "etl", opener=transport)["incident"]["sys_id"] == "abc"
    assert [call.args[0].get_method() for call in transport.open.call_args_list] == [
        "GET", "POST", "GET", "GET",
    ]


def test_diagnostic_only_reads_and_checks_fields(config):
    from etl.servicenow import INCIDENT_FIELDS, ServiceNowClient

    transport = Mock()
    transport.open.side_effect = [
        response([dict.fromkeys(INCIDENT_FIELDS, "visible")]),
        response([{"sys_id": "abc"}]),
    ]
    client = ServiceNowClient(opener=transport)

    client.check_read_configuration()
    with pytest.raises(ServiceNowError, match="all expected fields"):
        client.check_read_configuration()
    assert [call.args[0].get_method() for call in transport.open.call_args_list] == ["GET", "GET"]


def test_homologation_smoke_with_simulated_table(config):
    from threading import Lock
    from urllib.parse import parse_qs, urlsplit

    from etl.incident_flow import run_flow
    from etl.servicenow import ServiceNowClient, incident_fields
    from scripts.servicenow_homologation import AUDIT, run_smoke

    scope = "servicenow-smoke-simulated"
    approval = run_flow(AUDIT, scope)["review_digest"]
    fields = incident_fields(AUDIT, scope)
    sample = {**fields, "correlation_id": "sample", "sys_id": "sample", "number": "INC0"}
    incidents = []
    lock = Lock()

    def open_request(req, timeout):
        with lock:
            if req.get_method() == "POST":
                incident = {**json.loads(req.data), "sys_id": "abc", "number": "INC1"}
                incidents.append(incident)
                return response(incident)
            query = parse_qs(urlsplit(req.full_url).query).get("sysparm_query")
            if query is None:
                return response([sample])
            return response([row for row in incidents if query == [
                f"correlation_id={row['correlation_id']}",
            ]])

    transport = Mock()
    transport.open.side_effect = open_request
    client = ServiceNowClient(opener=transport)

    with pytest.raises(RuntimeError, match="digest does not match"):
        run_smoke(client, scope, "invalid", fields)
    transport.open.assert_not_called()
    run_smoke(client, scope, approval, fields)
    assert incidents == [{
        "sys_id": "abc", "number": "INC1",
        "correlation_id": fields["correlation_id"],
        "short_description": "ETL reconciliation failed",
        "description": "Source-to-target reconciliation failed. Missing: 1; Extra: 0.",
        "impact": "2", "urgency": "2",
    }]


def test_pdi_mode_rejects_non_pdi_origin(config):
    from etl.servicenow import ServiceNowClient

    with pytest.raises(ServiceNowError, match="PDI origin"):
        ServiceNowClient(pdi_only=True)


def test_duplicate_correlation_fails_closed(config, audit):
    transport = Mock()
    transport.open.return_value = response([{"sys_id": "abc"}, {"sys_id": "def"}])
    with pytest.raises(ServiceNowError, match="Multiple incidents"):
        publish_incident(audit, "etl", opener=transport)
    assert transport.open.call_count == 1


def test_manual_publication_rejects_approval_for_different_fields(config, monkeypatch):
    from etl.incident_flow import run_flow
    from etl.servicenow import incident_fields
    from scripts.servicenow_homologation import AUDIT, draft_approval, main

    scope = "servicenow-smoke-simulated"
    fields = {**incident_fields(AUDIT, scope), "urgency": "3"}
    digest = draft_approval(run_flow(AUDIT, scope)["review_digest"], fields)
    monkeypatch.setenv("SERVICENOW_SMOKE_APPROVAL", digest)
    monkeypatch.setenv("SERVICENOW_URL", "https://dev123.service-now.com")
    monkeypatch.setattr("sys.argv", ["servicenow_homologation", "publish", "--scope", scope])
    transport = Mock()
    monkeypatch.setattr("etl.servicenow.build_opener", lambda *_: transport)

    with pytest.raises(SystemExit, match="1"):
        main()
    transport.open.assert_not_called()
