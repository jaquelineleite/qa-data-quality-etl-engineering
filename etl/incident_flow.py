"""Coordinate incident drafting and explicitly authorized publication."""
import argparse
import hashlib
import json
import re
from pathlib import Path

from etl.incident_documentation import build_incident, render_markdown
from etl.servicenow import publish_incident, ServiceNowError


def run_flow(audit, scope, *, approval=None, publish=False, publisher=publish_incident):
    if not isinstance(scope, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", scope):
        raise ValueError("Invalid scope")
    incident = build_incident(audit)
    if incident is None:
        return {"status": "skipped"}
    draft = render_markdown(incident)
    # Bind review to scope, execution and aggregate draft, without exposing IDs.
    timestamp = audit.get("execution_timestamp_utc")
    if not isinstance(timestamp, str) or not timestamp.strip():
        raise ValueError("Missing audit timestamp")
    digest = hashlib.sha256(json.dumps(
        [scope, timestamp, draft], ensure_ascii=False).encode()).hexdigest()
    result = {"status": "review_required", "draft": draft, "review_digest": digest}
    if approval != digest:
        return result
    result["status"] = "reviewed"
    if not publish:
        return result
    try:
        response = publisher(audit, scope)
    except ServiceNowError:
        return {**result, "status": "publication_unconfirmed"}
    if not isinstance(response, dict) or response.get("status") not in ("created", "existing"):
        return {**result, "status": "publication_unconfirmed"}
    return {**result, "status": response["status"]}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--audit", default="reports/etl-audit.json")
    parser.add_argument("--scope", required=True)
    parser.add_argument("--approve-digest")
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    try:
        result = run_flow(json.loads(Path(args.audit).read_text(encoding="utf-8")),
                          args.scope, approval=args.approve_digest, publish=args.publish)
    except (ValueError, KeyError, TypeError, OSError):
        parser.exit(2, "Invalid audit or configuration\n")
    print(json.dumps(result, ensure_ascii=False))
    if args.publish and result["status"] not in ("created", "existing", "skipped"):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
