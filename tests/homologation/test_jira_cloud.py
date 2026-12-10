"""Opt-in Jira Cloud smoke using the same reviewed publisher as the CLI."""

import hashlib
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from etl.incident_flow import run_flow
from etl.jira import JiraClient, publish_incident


@pytest.mark.skipif(os.getenv("JIRA_LIVE_TEST") != "1", reason="Jira Cloud smoke is opt-in")
def test_reviewed_publication_and_readback(tmp_path):
    audit = json.loads(Path(__file__).with_name("jira-audit.json").read_text(encoding="utf-8"))
    scope = os.environ.get("JIRA_SMOKE_SCOPE", "")
    approval = os.environ.get("JIRA_SMOKE_APPROVAL", "")
    if not scope.startswith("jira-smoke-"):
        pytest.fail("Use a unique scope beginning with jira-smoke-")

    def reject_unapproved(*_):
        pytest.fail("Publication attempted without the approved digest")

    review = run_flow(audit, scope, approval=approval, publisher=reject_unapproved)
    if review["status"] != "reviewed":
        pytest.fail("The supplied digest does not match the synthetic audit and scope")

    client = JiraClient()
    hostname = urlsplit(client.url).hostname
    if not hostname.endswith(".atlassian.net"):
        pytest.fail("Configure the HTTPS origin of the Jira Cloud test tenant")

    client.check_create_configuration()
    print("Jira Cloud preflight passed: project, permissions, issue type, priority and labels")

    label = "etl-" + hashlib.sha256(scope.encode()).hexdigest()
    ledger_path = tmp_path / "jira.db"

    publications = []

    def publisher(data, approved_scope):
        result = publish_incident(data, approved_scope, ledger_path=ledger_path, client=client)
        publications.append(result)
        return result

    created = run_flow(audit, scope, approval=approval, publish=True, publisher=publisher)
    if created["status"] != "created":
        pytest.fail("Expected a new Jira issue for the approved synthetic scope")

    key = publications[-1]["key"]
    fields = client.get_issue(key)
    expected = client.issue_fields(label, audit)
    for field in ("project", "issuetype", "priority"):
        value = fields.get(field)
        if not isinstance(value, dict) or any(value.get(k) != v for k, v in expected[field].items()):
            pytest.fail(f"Unexpected Jira {field} in readback")
    labels = fields.get("labels")
    if not isinstance(labels, list) or any(item not in labels for item in expected["labels"]):
        pytest.fail("Jira readback is missing the expected labels")
    if fields.get("description") != expected["description"] or fields.get("summary") != expected["summary"]:
        pytest.fail("Jira readback differs from the approved synthetic payload")

    repeated = run_flow(audit, scope, approval=approval, publish=True, publisher=publisher)
    if repeated["status"] != "existing" or publications[-1]["key"] != key:
        pytest.fail("Repeating publication must return the same issue")
    print(f"Jira Cloud validated: issue={key} correlation={label} outcomes=created,existing")
