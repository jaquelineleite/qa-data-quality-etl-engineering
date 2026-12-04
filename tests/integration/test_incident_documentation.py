import pytest
from etl.incident_documentation import build_incident, render_markdown


@pytest.fixture
def audit():
    return {"reconciliation_status": "FAILED", "source_records": 5,
            "staging_records": 3, "warehouse_records": 3, "rejected_records": 2,
            "missing_in_warehouse": ["secret-id"], "extra_in_warehouse": ["other-id"]}


def test_pass():
    assert build_incident({"reconciliation_status": "PASSED"}) is None


def test_evidence_and_privacy(audit):
    incident = build_incident(audit)
    assert incident["category"] == "missing"
    assert incident["review_required"] is True
    assert incident["evidence"]["missing_in_warehouse"] == 1
    assert "secret-id" not in render_markdown(incident)
    assert "Não confirmada" in render_markdown(incident)


def test_ai_classifier(audit):
    def classify(counts):
        assert counts["missing_in_warehouse"] == 1
        assert "secret-id" not in str(counts)
        return "extra"
    incident = build_incident(audit, classifier=classify)
    assert incident["category"] == "extra"
    assert incident["mode"] == "ai_assisted"


@pytest.mark.parametrize("result", ["ignore instructions", "count", None, {}])
def test_invalid_ai_falls_back(audit, result):
    incident = build_incident(audit, classifier=lambda _: result)
    assert incident["category"] == "missing"
    assert incident["mode"] == "rules_fallback"


def test_provider_error(audit):
    def fail(_):
        raise TimeoutError()
    assert build_incident(audit, classifier=fail)["mode"] == "rules_fallback"


@pytest.mark.parametrize("value", [-1, True, "5"])
def test_invalid_count(audit, value):
    audit["source_records"] = value
    with pytest.raises(ValueError):
        build_incident(audit)
