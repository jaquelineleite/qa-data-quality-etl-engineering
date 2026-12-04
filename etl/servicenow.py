"""Publish reconciliation incidents without exposing transaction identifiers."""
import base64
import hashlib
import json
import os
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError


class ServiceNowError(RuntimeError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def retry_delay(headers, attempt):
    delay = 2 ** attempt
    value = headers.get("Retry-After") if headers else None
    if value:
        try:
            requested = int(value)
        except ValueError:
            try:
                requested = (parsedate_to_datetime(value) -
                             datetime.now(timezone.utc)).total_seconds()
            except (ValueError, TypeError, OverflowError):
                requested = 0
        delay = max(delay, requested)
    return delay


def publish_incident(audit, scope, *, opener=None, sleep=None):
    if audit["reconciliation_status"] == "PASSED":
        return {"status": "skipped"}
    if audit["reconciliation_status"] != "FAILED" or not scope.strip():
        raise ValueError("Invalid reconciliation status or scope")
    url = os.environ.get("SERVICENOW_URL", "").rstrip("/")
    parsed = urlsplit(url)
    user = os.environ.get("SERVICENOW_USER")
    password = os.environ.get("SERVICENOW_PASSWORD")
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username
            or parsed.password or parsed.path or parsed.query or parsed.fragment
            or not user or not password):
        raise ServiceNowError("Invalid ServiceNow configuration")
    endpoint = url + "/api/now/table/incident"
    key = "etl-" + hashlib.sha256(scope.encode()).hexdigest()
    auth = base64.b64encode(f"{user}:{password}".encode()).decode()
    headers = {"Authorization": "Basic " + auth, "Accept": "application/json",
               "Content-Type": "application/json"}
    transport = opener or build_opener(NoRedirect())

    pause = sleep if sleep is not None else time.sleep

    def request(method, target, payload=None):
        data = None if payload is None else json.dumps(payload).encode()
        attempts = 3 if method == "GET" else 1
        for attempt in range(attempts):
            delay = 2 ** attempt
            try:
                with transport.open(Request(target, data=data, headers=headers,
                                            method=method), timeout=15) as response:
                    return json.load(response)["result"]
            except HTTPError as exc:
                retryable = exc.code in (429, 500, 502, 503, 504)
                delay = retry_delay(exc.headers, attempt)
                exc.close()
            except (URLError, TimeoutError) as exc:
                retryable = isinstance(exc, TimeoutError) or isinstance(
                    getattr(exc, "reason", None), TimeoutError)
            except (ValueError, KeyError):
                retryable = False
            if not retryable or attempt + 1 == attempts or delay > 30:
                raise ServiceNowError("ServiceNow request failed") from None
            pause(delay)

    query = urlencode({"sysparm_query": f"correlation_id={key}^active=true",
                       "sysparm_fields": "sys_id,number", "sysparm_limit": "1"})
    existing = request("GET", endpoint + "?" + query)
    if not isinstance(existing, list):
        raise ServiceNowError("Unexpected lookup response")
    if existing:
        return {"status": "existing", "incident": existing[0]}
    payload = {"correlation_id": key, "short_description": "ETL reconciliation failed",
               "description": "Source-to-target reconciliation failed. "
               f"Missing: {len(audit['missing_in_warehouse'])}; "
               f"Extra: {len(audit['extra_in_warehouse'])}.",
               "impact": "2", "urgency": "2"}
    result = request("POST", endpoint, payload)
    if not isinstance(result, dict) or not result.get("sys_id"):
        raise ServiceNowError("Unexpected incident response")
    return {"status": "created", "incident": {"sys_id": result["sys_id"],
                                              "number": result.get("number")}}


if __name__ == "__main__":
    import argparse
    from pathlib import Path
    parser = argparse.ArgumentParser()
    parser.add_argument("--audit", default="reports/etl-audit.json")
    parser.add_argument("--scope", required=True)
    args = parser.parse_args()
    print(json.dumps(publish_incident(json.loads(Path(args.audit).read_text(
        encoding="utf-8")), args.scope)))
