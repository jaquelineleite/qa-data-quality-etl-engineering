"""Exercise the reviewed ServiceNow publisher with synthetic data only."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier

from etl.incident_flow import run_flow
from etl.servicenow import (
    PublicationPending,
    ServiceNowClient,
    ServiceNowError,
    incident_fields,
    publish_incident,
)

AUDIT = {
    "source_records": 5,
    "staging_records": 4,
    "warehouse_records": 3,
    "rejected_records": 1,
    "missing_in_warehouse": ["synthetic-transaction"],
    "extra_in_warehouse": [],
    "execution_timestamp_utc": "2026-01-01T00:00:00+00:00",
    "reconciliation_status": "FAILED",
}


class HomologationError(RuntimeError):
    pass


def draft_approval(review_digest, fields):
    reviewed_payload = json.dumps([review_digest, fields], sort_keys=True).encode()
    return hashlib.sha256(reviewed_payload).hexdigest()


def blocked_publisher(*_):
    raise HomologationError("Publication reached the adapter without explicit approval")


def run_smoke(client, scope, approval, fields):
    for digest in (None, "invalid"):
        result = run_flow(AUDIT, scope, approval=digest, publish=True,
                          publisher=blocked_publisher)
        if result["status"] != "review_required":
            raise HomologationError("Expected publication to require approval")
    result = run_flow(AUDIT, scope, approval=approval, publisher=blocked_publisher)
    if result["status"] != "reviewed":
        raise HomologationError("Approval digest does not match the reviewed draft")
    print("Approval gate passed")

    correlation = fields["correlation_id"]
    client.check_read_configuration()
    if client.lookup(correlation):
        raise HomologationError("Scope already exists; reconcile the previous run before proceeding")

    with TemporaryDirectory() as directory:
        ledger = Path(directory) / "servicenow.sqlite3"
        start = Barrier(2, timeout=10)

        def publish():
            publication = {}

            def publisher(audit, approved_scope):
                try:
                    publication.update(publish_incident(audit, approved_scope, client=client,
                                                       ledger_path=ledger))
                except PublicationPending:
                    publication["status"] = "pending"
                    raise
                return publication

            run_flow(AUDIT, scope, approval=approval, publish=True, publisher=publisher)
            return publication

        def publish_concurrently():
            start.wait()
            return publish()

        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(publish_concurrently)
            second = pool.submit(publish_concurrently)
            outcomes = [first.result(), second.result()]
        created = [item["incident"] for item in outcomes if item.get("status") == "created"]
        if len(created) != 1 or not created[0]["number"]:
            raise HomologationError("Concurrent publication did not confirm exactly one creation")
        incident = created[0]
        for outcome in outcomes:
            if (outcome.get("status") not in ("created", "pending", "existing")
                    or outcome.get("incident", incident) != incident):
                raise HomologationError("Concurrent publication returned an unexpected result")

        repeated = publish()
        if repeated.get("status") != "existing" or repeated.get("incident") != incident:
            raise HomologationError("Repeating publication did not return the same incident")
        rows = client.lookup(correlation)
        if (len(rows) != 1 or rows[0]["sys_id"] != incident["sys_id"]
                or any(rows[0].get(name) != value for name, value in fields.items())):
            raise HomologationError("Readback differs from the approved fields or correlation is duplicated")
    print("ServiceNow PDI validated: one incident, matching fields, concurrent and sequential replay")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("draft", "diagnostic", "publish"))
    parser.add_argument("--scope", default=os.getenv("SERVICENOW_SMOKE_SCOPE", ""))
    args = parser.parse_args()

    try:
        if args.mode == "diagnostic":
            ServiceNowClient(pdi_only=True).check_read_configuration()
            print("ServiceNow PDI read check passed: incident table access and expected fields")
            return
        if not args.scope.startswith("servicenow-smoke-") or args.scope == "servicenow-smoke-":
            parser.exit(1, "Use a unique scope beginning with servicenow-smoke-\n")
        review = run_flow(AUDIT, args.scope)
        fields = incident_fields(AUDIT, args.scope)
        approval = draft_approval(review["review_digest"], fields)
        if args.mode == "draft":
            print(json.dumps({"draft": review["draft"], "incident_fields": fields,
                              "approval_digest": approval}, ensure_ascii=False, indent=2))
            return

        approved_review = (review["review_digest"]
                           if os.getenv("SERVICENOW_SMOKE_APPROVAL") == approval else None)
        run_smoke(ServiceNowClient(pdi_only=True), args.scope, approved_review, fields)
    except (ServiceNowError, HomologationError) as error:
        parser.exit(1, f"{error}\n")
    except (ValueError, OSError, KeyError, TypeError, RuntimeError):
        parser.exit(1, "Invalid ServiceNow smoke inputs or execution state\n")


if __name__ == "__main__":
    main()
