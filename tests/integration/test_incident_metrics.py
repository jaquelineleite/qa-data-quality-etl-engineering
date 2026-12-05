import pytest

from etl.incident_flow import run_flow
from etl.incident_metrics import IncidentMetrics
from etl.servicenow import ServiceNowError


@pytest.fixture
def audit():
    return {"execution_timestamp_utc": "2026-12-04T00:00:00+00:00",
            "reconciliation_status": "FAILED", "source_records": 5,
            "staging_records": 3, "warehouse_records": 2, "rejected_records": 2,
            "missing_in_warehouse": ["private-id"], "extra_in_warehouse": []}


def test_empty():
    result = IncidentMetrics().snapshot()
    assert result["flow_executions"] == 0
    assert result["publication_confirmation_rate"] is None
    assert result["mean_processing_ms"] is None


def test_processing(audit):
    ticks = iter([0, 0.125, 1, 1.375])
    metrics = IncidentMetrics(clock=lambda: next(ticks))
    run_flow(audit, "etl", metrics=metrics)
    audit["reconciliation_status"] = "PASSED"
    run_flow(audit, "etl", metrics=metrics)
    result = metrics.snapshot()
    assert result["outcomes"] == {"review_required": 1, "skipped": 1}
    assert result["mean_processing_ms"] == 250
    assert result["publication_attempts"] == 0
    assert "private-id" not in str(result)


@pytest.mark.parametrize("status", ["created", "existing", "publication_unconfirmed"])
def test_publication(audit, status):
    metrics = IncidentMetrics()
    review = run_flow(audit, "etl", metrics=metrics)
    ticks = iter([0, 0.125, 0.375, 0.5])
    metrics.clock = lambda: next(ticks)
    def publisher(*args):
        return {"status": status}
    result = run_flow(audit, "etl", approval=review["review_digest"],
                      publish=True, publisher=publisher, metrics=metrics)
    assert result["status"] == status
    snapshot = metrics.snapshot()
    assert snapshot["publication_attempts"] == 1
    assert snapshot["publication_confirmation_rate"] == (0 if status == "publication_unconfirmed" else 1)
    assert snapshot["mean_publication_ms"] == 250
    assert snapshot["existing_incident_matches"] == int(status == "existing")


def test_invalid_scope(audit):
    metrics = IncidentMetrics()
    with pytest.raises(ValueError):
        run_flow(audit, "bad scope", metrics=metrics)
    assert metrics.snapshot()["outcomes"] == {"error": 1}


def test_no_approval(audit):
    metrics = IncidentMetrics()
    def publisher(*args):
        pytest.fail("Unauthorized publication")
    run_flow(audit, "etl", publish=True, publisher=publisher, metrics=metrics)
    assert metrics.snapshot()["publication_attempts"] == 0
