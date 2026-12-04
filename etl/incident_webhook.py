"""Local WSGI webhook for authenticated incident review requests."""
import hashlib
import hmac
import json
import os
import re
import time
from datetime import datetime
from wsgiref.simple_server import make_server

from etl.incident_flow import run_flow

MAX_BODY = 65536
MAX_SKEW = 300
COUNTS = {"source_records", "staging_records", "warehouse_records", "rejected_records"}
LISTS = {"missing_in_warehouse", "extra_in_warehouse"}
AUDIT_FIELDS = COUNTS | LISTS | {"execution_timestamp_utc", "reconciliation_status"}


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate key")
        result[key] = value
    return result


def handle(body, timestamp, signature, secret, *, now=None):
    if not isinstance(secret, bytes) or len(secret) < 32:
        return 503, {"error": "unavailable"}
    if len(body) > MAX_BODY:
        return 413, {"error": "payload_too_large"}
    if not re.fullmatch(r"[0-9]{1,12}", timestamp or ""):
        return 401, {"error": "unauthorized"}
    if abs((time.time() if now is None else now) - int(timestamp)) > MAX_SKEW:
        return 401, {"error": "unauthorized"}
    expected = hmac.new(secret, timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    if not re.fullmatch(r"[a-f0-9]{64}", signature or "") or not hmac.compare_digest(expected, signature):
        return 401, {"error": "unauthorized"}
    try:
        event = json.loads(body.decode("utf-8"), object_pairs_hook=unique_object)
        if not isinstance(event, dict) or set(event) != {"scope", "audit"}:
            raise ValueError()
        audit = event["audit"]
        if not isinstance(audit, dict) or set(audit) != AUDIT_FIELDS:
            raise ValueError()
        if any(type(audit[k]) is not int or not 0 <= audit[k] <= 10**12 for k in COUNTS):
            raise ValueError()
        if any(not isinstance(audit[k], list) or any(not isinstance(v, str) or len(v) > 128 for v in audit[k]) for k in LISTS):
            raise ValueError()
        stamp = datetime.fromisoformat(audit["execution_timestamp_utc"])
        if stamp.tzinfo is None:
            raise ValueError()
        result = run_flow(audit, event["scope"])
    except (ValueError, TypeError, KeyError, RecursionError, OverflowError):
        return 400, {"error": "invalid_payload"}
    return 200, result


def application(environ, start_response):
    def respond(code, payload):
        labels = {200: "OK", 400: "Bad Request", 401: "Unauthorized", 404: "Not Found",
                  405: "Method Not Allowed", 413: "Payload Too Large", 415: "Unsupported Media Type",
                  503: "Service Unavailable"}
        data = json.dumps(payload, ensure_ascii=False).encode()
        start_response(f"{code} {labels[code]}", [("Content-Type", "application/json"),
                       ("Content-Length", str(len(data))), ("Cache-Control", "no-store")])
        return [data]
    if environ.get("PATH_INFO") != "/webhooks/etl":
        return respond(404, {"error": "not_found"})
    if environ.get("REQUEST_METHOD") != "POST":
        return respond(405, {"error": "method_not_allowed"})
    if environ.get("CONTENT_TYPE", "").split(";")[0].strip().lower() != "application/json":
        return respond(415, {"error": "unsupported_media_type"})
    length = environ.get("CONTENT_LENGTH", "")
    if not re.fullmatch(r"[0-9]{1,12}", length):
        return respond(400, {"error": "invalid_length"})
    size = int(length)
    if size > MAX_BODY:
        return respond(413, {"error": "payload_too_large"})
    body = environ["wsgi.input"].read(size)
    if len(body) != size:
        return respond(400, {"error": "invalid_length"})
    return respond(*handle(body, environ.get("HTTP_X_WEBHOOK_TIMESTAMP"),
                           environ.get("HTTP_X_WEBHOOK_SIGNATURE"),
                           os.environ.get("ETL_WEBHOOK_SECRET", "").encode()))


if __name__ == "__main__":
    with make_server("127.0.0.1", 8080, application) as server:
        server.serve_forever()
