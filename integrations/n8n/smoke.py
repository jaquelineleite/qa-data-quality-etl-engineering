"""Exercise the real n8n webhook and its Python downstream over HTTP."""
import base64
import hashlib
import hmac
import json
import os
import time
import unittest
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

BASE_URL = "http://127.0.0.1:5678"


def audit_result(status):
    return {
        "scope": "lab",
        "audit": {
            "source_records": 5,
            "staging_records": 3,
            "warehouse_records": 3,
            "rejected_records": 2,
            "missing_in_warehouse": [],
            "extra_in_warehouse": [],
            "execution_timestamp_utc": "2026-12-08T12:00:00+00:00",
            "reconciliation_status": status,
        },
    }


def request(body, *, signature=None, age=0, timeout=10):
    stamp = str(int(time.time()) - age)
    secret = os.environ["ETL_WEBHOOK_SECRET"].encode()
    envelope = {"body_base64": base64.b64encode(body.encode()).decode(), "timestamp": stamp}
    if signature != "":
        envelope["signature"] = signature or hmac.new(
            secret, (stamp + "." + body).encode(), hashlib.sha256
        ).hexdigest()
    req = Request(
        BASE_URL + "/webhook/etl-review",
        data=json.dumps(envelope).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urlopen(req, timeout=timeout) as response:
            return response.status, json.load(response)
    except HTTPError as error:
        return error.code, json.load(error)


class ReadinessTest(unittest.TestCase):
    def test_waits_for_active_webhook(self):
        deadline = time.monotonic() + 90
        last_result = None
        while time.monotonic() < deadline:
            try:
                last_result = request("{}", signature="", timeout=3)
                if last_result == (401, {"error": "unauthorized"}):
                    return
            except (URLError, TimeoutError, json.JSONDecodeError) as error:
                last_result = type(error).__name__
            time.sleep(2)
        self.fail(f"Webhook did not become ready: {last_result!r}")


class WorkflowTest(unittest.TestCase):
    def test_skips_successful_audit(self):
        self.assertEqual(request(json.dumps(audit_result("PASSED"), indent=2)), (200, {"status": "skipped"}))

    def test_failed_audit_requires_review(self):
        code, result = request(json.dumps(audit_result("FAILED")))
        self.assertEqual(code, 200)
        self.assertEqual(result["status"], "review_required")
        self.assertIn("review_digest", result)

    def test_rejects_invalid_signature(self):
        self.assertEqual(request("{}", signature="0" * 64)[0], 401)

    def test_rejects_missing_signature(self):
        self.assertEqual(request("{}", signature="")[0], 401)

    def test_rejects_expired_signature(self):
        self.assertEqual(request("{}", age=301)[0], 401)

    def test_rejects_invalid_json(self):
        self.assertEqual(request("{")[0], 400)

    def test_rejects_extra_fields(self):
        event = audit_result("FAILED")
        event["publish"] = True
        self.assertEqual(request(json.dumps(event))[0], 400)

    def test_rejects_excessive_payload(self):
        self.assertEqual(request(" " * 65537)[0], 413)


class UnavailableTest(unittest.TestCase):
    def test_unavailable_downstream(self):
        self.assertEqual(request("{}"), (503, {"error": "unavailable"}))
