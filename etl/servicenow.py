"""Publish reconciliation incidents without exposing transaction identifiers."""
import base64
import hashlib
import json
import os
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from http.client import HTTPException
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError


class ServiceNowError(RuntimeError):
    pass


class PublicationPending(ServiceNowError):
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


INCIDENT_FIELDS = ("sys_id", "number", "correlation_id", "short_description",
                   "description", "impact", "urgency")


def incident_fields(audit, scope):
    return {
        "correlation_id": "etl-" + hashlib.sha256(scope.encode()).hexdigest(),
        "short_description": "ETL reconciliation failed",
        "description": "Source-to-target reconciliation failed. "
        f"Missing: {len(audit['missing_in_warehouse'])}; "
        f"Extra: {len(audit['extra_in_warehouse'])}.",
        "impact": "2",
        "urgency": "2",
    }


class ServiceNowClient:
    def __init__(self, *, opener=None, sleep=None, pdi_only=False):
        url = os.environ.get("SERVICENOW_URL", "").rstrip("/")
        user = os.environ.get("SERVICENOW_USER")
        password = os.environ.get("SERVICENOW_PASSWORD")
        try:
            parsed = urlsplit(url)
            port = parsed.port
        except ValueError:
            raise ServiceNowError("Invalid ServiceNow configuration") from None
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
                or parsed.password is not None or parsed.path or parsed.query or parsed.fragment
                or not user or not password):
            raise ServiceNowError("Invalid ServiceNow configuration")
        if pdi_only and (
            not re.fullmatch(r"dev[0-9]+\.service-now\.com", parsed.hostname)
            or port not in (None, 443)
        ):
            raise ServiceNowError("Configure the authorized ServiceNow PDI origin")
        # Canonicalize the normal HTTPS port and hostname for the ledger key.
        host = parsed.hostname
        if ":" in host:
            host = f"[{host}]"
        origin = f"https://{host}" if port in (None, 443) else f"https://{host}:{port}"
        self.endpoint = origin + "/api/now/table/incident"
        auth = base64.b64encode(f"{user}:{password}".encode()).decode()
        self.headers = {"Authorization": "Basic " + auth, "Accept": "application/json",
                        "Content-Type": "application/json"}
        self.transport = opener if opener is not None else build_opener(NoRedirect())
        self.sleep = sleep if sleep is not None else time.sleep

    def request(self, method, suffix="", payload=None):
        data = None if payload is None else json.dumps(payload).encode()
        attempts = 3 if method == "GET" else 1
        for attempt in range(attempts):
            delay = 2 ** attempt
            detail = ""
            try:
                with self.transport.open(Request(self.endpoint + suffix, data=data, headers=self.headers,
                                            method=method), timeout=15) as response:
                    return json.load(response)["result"]
            except HTTPError as exc:
                detail = f" (HTTP {exc.code})"
                retryable = exc.code in (429, 500, 502, 503, 504)
                delay = retry_delay(exc.headers, attempt)
                exc.close()
            except (URLError, TimeoutError) as exc:
                retryable = isinstance(exc, TimeoutError) or isinstance(
                    getattr(exc, "reason", None), TimeoutError)
            except (ValueError, KeyError, TypeError, OSError, HTTPException):
                retryable = False
            if not retryable or attempt + 1 == attempts or delay > 30:
                raise ServiceNowError(f"ServiceNow request failed{detail}") from None
            self.sleep(delay)

    def lookup(self, correlation=None):
        params = {"sysparm_fields": ",".join(INCIDENT_FIELDS),
                  "sysparm_display_value": "false", "sysparm_limit": "2"}
        if correlation is not None:
            params["sysparm_query"] = f"correlation_id={correlation}"
        result = self.request("GET", "?" + urlencode(params))
        if not isinstance(result, list) or any(
            not isinstance(row, dict) or not row.get("sys_id") for row in result
        ):
            raise ServiceNowError("Unexpected lookup response")
        return result

    def check_read_configuration(self):
        rows = self.lookup()
        if not any(set(INCIDENT_FIELDS) <= row.keys() for row in rows):
            raise ServiceNowError("Read check requires a visible incident with all expected fields")


def publish_incident(audit, scope, *, opener=None, sleep=None, client=None, ledger_path=None):
    if audit["reconciliation_status"] == "PASSED":
        return {"status": "skipped"}
    if audit["reconciliation_status"] != "FAILED" or not scope.strip():
        raise ValueError("Invalid reconciliation status or scope")
    client = client if client is not None else ServiceNowClient(opener=opener, sleep=sleep)
    payload = incident_fields(audit, scope)
    correlation = payload["correlation_id"]
    existing = client.lookup(correlation)
    if len(existing) > 1:
        raise ServiceNowError("Multiple incidents found for the same correlation")
    if existing:
        return {"status": "existing", "incident": {
            "sys_id": existing[0]["sys_id"], "number": existing[0].get("number")}}

    target = f"{client.endpoint}|{correlation}"
    try:
        path = Path(ledger_path or os.environ.get("SERVICENOW_LEDGER_PATH")
                    or "reports/servicenow-publication.sqlite3")
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path)) as ledger:
            ledger.execute("CREATE TABLE IF NOT EXISTS publication (target TEXT PRIMARY KEY)")
            # Commit before POST. Keep the claim after an ambiguous outcome.
            with ledger:
                claimed = ledger.execute(
                    "INSERT OR IGNORE INTO publication VALUES (?)", (target,)
                ).rowcount
    except (sqlite3.Error, OSError):
        raise ServiceNowError("ServiceNow publication ledger unavailable") from None
    if not claimed:
        raise PublicationPending("ServiceNow publication pending reconciliation")
    result = client.request("POST", payload=payload)
    if not isinstance(result, dict) or not result.get("sys_id"):
        raise ServiceNowError("Unexpected incident response")
    return {"status": "created", "incident": {"sys_id": result["sys_id"],
                                              "number": result.get("number")}}


if __name__ == "__main__":
    from etl.incident_flow import main

    raise SystemExit(main())
