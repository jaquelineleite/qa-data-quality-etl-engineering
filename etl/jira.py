"""Publish reviewed ETL incidents to Jira Cloud with durable local deduplication."""
import argparse
import base64
import hashlib
import json
import os
import re
import sqlite3
import time
from contextlib import closing
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, build_opener

from etl.incident_flow import run_flow
from etl.servicenow import NoRedirect, retry_delay

RETRYABLE_READ_STATUS = {429, 500, 502, 503, 504}
MAX_RESPONSE_BYTES = 65536
ISSUE_FIELDS = "project,issuetype,priority,summary,labels,description"


class JiraError(RuntimeError):
    pass


class JiraClient:
    def __init__(self, *, opener=None, sleep=time.sleep):
        self.url = os.environ.get("JIRA_URL", "").rstrip("/")
        try:
            parsed = urlsplit(self.url)
            port = parsed.port
        except ValueError:
            raise JiraError("Invalid Jira configuration") from None
        user = os.environ.get("JIRA_USER", "")
        token = os.environ.get("JIRA_API_TOKEN", "")
        self.project = os.environ.get("JIRA_PROJECT_KEY", "")
        self.issue_type = os.environ.get("JIRA_ISSUE_TYPE_ID", "")
        self.priority = os.environ.get("JIRA_HIGH_PRIORITY_ID", "")
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username
                or parsed.password or parsed.path or parsed.query or parsed.fragment
                or port == 0
                or not user or not token or not re.fullmatch(r"[A-Z][A-Z0-9]{1,19}", self.project)
                or not self.issue_type.isdecimal() or not self.priority.isdecimal()):
            raise JiraError("Invalid Jira configuration")
        auth = base64.b64encode(f"{user}:{token}".encode()).decode()
        self.headers = {"Authorization": f"Basic {auth}", "Accept": "application/json",
                        "Content-Type": "application/json"}
        self.opener = opener or build_opener(NoRedirect())
        self.sleep = sleep

    def request(self, method, path, payload=None):
        attempts = 3 if method == "GET" else 1
        data = None if payload is None else json.dumps(payload).encode()
        for attempt in range(attempts):
            delay = 2 ** attempt
            try:
                request = Request(self.url + path, data=data, headers=self.headers, method=method)
                with self.opener.open(request, timeout=15) as response:
                    raw = response.read(MAX_RESPONSE_BYTES + 1)
                    if len(raw) > MAX_RESPONSE_BYTES:
                        raise JiraError("Jira response exceeds limit")
                    result = json.loads(raw)
                    if not isinstance(result, dict):
                        raise JiraError("Invalid Jira response")
                    return result
            except HTTPError as error:
                status = error.code
                delay = retry_delay(error.headers, attempt)
                error.close()
                if status not in RETRYABLE_READ_STATUS or attempt + 1 == attempts or delay > 30:
                    raise JiraError(f"Jira HTTP {status}") from None
            except (OSError, HTTPException):
                if attempt + 1 == attempts:
                    raise JiraError("Jira transport unavailable") from None
            except ValueError:
                raise JiraError("Invalid Jira response") from None
            self.sleep(delay)

    def search(self, label):
        jql = f'project = "{self.project}" AND labels = "{label}"'
        params = urlencode({"jql": jql, "fields": "key", "maxResults": 2})
        result = self.request("GET", "/rest/api/3/search/jql?" + params)
        issues = result.get("issues")
        if (not isinstance(issues, list) or len(issues) > 1
                or result.get("nextPageToken") or result.get("isLast") is False):
            raise JiraError("Invalid or ambiguous Jira lookup")
        if not issues:
            return None
        return self.issue_key(issues[0])

    @staticmethod
    def issue_key(result):
        key = result.get("key") if isinstance(result, dict) else None
        if not isinstance(key, str) or not re.fullmatch(r"[A-Z][A-Z0-9]+-[1-9][0-9]*", key):
            raise JiraError("Invalid Jira issue key")
        return key

    def check_create_configuration(self):
        project = self.request("GET", f"/rest/api/3/project/{self.project}")
        if project.get("key") != self.project:
            raise JiraError("Invalid Jira project response")

        permission_keys = ("BROWSE_PROJECTS", "CREATE_ISSUES")
        query = urlencode({"projectKey": self.project,
                           "permissions": ",".join(permission_keys)})
        permissions = self.request("GET", "/rest/api/3/mypermissions?" + query).get("permissions")
        if not isinstance(permissions, dict) or any(
            not isinstance(permissions.get(key), dict)
            or permissions[key].get("havePermission") is not True
            for key in permission_keys
        ):
            raise JiraError("Jira project requires Browse Projects and Create Issues")

        path = f"/rest/api/3/issue/createmeta/{self.project}/issuetypes/{self.issue_type}"
        metadata = {}
        start = 0
        for _ in range(10):
            page = self.request("GET", f"{path}?startAt={start}&maxResults=20")
            fields = page.get("fields", page.get("results"))
            total = page.get("total")
            if (not isinstance(fields, list) or type(total) is not int
                    or page.get("startAt") != start or total < start + len(fields)):
                raise JiraError("Invalid Jira create metadata")
            for field in fields:
                if not isinstance(field, dict):
                    raise JiraError("Invalid Jira create metadata")
                key = field.get("fieldId", field.get("key"))
                if not isinstance(key, str) or key in metadata:
                    raise JiraError("Invalid Jira create metadata")
                metadata[key] = field
            start += len(fields)
            if start == total:
                break
            if not fields:
                raise JiraError("Incomplete Jira create metadata")
        else:
            raise JiraError("Incomplete Jira create metadata")

        payload_fields = {"project", "issuetype", "summary", "description", "priority", "labels"}
        missing = {"summary", "description", "priority", "labels"} - metadata.keys()
        if missing:
            names = ", ".join(sorted(missing))
            raise JiraError(f"Jira issue type is missing required create fields: {names}")
        if any(field.get("required") is True and field.get("hasDefaultValue") is not True
               for key, field in metadata.items() if key not in payload_fields):
            raise JiraError("Jira issue type requires additional create fields")

        allowed = metadata["priority"].get("allowedValues")
        if not isinstance(allowed, list) or not any(
            isinstance(priority, dict) and priority.get("id") == self.priority
            for priority in allowed
        ):
            raise JiraError("Configured Jira priority is unavailable for the issue type")

    def get_issue(self, key):
        key = self.issue_key({"key": key})
        params = urlencode({"fields": ISSUE_FIELDS})
        issue = self.request("GET", f"/rest/api/3/issue/{key}?{params}")
        fields = issue.get("fields")
        if self.issue_key(issue) != key or not isinstance(fields, dict):
            raise JiraError("Invalid Jira issue response")
        return fields

    def create(self, label, audit):
        fields = self.issue_fields(label, audit)
        return self.issue_key(self.request("POST", "/rest/api/3/issue", {"fields": fields}))

    def issue_fields(self, label, audit):
        evidence = "ETL reconciliation failed. " + " ".join(
            f"{name}: {audit[name]}."
            for name in ("source_records", "staging_records", "warehouse_records", "rejected_records")
        )
        return {
            "project": {"key": self.project},
            "issuetype": {"id": self.issue_type},
            "priority": {"id": self.priority},
            "summary": "ETL reconciliation failed",
            "labels": ["etl-severity-high", label],
            "description": {"type": "doc", "version": 1, "content": [
                {"type": "paragraph", "content": [{"type": "text", "text": evidence}]}
            ]},
        }


def publish_incident(audit, scope, *, ledger_path, client):
    label = "etl-" + hashlib.sha256(scope.encode()).hexdigest()
    target = f"{client.url}|{client.project}|{label}"
    with closing(sqlite3.connect(ledger_path)) as ledger:
        ledger.execute("CREATE TABLE IF NOT EXISTS publication (target TEXT PRIMARY KEY, issue_key TEXT)")
        state = ledger.execute("SELECT issue_key FROM publication WHERE target = ?", (target,)).fetchone()
        if state and state[0]:
            return {"status": "existing", "key": state[0]}

        key = client.search(label)
        if key:
            with ledger:
                ledger.execute("INSERT OR REPLACE INTO publication VALUES (?, ?)", (target, key))
            return {"status": "existing", "key": key}

        # Persist the claim before sending a POST. Ambiguous failures leave it pending.
        with ledger:
            claimed = ledger.execute(
                "INSERT OR IGNORE INTO publication VALUES (?, NULL)", (target,)
            ).rowcount
        if not claimed:
            raise JiraError("Jira publication pending reconciliation")
        key = client.create(label, audit)
        with ledger:
            ledger.execute("UPDATE publication SET issue_key = ? WHERE target = ?", (key, target))
        return {"status": "created", "key": key}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--audit", default="reports/etl-audit.json")
    parser.add_argument("--scope")
    parser.add_argument("--approve-digest")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--publish", action="store_true")
    mode.add_argument("--check-create-configuration", action="store_true",
                      help="Check Jira create fields using only GET requests")
    args = parser.parse_args()
    if args.check_create_configuration:
        try:
            client = JiraClient()
            if not urlsplit(client.url).hostname.endswith(".atlassian.net"):
                raise JiraError("Configure the HTTPS origin of the Jira Cloud test tenant")
            client.check_create_configuration()
        except JiraError as error:
            parser.exit(1, f"{error}\n")
        print("Jira Cloud preflight passed: project, permissions, issue type, priority and labels")
        return 0
    if args.scope is None:
        parser.error("--scope is required unless checking create configuration")
    publication = {}

    def publisher(audit, scope):
        ledger_path = os.environ.get("JIRA_LEDGER_PATH")
        if not ledger_path:
            raise JiraError("Configure JIRA_LEDGER_PATH")
        publication.update(publish_incident(audit, scope, ledger_path=ledger_path, client=JiraClient()))
        return publication

    try:
        audit = json.loads(Path(args.audit).read_text(encoding="utf-8"))
        result = run_flow(audit, args.scope, approval=args.approve_digest,
                          publish=args.publish, publisher=publisher)
    except JiraError as error:
        parser.exit(1, f"{error}\n")
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
        parser.exit(2, "Invalid audit or local configuration\n")
    if "key" in publication:
        result["key"] = publication["key"]
    print(json.dumps(result, ensure_ascii=False))
    return int(args.publish and result["status"] not in {"created", "existing", "skipped"})


if __name__ == "__main__":
    raise SystemExit(main())
