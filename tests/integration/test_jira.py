"""Jira Cloud contract tests against a loopback HTTP simulator."""
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request, build_opener

import pytest

from etl import jira as jira_module
from etl.incident_flow import run_flow
from etl.jira import JiraClient, JiraError, publish_incident
from etl.servicenow import NoRedirect

AUDIT = {
    "source_records": 5, "staging_records": 3, "warehouse_records": 2,
    "rejected_records": 2, "missing_in_warehouse": ["private-transaction"],
    "extra_in_warehouse": [], "execution_timestamp_utc": "2026-12-08T12:00:00+00:00",
    "reconciliation_status": "FAILED",
}


@pytest.fixture
def jira(monkeypatch):
    calls, responses, sleeps = [], [], []
    for key, value in {
        "JIRA_URL": "https://tenant.example.test", "JIRA_USER": "user@example.test",
        "JIRA_API_TOKEN": "synthetic-secret", "JIRA_PROJECT_KEY": "ETL",
        "JIRA_ISSUE_TYPE_ID": "101", "JIRA_HIGH_PRIORITY_ID": "2",
    }.items():
        monkeypatch.setenv(key, value)

    class Handler(BaseHTTPRequestHandler):
        def handle_api(self):
            length = int(self.headers.get("Content-Length", 0))
            payload = json.loads(self.rfile.read(length)) if length else None
            calls.append((self.command, self.path, self.headers.get("Authorization"), payload))
            status, headers, body = responses.pop(0)
            self.send_response(status)
            for key, value in headers.items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

        do_GET = do_POST = handle_api

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()

        class LoopbackTransport:
            def open(self, req, timeout):
                path = urlsplit(req.full_url)
                target = f"http://127.0.0.1:{server.server_port}{path.path}"
                if path.query:
                    target += "?" + path.query
                return build_opener(NoRedirect()).open(
                    Request(target, data=req.data, headers=dict(req.header_items()),
                            method=req.method), timeout=timeout)

        try:
            yield JiraClient(opener=LoopbackTransport(), sleep=sleeps.append), calls, responses, sleeps
        finally:
            server.shutdown()
            thread.join()


def test_requires_review_and_preserves_idempotency(jira, tmp_path):
    client, calls, responses, _ = jira
    responses.extend([(200, {}, {"issues": []}), (201, {}, {"key": "ETL-42"})])

    def publisher(audit, scope):
        return publish_incident(audit, scope, client=client, ledger_path=tmp_path / "jira.db")

    draft = run_flow(AUDIT, "batch", publish=True, publisher=publisher)
    assert draft["status"] == "review_required"
    assert calls == []
    approved = draft["review_digest"]
    assert run_flow(AUDIT, "batch", approval=approved, publisher=publisher)["status"] == "reviewed"
    assert calls == []
    assert run_flow(AUDIT, "batch", approval=approved, publish=True, publisher=publisher)["status"] == "created"
    assert run_flow(AUDIT, "batch", approval=approved, publish=True, publisher=publisher)["status"] == "existing"

    lookup, creation = calls
    assert lookup[0] == "GET" and lookup[1].startswith("/rest/api/3/search/jql?")
    assert creation[:2] == ("POST", "/rest/api/3/issue")
    assert creation[2].startswith("Basic ")
    fields = creation[3]["fields"]
    assert fields["priority"] == {"id": "2"}
    assert fields["project"] == {"key": "ETL"}
    assert fields["description"]["type"] == "doc"
    assert fields["labels"][1] in parse_qs(urlsplit(lookup[1]).query)["jql"][0]
    assert "private-transaction" not in json.dumps(fields)


@pytest.mark.parametrize("status", [400, 401, 403, 404])
def test_permanent_http_errors_are_sanitized(jira, status):
    client, calls, responses, sleeps = jira
    responses.append((status, {}, {"error": "sensitive response"}))
    with pytest.raises(JiraError, match=f"^Jira HTTP {status}$"):
        client.search("etl-test")
    assert len(calls) == 1 and sleeps == []


@pytest.mark.parametrize(("status", "headers", "delay"), [(429, {"Retry-After": "3"}, 3), (503, {}, 1)])
def test_retries_reads_with_backoff(jira, status, headers, delay):
    client, calls, responses, sleeps = jira
    responses.extend([(status, headers, {}), (200, {}, {"issues": [{"key": "ETL-7"}]})])
    assert client.search("etl-test") == "ETL-7"
    assert len(calls) == 2 and sleeps == [delay]


def test_refuses_retry_before_advertised_limit(jira):
    client, calls, responses, sleeps = jira
    responses.append((429, {"Retry-After": "120"}, {}))
    with pytest.raises(JiraError, match="HTTP 429"):
        client.search("etl-test")
    assert len(calls) == 1 and sleeps == []


def test_ambiguous_post_is_never_repeated(jira, tmp_path):
    client, calls, responses, _ = jira
    ledger = tmp_path / "jira.db"
    responses.extend([
        (200, {}, {"issues": []}), (502, {}, {}),
        (200, {}, {"issues": []}), (200, {}, {"issues": [{"key": "ETL-7"}]}),
    ])
    with pytest.raises(JiraError, match="HTTP 502"):
        publish_incident(AUDIT, "batch", ledger_path=ledger, client=client)
    with pytest.raises(JiraError, match="pending reconciliation"):
        publish_incident(AUDIT, "batch", ledger_path=ledger, client=client)
    result = publish_incident(AUDIT, "batch", ledger_path=ledger, client=client)
    assert result == {"status": "existing", "key": "ETL-7"}
    assert [call[0] for call in calls] == ["GET", "POST", "GET", "GET"]


def test_invalid_config_does_not_contact_jira(monkeypatch):
    monkeypatch.setenv("JIRA_URL", "http://tenant.example.test")
    with pytest.raises(JiraError, match="Invalid Jira configuration"):
        JiraClient()


def test_transport_timeout_retries_reads_without_leaking_details(jira):
    client, _, _, sleeps = jira

    class TimeoutTransport:
        def open(self, request, timeout):
            assert timeout == 15
            raise TimeoutError("internal address")

    client.opener = TimeoutTransport()
    with pytest.raises(JiraError, match="^Jira transport unavailable$"):
        client.search("etl-test")
    assert sleeps == [1, 2]


def test_no_external_call_when_audit_passes():
    result = run_flow(
        {**AUDIT, "reconciliation_status": "PASSED"}, "batch",
        publish=True, publisher=lambda *_: pytest.fail("Unexpected external call"),
    )
    assert result == {"status": "skipped"}


def test_get_issue_reads_contract_fields(jira):
    client, calls, responses, _ = jira
    fields = client.issue_fields("etl-test", AUDIT)
    responses.append((200, {}, {"key": "ETL-42", "fields": fields}))
    assert client.get_issue("ETL-42") == fields
    method, url, _, body = calls[0]
    assert method == "GET" and body is None
    parsed = urlsplit(url)
    assert parsed.path == "/rest/api/3/issue/ETL-42"
    assert set(parse_qs(parsed.query)["fields"][0].split(",")) == set(fields)


@pytest.mark.parametrize("issue", [
    {"key": "ETL-43", "fields": {}},
    {"key": "ETL-42", "fields": []},
])
def test_get_issue_rejects_invalid_response(jira, issue):
    client, _, responses, _ = jira
    responses.append((200, {}, issue))
    with pytest.raises(JiraError, match="Invalid Jira issue response"):
        client.get_issue("ETL-42")


@pytest.mark.parametrize("lookup", [
    {"issues": [], "nextPageToken": "next"},
    {"issues": [{"key": "ETL-42"}], "isLast": False},
    {"issues": [{"key": "ETL-42"}, {"key": "ETL-43"}], "isLast": True},
])
def test_unconfirmed_lookup_blocks_publication(jira, tmp_path, lookup):
    client, calls, responses, _ = jira
    responses.append((200, {}, lookup))
    with pytest.raises(JiraError, match="Invalid or ambiguous Jira lookup"):
        publish_incident(AUDIT, "batch", ledger_path=tmp_path / "jira.db", client=client)
    assert [call[0] for call in calls] == ["GET"]


def test_checks_jira_create_metadata_and_permissions(jira):
    client, calls, responses, _ = jira
    responses.extend([
        (200, {}, {"key": "ETL"}),
        (200, {}, {"permissions": {
            "BROWSE_PROJECTS": {"havePermission": True},
            "CREATE_ISSUES": {"havePermission": True},
        }}),
        (200, {}, {"startAt": 0, "total": 4, "fields": [
            {"fieldId": "summary"}, {"fieldId": "description"},
        ]}),
        (200, {}, {"startAt": 2, "total": 4, "results": [
            {"fieldId": "labels"}, {"fieldId": "priority", "allowedValues": [{"id": "2"}]},
        ]}),
    ])
    client.check_create_configuration()
    paths = [urlsplit(call[1]) for call in calls]
    assert [call[0] for call in calls] == ["GET"] * 4
    assert paths[0].path == "/rest/api/3/project/ETL"
    assert parse_qs(paths[1].query)["permissions"] == ["BROWSE_PROJECTS,CREATE_ISSUES"]
    assert paths[2].path == "/rest/api/3/issue/createmeta/ETL/issuetypes/101"
    assert parse_qs(paths[3].query)["startAt"] == ["2"]


@pytest.mark.parametrize("has_priority", [True, False])
def test_read_only_cli_checks_metadata_without_scope_or_digest(
    jira, monkeypatch, capsys, has_priority
):
    client, calls, responses, _ = jira
    client.url = "https://tenant.atlassian.net"
    monkeypatch.setattr(jira_module, "JiraClient", lambda: client)
    monkeypatch.setattr(sys, "argv", ["jira", "--check-create-configuration"])
    fields = [{"fieldId": key} for key in ("summary", "description", "labels")]
    if has_priority:
        fields.append({"fieldId": "priority", "allowedValues": [{"id": "2"}]})
    responses.extend([
        (200, {}, {"key": "ETL"}),
        (200, {}, {"permissions": {
            "BROWSE_PROJECTS": {"havePermission": True},
            "CREATE_ISSUES": {"havePermission": True},
        }}),
        (200, {}, {"startAt": 0, "total": len(fields), "results": fields}),
    ])

    if has_priority:
        assert jira_module.main() == 0
        assert "Jira Cloud preflight passed" in capsys.readouterr().out
    else:
        with pytest.raises(SystemExit) as error:
            jira_module.main()
        assert error.value.code == 1
        assert capsys.readouterr().err == "Jira issue type is missing required create fields: priority\n"

    assert len(calls) == 3
    assert all(method == "GET" and payload is None for method, _, _, payload in calls)


def test_read_only_cli_cannot_publish(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["jira", "--check-create-configuration", "--publish"])
    monkeypatch.setattr(jira_module, "JiraClient", lambda: pytest.fail("Unexpected Jira client"))
    with pytest.raises(SystemExit) as error:
        jira_module.main()
    assert error.value.code == 2


def test_missing_create_permission_stops_before_metadata(jira):
    client, calls, responses, _ = jira
    responses.extend([
        (200, {}, {"key": "ETL"}),
        (200, {}, {"permissions": {
            "BROWSE_PROJECTS": {"havePermission": True},
            "CREATE_ISSUES": {"havePermission": False},
        }}),
    ])
    with pytest.raises(JiraError, match="requires Browse Projects and Create Issues"):
        client.check_create_configuration()
    assert len(calls) == 2


@pytest.mark.parametrize(("field", "message"), [
    ({"fieldId": "other"}, "missing required create fields: labels$"),
    ({"fieldId": "labels"}, "priority is unavailable"),
])
def test_rejects_missing_labels_or_unavailable_priority(jira, field, message):
    client, _, responses, _ = jira
    responses.extend([
        (200, {}, {"key": "ETL"}),
        (200, {}, {"permissions": {
            "BROWSE_PROJECTS": {"havePermission": True},
            "CREATE_ISSUES": {"havePermission": True},
        }}),
        (200, {}, {"startAt": 0, "total": 4, "fields": [
            {"fieldId": "summary"}, {"fieldId": "description"}, field,
            {"fieldId": "priority", "allowedValues": [{"id": "9"}]},
        ]}),
    ])
    with pytest.raises(JiraError, match=message):
        client.check_create_configuration()


def test_concurrent_publications_send_one_post(jira, tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    client, calls, responses, _ = jira
    responses.extend([(200, {}, {"issues": []}), (200, {}, {"issues": []}),
                      (201, {}, {"key": "ETL-42"})])
    original_search = client.search
    both_searched = Barrier(2, timeout=5)

    def search(label):
        result = original_search(label)
        both_searched.wait()
        return result

    client.search = search

    def publish():
        try:
            return publish_incident(AUDIT, "batch", ledger_path=tmp_path / "jira.db", client=client)
        except JiraError as error:
            assert str(error) == "Jira publication pending reconciliation"
            return None

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: publish(), range(2)))
    assert results.count({"status": "created", "key": "ETL-42"}) == 1
    assert results.count(None) == 1
    assert [call[0] for call in calls] == ["GET", "GET", "POST"]
