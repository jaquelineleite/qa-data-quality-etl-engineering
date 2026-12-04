from unittest.mock import Mock
import pytest
from etl.incident_flow import run_flow
from etl.servicenow import ServiceNowError


@pytest.fixture
def audit():
    return {"reconciliation_status": "FAILED", "execution_timestamp_utc": "2026-12-04T00:00:00+00:00",
            "source_records": 5, "staging_records": 3, "warehouse_records": 2,
            "rejected_records": 2, "missing_in_warehouse": ["private-id"],
            "extra_in_warehouse": []}


def test_pass_skips():
    publisher = Mock()
    assert run_flow({"reconciliation_status": "PASSED"}, "etl", publish=True,
                    publisher=publisher) == {"status": "skipped"}
    publisher.assert_not_called()


def test_default_review(audit):
    publisher = Mock()
    result = run_flow(audit, "etl", publish=True, publisher=publisher)
    assert result["status"] == "review_required"
    assert "private-id" not in str(result)
    publisher.assert_not_called()


def test_review_without_publication(audit):
    publisher = Mock()
    digest = run_flow(audit, "etl")["review_digest"]
    assert run_flow(audit, "etl", approval=digest, publisher=publisher)["status"] == "reviewed"
    publisher.assert_not_called()


@pytest.mark.parametrize("status", ["created", "existing"])
def test_authorized_publication(audit, status):
    publisher = Mock(return_value={"status": status, "incident": {"sys_id": "private"}})
    digest = run_flow(audit, "etl")["review_digest"]
    result = run_flow(audit, "etl", approval=digest, publish=True, publisher=publisher)
    assert result["status"] == status
    assert "private" not in str(result)
    publisher.assert_called_once_with(audit, "etl")


@pytest.mark.parametrize("change", ["scope", "timestamp", "counts"])
def test_stale_review(audit, change):
    digest = run_flow(audit, "etl")["review_digest"]
    scope = "other" if change == "scope" else "etl"
    if change == "timestamp":
        audit["execution_timestamp_utc"] = "later"
    if change == "counts":
        audit["warehouse_records"] = 1
    publisher = Mock()
    assert run_flow(audit, scope, approval=digest, publish=True,
                    publisher=publisher)["status"] == "review_required"
    publisher.assert_not_called()


def test_unconfirmed_not_retried(audit):
    publisher = Mock(side_effect=ServiceNowError("private-error"))
    digest = run_flow(audit, "etl")["review_digest"]
    result = run_flow(audit, "etl", approval=digest, publish=True, publisher=publisher)
    assert result["status"] == "publication_unconfirmed"
    assert "private-error" not in str(result)
    publisher.assert_called_once()


def test_invalid_scope(audit):
    with pytest.raises(ValueError):
        run_flow(audit, "bad^scope")
